"""Grade the saved answers and compare routing strategies on quality and estimated cost.

    uv run python bench/analyse.py            # writes bench/results/results.json
    uv run python bench/analyse.py --check    # fails if the saved results are out of date

Needs no model endpoint. "As answered" uses the saved answers as they are. "With gateway limits"
applies the output limits of the default config: an answer that used more tokens than its tier
allows counts as cut off, costs the tokens up to the limit and lets the escalating strategies move
to the next tier. That second view is derived from the same answers, it is not a second run.
"""

from __future__ import annotations

import argparse
import json
import random
import sys
from collections.abc import Callable, Sequence
from pathlib import Path
from statistics import fmean
from typing import Any

from grade import grade
from tasks import Task, all_tasks

from llm_gateway.config import Settings
from llm_gateway.request import ChatRequest
from llm_gateway.router import TIERS, RequestShape, Router, estimate_tokens
from llm_gateway.validate import problem_with

RESULTS = Path(__file__).parent / "results"
RESAMPLES = 10_000
CONFIG = Settings.load(demo_url="http://unused")
Cell = dict[str, Any]
Outcome = dict[str, Any]


def wilson(passed: int, total: int) -> list[float]:
    """95% interval for a pass rate. It stays meaningful when every task passes."""
    z = 1.959964
    rate = passed / total
    centre = rate + z * z / (2 * total)
    spread = z * ((rate * (1 - rate) + z * z / (4 * total)) / total) ** 0.5
    scale = 1 + z * z / total
    return [
        round(max(0.0, (centre - spread) / scale), 4),
        round(min(1.0, (centre + spread) / scale), 4),
    ]


def bootstrap(values: Sequence[float]) -> list[float]:
    """95% interval for a mean, resampling tasks. The seed is fixed so that reruns agree."""
    rng = random.Random(20261230)
    means = sorted(fmean(rng.choices(values, k=len(values))) for _ in range(RESAMPLES))
    return [means[int(RESAMPLES * 0.025)], means[int(RESAMPLES * 0.975)]]


def visible_problem(task: Task, output: str) -> str | None:
    """What the gateway can notice without knowing the right answer."""
    must_include = {"json": [], "python": ["```"], "sql": ["```"]}.get(
        task.check["type"], ["ANSWER:"]
    )
    body: dict[str, Any] = {
        "messages": [{"role": "user", "content": task.prompt}],
        "gateway": {"must_include": must_include},
    }
    if task.check["type"] == "json":
        body["response_format"] = {"type": "json_object"}
    answer = {"choices": [{"message": {"content": output}, "finish_reason": "stop"}]}
    return problem_with(answer, ChatRequest.parse(body))


def load_cells() -> dict[str, dict[str, Cell]]:
    tasks = {task.id: task for task in all_tasks()}
    cells: dict[str, dict[str, Cell]] = {task_id: {} for task_id in tasks}
    for line in (RESULTS / "raw.jsonl").read_text(encoding="utf-8").splitlines():
        row = json.loads(line)
        task = tasks[row["task"]]
        passed, detail = grade(row["output"], task.check)
        cells[task.id][row["tier"]] = {
            "model": row["model"],
            "date": row["date"],
            "output": row["output"],
            "input_tokens": estimate_tokens(task.system + task.prompt),
            "output_tokens": row["output_tokens"],
            "passed": passed,
            "detail": detail,
            "problem": visible_problem(task, row["output"]),
        }
    missing = [t for t, row in cells.items() if set(row) != set(TIERS)]
    if missing:
        raise SystemExit(f"raw.jsonl is incomplete, missing answers for: {', '.join(missing)}")
    return cells


def call(cell: Cell, tier: str, limits: bool) -> tuple[bool, bool, int, int]:
    """Return (passed, visibly unusable, input tokens, billed output tokens) of one call."""
    limit = CONFIG.tiers[tier].max_output_tokens  # type: ignore[index]
    if limits and cell["output_tokens"] > limit:
        return False, True, cell["input_tokens"], limit
    return cell["passed"], cell["problem"] is not None, cell["input_tokens"], cell["output_tokens"]


def play(cells: dict[str, Cell], start: str, escalate: bool, limits: bool) -> Outcome:
    """Follow one prompt through the tiers, adding up what every call costs."""
    tokens = {tier: [0, 0] for tier in TIERS}
    passed = False
    path = []
    for tier in TIERS[TIERS.index(start) :]:  # type: ignore[arg-type]
        passed, unusable, used_in, used_out = call(cells[tier], tier, limits)
        tokens[tier] = [used_in, used_out]
        path.append(tier)
        if not (escalate and unusable):
            break
    return {"passed": passed, "path": path, "tokens": tokens, "usd": cost(tokens)}


def cost(tokens: dict[Any, list[int]]) -> float:
    return sum(CONFIG.tiers[t].cost_nanousd(i, o) for t, (i, o) in tokens.items()) / 1e9


def oracle_start(cells: dict[str, Cell], limits: bool) -> str:
    """The cheapest tier that solves the task. Only possible in hindsight."""
    options = [(t, play(cells, t, False, limits)) for t in TIERS]
    solved = [(o["usd"], t) for t, o in options if o["passed"]]
    return min(solved)[1] if solved else min((o["usd"], t) for t, o in options)[1]


