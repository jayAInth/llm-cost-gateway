from __future__ import annotations

import threading
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from pathlib import Path

import pytest
from conftest import SMALL, Start, ask

from llm_gateway.store import BudgetExceededError, Store


def reserve_quietly(store: Store, key: str, amount: int) -> str | None:
    try:
        return store.reserve(key, amount, 60)
    except BudgetExceededError:
        return None


def test_parallel_requests_cannot_overspend(start: Start) -> None:
    # The large tier may cost up to 1,000 output tokens x $20 per million = $0.02 per call plus a
    # little input, so $0.10 leaves room for four calls at the same time and never for five.
    gw = start(budget_usd=0.10)
    gw.upstream.faults["claude-opus-5-6"] = "slow_stream"
    body = ask(model="large", max_tokens=1000, stream=True)
    gw.upstream.replies["claude-opus-5-6"] = "one two three four five six"
    with ThreadPoolExecutor(20) as pool:
        codes = list(pool.map(lambda _: gw.post(body).status_code, range(20)))
    assert codes.count(200) == 4
    assert codes.count(402) == 16
    assert len(gw.upstream.requests) == 4, "refused calls must never reach the model"
    usage = gw.settled_usage()
    assert usage.reserved == 0
    assert 0 < usage.spent <= usage.budget


def test_separate_processes_share_one_budget(tmp_path: Path) -> None:
    """Every worker has its own connection to the same file, as separate processes would."""
    path = str(tmp_path / "shared.db")
    key, _ = Store(path).create_key("shared", 1000)
    barrier = threading.Barrier(8)

    def worker(_: int) -> int:
        store = Store(path)
        barrier.wait()
        won = sum(reserve_quietly(store, key, 10) is not None for _ in range(50))
        store.close()
        return won

    with ThreadPoolExecutor(8) as pool:
        assert sum(pool.map(worker, range(8))) == 100


def test_refusal_is_402_with_the_numbers(start: Start) -> None:
    gw = start(budget_usd=0.000001)
    response = gw.post(ask())
    assert response.status_code == 402
    error = response.json()["error"]
    assert error["code"] == "budget_exceeded"
    assert "$0.000001" in error["message"]
    assert gw.upstream.requests == []
    assert gw.last_decision()["status"] == "budget_exceeded"


def test_refused_stream_is_402_and_not_a_broken_stream(start: Start) -> None:
    assert start(budget_usd=0).post(ask(stream=True)).status_code == 402


def test_a_paid_answer_is_returned_when_escalation_is_too_expensive(start: Start) -> None:
    gw = start(budget_usd=0.01)  # enough for the small tier, not for the medium worst case
    gw.upstream.faults[SMALL] = "empty"
    response = gw.post(ask())
    assert response.status_code == 200
    assert response.headers["x-gateway-validation"] == "failed"


def test_missing_usage_is_estimated_and_not_free(start: Start) -> None:
    gw = start()
    gw.upstream.faults[SMALL] = "no_usage"
    gw.post(ask())
    assert gw.last_decision()["attempts"][0]["tokens_estimated"] is True
    assert gw.store.usage(gw.key_id).spent > 0


def test_several_choices_are_reserved(start: Start) -> None:
    gw = start(budget_usd=0.03)
    assert gw.post(ask(model="large", max_tokens=1000)).status_code == 200
    assert gw.post(ask(model="large", max_tokens=1000, n=2)).status_code == 402


def test_costs_match_the_price_list(start: Start) -> None:
    gw = start()
    response = gw.post(ask(model="large"))
    usage = response.json()["usage"]
    expected = usage["prompt_tokens"] * 4e-6 + usage["completion_tokens"] * 20e-6
    assert float(response.headers["x-gateway-cost-usd"]) == pytest.approx(expected)
    assert gw.get("/v1/gateway/usage")["spent_usd"] == pytest.approx(expected)


def test_budget_starts_again_each_month_and_lost_reservations_expire(tmp_path: Path) -> None:
    now = datetime(2026, 1, 31, 23, 59, tzinfo=UTC).timestamp()
    store = Store(str(tmp_path / "clock.db"), clock=lambda: now)
    key, _ = store.create_key("k", 100)
    store.settle(store.reserve(key, 60, 60), key, 60)
    store.reserve(key, 40, 60)  # the process dies here and never settles
    assert reserve_quietly(store, key, 1) is None
    now += 61
    assert store.usage(key).reserved == 0
    assert store.usage(key).spent == 0, "February"
    assert reserve_quietly(store, key, 100)
