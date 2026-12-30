"""The graders decide every published number, so they get their own tests."""

from __future__ import annotations

from typing import Any

import analyse
import pytest
from grade import final_answer, grade
from tasks import all_tasks, puzzle_solutions

CHECKS = {t.id: t.check for t in all_tasks()}


def test_task_set_is_balanced_and_unique() -> None:
    tasks = all_tasks()
    assert len(tasks) == len({t.id for t in tasks}) == 48
    assert sum(t.split == "test" for t in tasks) == 24
    assert len(list(puzzle_solutions())) == 1, "the puzzle must have exactly one solution"


@pytest.mark.parametrize(
    ("output", "check", "passed"),
    [
        ("Thinking...\nANSWER: Mittwoch", CHECKS["easy-03"], True),
        ("**ANSWER: mittwoch.**", CHECKS["easy-03"], True),
        ("ANSWER: Donnerstag", CHECKS["easy-03"], False),
        ("Mittwoch", CHECKS["easy-03"], False),
        ("ANSWER: Mittwoch\nANSWER: Freitag", CHECKS["easy-03"], False),
        ("ANSWER: Cheap models first", CHECKS["easy-16"], False),
        ("ANSWER: 2,500 m", CHECKS["easy-06"], True),
        ("ANSWER: 25000", CHECKS["easy-06"], False),
        ("ANSWER: 2500 or 2600", CHECKS["easy-06"], False),
        ("ANSWER: -3549", CHECKS["hard-12"], True),
        ("ANSWER: \u22123549", CHECKS["hard-12"], True),
        ("ANSWER: 3549", CHECKS["hard-12"], False),
        ("ANSWER: 219.51", CHECKS["easy-08"], False),
        ('{"age": 34, "city": "Bremen", "name": "Jonas"}', CHECKS["easy-05"], True),
        ('{"age": "34", "city": "Bremen", "name": "Jonas"}', CHECKS["easy-05"], False),
        ('Sure! {"age": 34}', CHECKS["easy-05"], False),
        ("ANSWER: We stay within budget.", CHECKS["medium-08"], False),
        (
            "ANSWER: Careful owners seldom take chances on new tools reducing our long lead every",
            CHECKS["hard-11"],
            False,
        ),
        (
            "```python\ndef lower_bound(items, target):\n    return 0\n```",
            CHECKS["medium-16"],
            False,
        ),
        (
            "```python\nfrom bisect import bisect_left\n"
            "def lower_bound(items, target):\n    return bisect_left(items, target)\n```",
            CHECKS["medium-16"],
            True,
        ),
        ("```python\nimport os\nos._exit(0)\n```", CHECKS["medium-16"], False),
        ("```python\ndef broken(:\n```", CHECKS["medium-16"], False),
        ("no code", CHECKS["medium-16"], False),
        ("```sql\nSELECT country, 1 FROM customers\n```", CHECKS["medium-02"], False),
        ("```sql\nDROP TABLE orders\n```", CHECKS["medium-02"], False),
    ],
)
def test_grader(output: str, check: dict[str, Any], passed: bool) -> None:
    assert grade(output, check)[0] is passed


def test_endless_code_is_stopped(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("grade.CODE_TIMEOUT_SECONDS", 0.5)
    result = grade("```python\nwhile True: pass\n```", CHECKS["medium-16"])
    assert result == (False, "timed out")


def test_final_answer_survives_markdown() -> None:
    assert final_answer("ANSWER: `42`") == "42"
    assert final_answer("no") is None


def cell(passed: bool, tokens: int, problem: str | None = None) -> dict[str, Any]:
    return {"passed": passed, "output_tokens": tokens, "input_tokens": 100, "problem": problem}


def test_escalation_pays_for_both_answers() -> None:
    cells = {
        "small": cell(False, 100, "empty answer"),
        "medium": cell(True, 100),
        "large": cell(True, 100),
    }
    alone = analyse.play(cells, "small", False, False)
    escalated = analyse.play(cells, "small", True, False)
    assert not alone["passed"]
    assert escalated["passed"]
    assert escalated["path"] == ["small", "medium"]
    assert escalated["usd"] == pytest.approx(
        alone["usd"] + analyse.play(cells, "medium", False, False)["usd"]
    )


def test_wrong_but_normal_looking_answers_are_not_escalated() -> None:
    """The gateway cannot see that an answer is wrong. The benchmark must not pretend it can."""
    cells = {"small": cell(False, 100), "medium": cell(True, 100), "large": cell(True, 100)}
    assert analyse.play(cells, "small", True, False)["path"] == ["small"]
    assert analyse.oracle_start(cells, False) == "medium"


def test_answers_over_the_limit_count_as_cut_off() -> None:
    cells = {"small": cell(True, 9000), "medium": cell(True, 10), "large": cell(True, 10)}
    outcome = analyse.play(cells, "small", False, True)
    assert not outcome["passed"]
    assert outcome["tokens"]["small"] == [100, 8000]


def test_intervals() -> None:
    assert analyse.wilson(48, 48) == [0.9259, 1.0]
    assert analyse.wilson(0, 10)[0] == 0
    low, high = analyse.bootstrap([1.0, 2.0, 3.0, 4.0])
    assert 1 <= low < 2.5 < high <= 4


def test_published_results_match_the_saved_answers(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("sys.argv", ["analyse.py", "--check"])
    assert analyse.main() == 0