def summarise(outcomes: list[Outcome], baselines: dict[str, list[Outcome]]) -> dict[str, Any]:
    n = len(outcomes)
    passed = sum(o["passed"] for o in outcomes)
    usd = [o["usd"] * 1000 for o in outcomes]  # per 1,000 prompts

    def difference(name: str) -> dict[str, Any]:
        gaps = [u - b["usd"] * 1000 for u, b in zip(usd, baselines[name], strict=True)]
        return {
            "usd_per_1000": round(fmean(gaps), 4),
            "ci95": [round(x, 4) for x in bootstrap(gaps)],
        }

    return {
        "tasks": n,
        "passed": passed,
        "pass_rate": round(passed / n, 4),
        "pass_rate_ci95": wilson(passed, n),
        "usd_per_1000": round(fmean(usd), 4),
        "usd_per_1000_ci95": [round(x, 4) for x in bootstrap(usd)],
        "versus_always_large": difference("always_large"),
        "versus_always_small": difference("always_small"),
        "versus_small_first": difference("small_first_escalation"),
        "mean_tokens": {
            tier: [round(fmean(o["tokens"][tier][i] for o in outcomes), 1) for i in (0, 1)]
            for tier in TIERS
        },
        "first_tier_share": {
            tier: round(sum(o["path"][0] == tier for o in outcomes) / n, 4) for tier in TIERS
        },
        "escalated": sum(len(o["path"]) > 1 for o in outcomes),
    }


def analyse() -> dict[str, Any]:
    tasks = all_tasks()
    cells = load_cells()
    router = Router(small_first=False)
    decisions = {
        t.id: router.route(RequestShape(t.prompt, estimate_tokens(t.system + t.prompt)))
        for t in tasks
    }
    starts: dict[str, tuple[Callable[[Task, bool], str], bool]] = {
        "always_small": (lambda t, _: "small", False),
        "always_medium": (lambda t, _: "medium", False),
        "always_large": (lambda t, _: "large", False),
        "router": (lambda t, _: decisions[t.id].tier, False),
        "router_escalation": (lambda t, _: decisions[t.id].tier, True),
        "small_first_escalation": (lambda t, _: "small", True),
        "oracle": (lambda t, limits: oracle_start(cells[t.id], limits), False),
    }
    views: dict[str, Any] = {}
    paths: dict[str, dict[str, Any]] = {t.id: {} for t in tasks}
    for view, limits in (("as_answered", False), ("with_gateway_limits", True)):
        views[view] = {}
        for split in ("all", "dev", "test"):
            chosen = [t for t in tasks if split in ("all", t.split)]
            played = {
                name: [play(cells[t.id], start(t, limits), up, limits) for t in chosen]
                for name, (start, up) in starts.items()
            }
            views[view][split] = {n: summarise(o, played) for n, o in played.items()}
            if split == "all":
                for name, outcomes in played.items():
                    for task, outcome in zip(chosen, outcomes, strict=True):
                        paths[task.id].setdefault(view, {})[name] = {
                            "path": outcome["path"],
                            "passed": outcome["passed"],
                            "usd": round(outcome["usd"], 9),
                        }
    failures = sum(not c["passed"] for row in cells.values() for c in row.values())
    dates = sorted({c["date"] for row in cells.values() for c in row.values()})
    return {
        "about": {
            "dates": dates,
            "requests": sum(len(row) for row in cells.values()),
            "tasks": len(tasks),
            "wrong_answers": failures,
            "models": {tier: cells[tasks[0].id][tier]["model"] for tier in TIERS},
            "prices_usd_per_million": {
                tier: [c.input_usd_per_million, c.output_usd_per_million]
                for tier, c in CONFIG.tiers.items()
            },
            "price_source": "https://platform.claude.com/docs/en/about-claude/pricing",
            "price_date": "2026-12-30",
            "output_limits": {tier: c.max_output_tokens for tier, c in CONFIG.tiers.items()},
            "input_tokens": "estimated from the text at 4 characters per token, because the "
            "endpoint adds about 600 tokens of its own to every prompt",
            "output_tokens": "as reported by the endpoint, reasoning tokens included",
        },
        "views": views,
        "prompts": [
            {
                "id": t.id,
                "level": t.level,
                "split": t.split,
                "prompt": t.prompt,
                "check": t.check["type"],
                "expected": t.check.get("accepted", [None])[0] or t.check.get("value"),
                "decision": decisions[t.id].as_dict(),
                "answers": cells[t.id],
                "strategies": paths[t.id],
            }
            for t in tasks
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--check", action="store_true", help="compare, do not write")
    args = parser.parse_args()
    results = analyse()
    text = json.dumps(results, indent=1, ensure_ascii=False) + "\n"
    target = RESULTS / "results.json"
    if args.check:
        if not target.exists() or target.read_text(encoding="utf-8") != text:
            print(
                "bench/results/results.json is out of date. Run bench/analyse.py.", file=sys.stderr
            )
            return 1
        print("results.json matches the saved answers")
        return 0
    target.write_text(text, encoding="utf-8")
    for view, splits in results["views"].items():
        for split, rows in splits.items():
            print(f"\n{view}, {split} ({rows['router']['tasks']} tasks)")
            print("strategy                  passed          95% CI  USD/1000           95% CI  up")
            for name, row in rows.items():
                low, high = row["pass_rate_ci95"]
                cheap, dear = row["usd_per_1000_ci95"]
                print(
                    f"{name:24} {row['passed']:>3}/{row['tasks']:<3} {low:>7.1%}-{high:<7.1%} "
                    f"{row['usd_per_1000']:9.3f} {cheap:8.3f}-{dear:<8.3f} {row['escalated']:>3}"
                )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
