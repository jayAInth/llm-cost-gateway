from __future__ import annotations

import time

import httpx
import pytest
from conftest import LARGE, MEDIUM, SMALL, Running, Start, ask

FAST = {name: {"timeout_seconds": 0.5} for name in ("small", "medium", "large")}


@pytest.mark.parametrize("fault", [500, 503, 429, "garbage", "hang"])
@pytest.mark.parametrize("stream", [False, True])
def test_failure_moves_to_the_next_tier(start: Start, fault: int | str, stream: bool) -> None:
    gw = start(tiers=FAST)
    gw.upstream.faults[SMALL] = fault
    began = time.monotonic()
    response = gw.post(ask(stream=stream))
    assert response.status_code == 200
    assert time.monotonic() - began < 3
    assert response.headers["x-gateway-served-tier"] == "medium"
    entry = gw.last_decision()
    assert [a["tier"] for a in entry["attempts"]] == ["small", "medium"]
    assert entry["attempts"][0]["outcome"] != "ok"
    assert entry["status"] == "ok"
    assert gw.settled_usage().reserved == 0


def test_when_everything_is_down_the_caller_gets_502_and_pays_nothing(gw: Running) -> None:
    gw.upstream.faults = {SMALL: 500, MEDIUM: 500, LARGE: 500}
    response = gw.post(ask())
    assert response.status_code == 502
    assert response.json()["error"]["code"] == "server_error"
    assert gw.models_called() == [SMALL, MEDIUM, LARGE]
    assert gw.store.usage(gw.key_id).spent == 0
    assert gw.settled_usage().reserved == 0
    assert gw.last_decision()["status"] == "server_error"


def test_timeouts_everywhere_give_504(start: Start) -> None:
    gw = start(tiers=FAST)
    gw.upstream.faults = {SMALL: "hang", MEDIUM: "hang", LARGE: "hang"}
    assert gw.post(ask()).status_code == 504


def test_large_falls_back_to_a_weaker_tier(start: Start) -> None:
    gw = start(router={"policy": "rules"})
    gw.upstream.faults[LARGE] = 503
    response = gw.post(ask(gateway={"min_tier": "medium"}, messages=_hard()))
    assert response.headers["x-gateway-routed-tier"] == "large"
    assert response.headers["x-gateway-served-tier"] == "medium"


def test_fallback_respects_the_minimum_tier(start: Start) -> None:
    gw = start(router={"policy": "rules"})
    gw.upstream.faults = {LARGE: 503, MEDIUM: 503}
    response = gw.post(ask(gateway={"min_tier": "medium"}, messages=_hard()))
    assert response.status_code == 502
    assert SMALL not in gw.models_called()


def test_a_pinned_tier_is_never_replaced(gw: Running) -> None:
    gw.upstream.faults[MEDIUM] = 503
    assert gw.post(ask(model="medium")).status_code == 502
    assert gw.models_called() == [MEDIUM]


@pytest.mark.parametrize("status", [401, 403, 404])
def test_a_wrong_upstream_key_is_reported_and_not_hidden(gw: Running, status: int) -> None:
    gw.upstream.faults[SMALL] = status
    response = gw.post(ask())
    assert response.status_code == 502, "the caller's own key is fine, so this must not be a 401"
    assert response.json()["error"]["code"] == "configuration"
    assert gw.models_called() == [SMALL]


