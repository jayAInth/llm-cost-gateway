"""Write the cases that keep the Python router and the website's TypeScript copy identical.

uv run python tests/make_router_cases.py
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from tasks import all_tasks

from llm_gateway.router import RequestShape, Router

FIXTURE = Path(__file__).parent / "fixtures" / "router_cases.json"

TEXTS = [
    "",
    "   \n\t ",
    "Hi",
    "TRANSLATE this, please",
    "translated is not the word translate, but retranslate is neither",
    "Ordne die Straßen höchstens drei Kategorien zu, außer Übungen",
    "ÜBERSETZE UND KLASSIFIZIERE GENAU EINMAL",
    "Kürzeste Route über München, mindestens 3 Stopps",
    "emoji 🚀🚀 count as one character each " + "🚀" * 1200,
    "x" * 1200,
    "x" * 1201,
    "x" * 6001,
    "1 2 3 4 5 6 7",
    "1 2 3 4 5 6 7 8",
    "1.5, 2:30 and 3,000,000 are three numbers",
    "must must must must must must",
    "İstanbul exactly \u017f \u212a",
    "Implement quicksort.\u00a0It must be exactly O(n log n)\u2028at most",
    "Arabic digits \u0661 \u0662 \u0663 \u0664 \u0665 \u0666 \u0667 \u0668 are not counted",
    "Prove that the minimum number of moves is optimal and compute the total. ```for i in x```",
]

SHAPES: list[dict[str, Any]] = [
    {"text": "Hi", "has_tools": True},
    {"text": "Hi", "has_images": True},
    {"text": "Hi", "input_tokens": 60_000},
    {"text": "Hi", "input_tokens": 60_001},
    {"text": "Hi", "input_tokens": 400_001, "has_tools": True},
    {"text": "Prove the minimum number, compute the total", "has_tools": True},
]


def build() -> list[dict[str, Any]]:
    shapes = [{"text": t} for t in TEXTS] + SHAPES + [{"text": t.prompt} for t in all_tasks()]
    cases = []
    for shape in shapes:
        for small_first in (False, True):
            decision = Router(small_first=small_first).route(RequestShape(**shape))
            cases.append(
                {"shape": shape, "small_first": small_first, "decision": decision.as_dict()}
            )
    return cases


if __name__ == "__main__":
    FIXTURE.parent.mkdir(exist_ok=True)
    FIXTURE.write_text(json.dumps(build(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {FIXTURE}")
