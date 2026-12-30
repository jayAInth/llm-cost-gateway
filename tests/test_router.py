from __future__ import annotations

import json
import time

import pytest
from make_router_cases import FIXTURE, build

from llm_gateway.router import RequestShape, Router


def route(text: str, **shape: object) -> tuple[str, list[str]]:
    decision = Router(small_first=False).route(RequestShape(text, **shape))  # type: ignore[arg-type]
    return decision.tier, [r.id for r in decision.reasons]


def test_shared_fixture_matches_the_python_rules() -> None:
    """The website's tests read the same file, so both copies must agree with it."""
    assert json.loads(FIXTURE.read_text(encoding="utf-8")) == build()


@pytest.mark.parametrize(
    ("text", "tier"),
    [
        ("Translate 'house' into German.", "small"),
        ("Write a Python function that parses a date.", "medium"),
        ("What is the maximum total value? At most 3 items, exactly 2 bags.", "large"),
        ("", "small"),
    ],
)
def test_rules_pick_the_expected_tier(text: str, tier: str) -> None:
    assert route(text)[0] == tier


def test_every_decision_adds_up_and_has_readable_reasons() -> None:
    decision = Router(small_first=False).route(
        RequestShape("Implement this. It must work and must be fast.")
    )
    assert decision.score == sum(r.points for r in decision.reasons) == 5
    assert all(" " in r.text for r in decision.reasons)
    assert decision.margin == 2


def test_guards_raise_the_tier_but_never_lower_it() -> None:
    assert route("Hi", has_tools=True) == ("medium", ["tools"])
    assert route("Hi", input_tokens=500_000) == ("large", ["context"])
    hard = "Prove it. What is the maximum total? Compute it."
    assert route(hard, has_tools=True)[0] == "large"


def test_small_first_ignores_points_but_keeps_guards() -> None:
    router = Router()
    assert router.route(RequestShape("Prove it. Compute the maximum total.")).tier == "small"
    assert router.route(RequestShape("Hi", has_tools=True)).tier == "medium"


def test_hostile_text_does_not_slow_the_rules_down() -> None:
    started = time.monotonic()
    for text in ("1.,:" * 50_000, "for " + "a" * 200_000, "def " * 50_000, "`" * 200_000):
        route(text)
    assert time.monotonic() - started < 2