@pytest.mark.parametrize(
    ("fault", "extra", "problem"),
    [
        ("empty", {}, "empty answer"),
        ("truncated", {}, "answer was cut off"),
        (None, {"gateway": {"must_include": ["ANSWER:"]}}, "required text is missing"),
        (None, {"response_format": {"type": "json_object"}}, "not valid JSON"),
        (
            "bad_tool_json",
            {"tools": [{"type": "function", "function": {"name": "f"}}]},
            "tool arguments",
        ),
    ],
)
def test_unusable_answers_escalate_and_are_paid_for(
    gw: Running, fault: str | None, extra: dict[str, object], problem: str
) -> None:
    first, second = (MEDIUM, LARGE) if "tools" in extra else (SMALL, MEDIUM)
    if fault:
        gw.upstream.faults[first] = fault
    gw.upstream.replies = {SMALL: "plain text", MEDIUM: '{"ANSWER:": 1}'}
    response = gw.post(ask(**extra))
    assert gw.models_called() == [first, second]
    assert "x-gateway-validation" not in response.headers
    attempts = gw.last_decision()["attempts"]
    assert problem in attempts[0]["outcome"]
    assert attempts[0]["cost_usd"] > 0
    spent = gw.store.usage(gw.key_id).spent / 1e9
    assert spent == pytest.approx(sum(a["cost_usd"] for a in attempts))


def test_missing_json_fields_escalate(gw: Running) -> None:
    schema = {"type": "object", "required": ["total"]}
    form = {"type": "json_schema", "json_schema": {"name": "x", "schema": schema}}
    gw.upstream.replies = {SMALL: '{"sum": 1}', MEDIUM: '{"total": 1}'}
    assert gw.post(ask(response_format=form)).json()["model"] == MEDIUM


def test_best_effort_answer_is_flagged_and_not_cached(gw: Running) -> None:
    body = ask(gateway={"must_include": ["never there"]})
    for _ in range(2):
        response = gw.post(body)
        assert response.status_code == 200
        assert response.headers["x-gateway-validation"] == "failed"
        assert response.headers["x-gateway-cache"] == "miss"
    assert gw.models_called() == [SMALL, MEDIUM, LARGE] * 2


def test_refusals_and_the_callers_own_limit_do_not_escalate(gw: Running) -> None:
    gw.upstream.faults[SMALL] = "refusal"
    gw.post(ask())
    gw.upstream.faults[SMALL] = "truncated"
    gw.post(ask(max_tokens=10))
    assert gw.models_called() == [SMALL, SMALL]


def test_unusable_answer_is_returned_when_the_stronger_tiers_are_down(gw: Running) -> None:
    gw.upstream.faults = {SMALL: "empty", MEDIUM: 500, LARGE: 500}
    response = gw.post(ask())
    assert response.status_code == 200
    assert response.headers["x-gateway-validation"] == "failed"
    assert response.headers["x-gateway-served-tier"] == "small"


@pytest.mark.parametrize("fault", ["cut_stream", "error_in_stream"])
def test_a_stream_that_breaks_later_ends_with_an_error_event(gw: Running, fault: str) -> None:
    gw.upstream.faults[SMALL] = fault
    response = gw.post(ask(stream=True))
    assert response.status_code == 200
    assert '"error"' in response.text
    assert "[DONE]" not in response.text
    assert gw.models_called() == [SMALL], "text was already delivered, so no silent restart"
    entry = gw.last_decision()
    assert entry["status"] in ("connection", "server_error")
    assert entry["attempts"][0]["tokens_estimated"] is True
    assert gw.settled_usage().reserved == 0


def test_client_that_leaves_a_stream_early_is_still_charged(gw: Running) -> None:
    gw.upstream.faults[SMALL] = "slow_stream"
    with httpx.stream(
        "POST",
        f"{gw.url}/v1/chat/completions",
        json=ask(stream=True),
        headers={"Authorization": f"Bearer {gw.secret}"},
        timeout=20,
    ) as response:
        for number, _ in enumerate(response.iter_lines()):
            if number == 4:
                break
    entry = gw.last_decision()
    assert entry["status"] == "client_disconnected"
    assert entry["cost_usd"] > 0
    assert gw.settled_usage().reserved == 0


def _hard() -> list[dict[str, str]]:
    text = "Prove the bound, then compute the maximum total with exactly 3 items at most."
    return [{"role": "user", "content": text}]
