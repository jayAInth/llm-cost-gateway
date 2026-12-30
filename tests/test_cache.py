from __future__ import annotations

from typing import Any

import pytest
from conftest import MEDIUM, SMALL, Running, Start, ask

from llm_gateway.cache import differs_in_detail
from llm_gateway.config import ConfigError, Settings


def cache_state(gw: Running, body: dict[str, Any], secret: str | None = None) -> str:
    response = gw.post(body, secret)
    assert response.status_code == 200
    return response.headers["x-gateway-cache"]


def test_repeated_request_is_served_from_cache_for_free(gw: Running) -> None:
    first, second = gw.post(ask()), gw.post(ask())
    assert first.headers["x-gateway-cache"] == "miss"
    assert second.headers["x-gateway-cache"] == "exact"
    assert second.json() == first.json()
    assert float(second.headers["x-gateway-cost-usd"]) == 0
    assert len(gw.upstream.requests) == 1


def test_cache_keeps_working_after_many_requests(gw: Running) -> None:
    # The first version shut its worker pool down and then failed with
    # "cannot schedule new futures after shutdown".
    for i in range(30):
        assert cache_state(gw, ask(f"question {i}")) == "miss"
    for i in range(30):
        assert cache_state(gw, ask(f"question {i}")) == "exact"


def test_answers_never_cross_api_keys(gw: Running) -> None:
    _, other = gw.store.create_key("other", 10**9)
    gw.post(ask())
    assert cache_state(gw, ask(), other) == "miss"
    assert cache_state(gw, ask(), other) == "exact"


@pytest.mark.parametrize(
    "change",
    [
        {"model": "small"},
        {"model": "medium"},
        {"max_tokens": 50},
        {"seed": 7},
        {"top_p": 0.5},
        {"user": "somebody-else"},
        {"response_format": {"type": "json_object"}},
        {"some_future_parameter": True},
        {"tools": [{"type": "function", "function": {"name": "f"}}]},
        {"gateway": {"min_tier": "medium"}},
        {
            "messages": [
                {"role": "system", "content": "Answer in French."},
                {"role": "user", "content": "What is the capital of Peru?"},
            ]
        },
    ],
)
def test_any_difference_in_the_request_is_a_miss(gw: Running, change: dict[str, Any]) -> None:
    gw.post(ask())
    assert cache_state(gw, ask() | change) == "miss"


@pytest.mark.parametrize(
    "change", [{"temperature": 0.7}, {"stream": True}, {"gateway": {"cache": "off"}}]
)
def test_requests_that_bypass_the_cache(gw: Running, change: dict[str, Any]) -> None:
    for _ in range(2):
        assert cache_state(gw, ask(**change)) == "off"
    assert len(gw.upstream.requests) == 2


def test_operator_can_switch_the_cache_off(start: Start) -> None:
    gw = start(cache={"exact": False})
    assert [cache_state(gw, ask()) for _ in range(2)] == ["off", "off"]


def test_cached_answers_expire(gw: Running) -> None:
    gw.post(ask())
    gw.store._clock = lambda: 4e9
    assert cache_state(gw, ask()) == "miss"


# --- semantic cache ----------------------------------------------------------------------------


def same_vector(_: str) -> list[float]:
    """The worst possible embedding: it finds all texts identical."""
    return [1.0, 0.0]


@pytest.fixture
def semantic(start: Start) -> Running:
    return start(cache={"semantic": True}, router={"policy": "rules"}, embed=same_vector)


OPT_IN = {"gateway": {"cache": "semantic"}}


def test_paraphrase_hits_only_after_opt_in(semantic: Running) -> None:
    semantic.post(ask("How do I reset my password?", **OPT_IN))
    assert cache_state(semantic, ask("How can I reset my password?", **OPT_IN)) == "semantic"
    assert cache_state(semantic, ask("How may I reset my password?")) == "miss"


def test_opt_in_does_nothing_when_the_operator_has_it_off(start: Start) -> None:
    gw = start(embed=same_vector)
    gw.post(ask("How do I reset my password?", **OPT_IN))
    assert cache_state(gw, ask("How can I reset my password?", **OPT_IN)) == "miss"


def test_semantic_answers_never_cross_keys_or_system_prompts(semantic: Running) -> None:
    _, other = semantic.store.create_key("other", 10**9)
    semantic.post(ask("How do I reset my password?", **OPT_IN))
    paraphrase = "How can I reset my password?"
    assert cache_state(semantic, ask(paraphrase, **OPT_IN), other) == "miss"
    system = {"role": "system", "content": "You support the admin app."}
    messages = [system, {"role": "user", "content": paraphrase}]
    assert cache_state(semantic, ask(**OPT_IN) | {"messages": messages}) == "miss"
    assert cache_state(semantic, ask(paraphrase, max_tokens=9, **OPT_IN)) == "miss"


def test_semantic_hit_needs_an_answer_from_a_strong_enough_tier(semantic: Running) -> None:
    semantic.post(ask("Hello there friend", **OPT_IN))
    harder = ask("Hello there, implement a refactor", **OPT_IN)
    assert cache_state(semantic, harder) == "miss"
    assert semantic.models_called() == [SMALL, MEDIUM]


def test_low_similarity_is_a_miss(start: Start) -> None:
    gw = start(cache={"semantic": True}, embed=lambda t: [1.0, 0.0] if "cat" in t else [0.0, 1.0])
    gw.post(ask("tell me about a cat", **OPT_IN))
    assert cache_state(gw, ask("tell me about a dog", **OPT_IN)) == "miss"


@pytest.mark.parametrize(
    ("a", "b"),
    [
        ("Refund within 14 days?", "Refund within 30 days?"),
        ("Is 1.5 enough?", "Is 1,5 enough?"),
        ("Is it allowed?", "Is it not allowed?"),
        ("You can cancel", "You can't cancel"),
        ("Darf ich das?", "Darf ich das nicht?"),
        ("Translate 'cat'", "Translate 'dog'"),
        ("What is the capital of Peru?", "What is the capital of Chile?"),
        ("Is it safe before surgery?", "Is it safe after surgery?"),
        ("Convert 5 miles to kilometres.", "Convert 5 kilometres to miles."),
        ("Kann ich vor dem Abflug stornieren?", "Kann ich nach dem Abflug stornieren?"),
    ],
)
def test_details_that_block_a_semantic_hit(a: str, b: str) -> None:
    assert differs_in_detail(a, b)
    assert not differs_in_detail(a, a)


def test_semantic_cache_without_the_extra_package_is_explained(
    start: Start, monkeypatch: pytest.MonkeyPatch
) -> None:
    import sys

    from llm_gateway.cache import load_embedder

    monkeypatch.setitem(sys.modules, "fastembed", None)
    with pytest.raises(ConfigError, match="--extra semantic"):
        load_embedder(Settings.load(demo_url="http://x").cache.embedding_model)
