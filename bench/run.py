"""Send every benchmark task to every tier once and save the raw answers.

    LLM_BASE_URL=... LLM_API_KEY=... uv run python bench/run.py

Finished answers are kept in bench/results/raw.jsonl, so a second run only fills gaps. Delete the
file to measure again. The script never grades: `bench/analyse.py` does that from the saved file.
"""

from __future__ import annotations

import argparse
import asyncio
import json
import os
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

import httpx
from tasks import Task, all_tasks

RAW = Path(__file__).parent / "results" / "raw.jsonl"
TIERS = ("small", "medium", "large")


def load_done() -> set[tuple[str, str]]:
    if not RAW.exists():
        return set()
    rows = [json.loads(line) for line in RAW.read_text(encoding="utf-8").splitlines()]
    return {(row["task"], row["tier"]) for row in rows}


async def ask(client: httpx.AsyncClient, task: Task, tier: str, model: str) -> dict[str, object]:
    started = time.monotonic()
    response = await client.post(
        "/chat/completions",
        json={
            "model": model,
            "messages": [
                {"role": "system", "content": task.system},
                {"role": "user", "content": task.prompt},
            ],
        },
    )
    response.raise_for_status()
    body = response.json()
    choice = body["choices"][0]
    print(f"{task.id:10} {tier:7} {time.monotonic() - started:5.1f}s", file=sys.stderr)
    return {
        "task": task.id,
        "tier": tier,
        "model": body.get("model", model),
        "output": choice["message"]["content"] or "",
        "finish_reason": choice.get("finish_reason"),
        "reported_input_tokens": body["usage"]["prompt_tokens"],
        "output_tokens": body["usage"]["completion_tokens"],
        "date": datetime.now(UTC).date().isoformat(),
    }


async def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--concurrency", type=int, default=2)
    parser.add_argument("--limit", type=int, help="stop after this many new requests")
    args = parser.parse_args()
    base_url = os.environ.get("LLM_BASE_URL")
    if not base_url:
        print("Set LLM_BASE_URL (and LLM_API_KEY) to an OpenAI-compatible endpoint.")
        return 2
    models = {tier: os.environ.get(f"LLM_MODEL_{tier.upper()}", tier) for tier in TIERS}
    done = load_done()
    jobs = [(t, tier) for t in all_tasks() for tier in TIERS if (t.id, tier) not in done]
    jobs = jobs[: args.limit]
    slots = asyncio.Semaphore(args.concurrency)
    failures = 0
    async with httpx.AsyncClient(
        base_url=base_url.rstrip("/"),
        headers={"Authorization": f"Bearer {os.environ.get('LLM_API_KEY', '')}"},
        timeout=600,
    ) as client:

        async def job(task: Task, tier: str) -> None:
            nonlocal failures
            async with slots:
                try:
                    row = await ask(client, task, tier, models[tier])
                except (httpx.HTTPError, KeyError, ValueError) as error:
                    failures += 1
                    print(f"{task.id} {tier} failed: {type(error).__name__}", file=sys.stderr)
                    return
                with RAW.open("a", encoding="utf-8") as file:
                    file.write(json.dumps(row, ensure_ascii=False) + "\n")

        await asyncio.gather(*(job(task, tier) for task, tier in jobs))
    print(f"{len(jobs) - failures} new answers, {failures} failed, file: {RAW}")
    return 1 if failures else 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
