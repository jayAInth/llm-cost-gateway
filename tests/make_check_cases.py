"""Write the cases that keep the gateway's answer checks and the website's copy identical.

uv run python tests/make_check_cases.py
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from llm_gateway.request import ChatRequest
from llm_gateway.validate import problem_with

FIXTURE = Path(__file__).parent / "fixtures" / "check_cases.json"
KINDS = {"empty answer": "empty", "not valid JSON": "json", "required text is missing": "missing"}

ANSWERS: list[tuple[str, bool, list[str]]] = [
    ("Fine.", False, []),
    ("", False, []),
    (" \n\t ", True, ["x"]),
    ('{"a": 1}', True, []),
    ("[1, 2]\n", True, []),
    ("12", True, []),
    ('```json\n{"a": 1}\n```', True, []),
    ('Here it is: {"a": 1}', True, []),
    ("{'a': 1}", True, []),
    ('{"a": 1,}', True, []),
    ('{"a": "Größe"}', True, ["Größe"]),
    ("Total: 252.78 EUR", False, ["252.78"]),
    ("Total: 252,78 EUR", False, ["252.78"]),
    ("total", False, ["Total"]),
    ("one two", False, ["one", "three"]),
    ('{"a": 1}', True, ["b"]),
]


def kind(content: str, wants_json: bool, must_include: list[str]) -> str | None:
    body: dict[str, Any] = {
        "messages": [{"role": "user", "content": "x"}],
        "gateway": {"must_include": must_include},
    }
    if wants_json:
        body["response_format"] = {"type": "json_object"}
    answer = {"choices": [{"finish_reason": "stop", "message": {"content": content}}]}
    problem = problem_with(answer, ChatRequest.parse(body))
    return None if problem is None else KINDS[problem.split(":")[0]]


def build() -> list[dict[str, Any]]:
    return [
        {"text": t, "wants_json": j, "must_include": m, "problem": kind(t, j, m)}
        for t, j, m in ANSWERS
    ]


if __name__ == "__main__":
    FIXTURE.write_text(json.dumps(build(), indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    print(f"wrote {FIXTURE}")
