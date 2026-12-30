"""End-to-end behaviour over real HTTP, partly through the official OpenAI client."""

from __future__ import annotations

import json

import httpx
import pytest
from conftest import LARGE, MEDIUM, SMALL, Running, Start, ask
from openai import APIStatusError

TOOLS = [
    {
        "type": "function",
        "function": {
            "name": "get_weather",
            "parameters": {"type": "object", "properties": {"city": {"type": "string"}}},
        },
    }
]


def test_chat_request_returns_an_answer_and_explains_itself(gw: Running) -> None:
    # The first version of this project answered every chat request with status 500.
    response = gw.post(ask())
    assert response.status_code == 200
    assert "[demo]" in response.json()["choices"][0]["message"]["content"]
    assert response.headers["x-gateway-routed-tier"] == "small"
    entry = gw.get("/v1/gateway/decisions")["data"][0]
    assert entry["id"] == response.headers["x-gateway-request-id"]
    assert entry["reasons"][0]["id"] == "simple_task"
    assert entry["attempts"][0]["model"] == SMALL
    assert "Peru" not in json.dumps(entry), "prompts must not end up in the log"


def test_unknown_parameters_reach_the_model_and_gateway_options_do_not(gw: Running) -> None:
    gw.post(ask(reasoning_effort="low", gateway={"min_tier": "medium"}))
    sent = gw.upstream.requests[0]
    assert sent["reasoning_effort"] == "low"
    assert "gateway" not in sent
    assert sent["model"] == MEDIUM


def test_openai_client_without_streaming(gw: Running) -> None:
    answer = gw.openai().chat.completions.create(
        model="large", messages=[{"role": "user", "content": "Hello"}]
    )
    assert answer.model == LARGE
    assert answer.usage and answer.usage.completion_tokens == 25


def test_openai_client_streaming_is_metered(gw: Running) -> None:
    chunks = list(
        gw.openai().chat.completions.create(
            model="auto", messages=[{"role": "user", "content": "Hello"}], stream=True
        )
    )
    text = "".join(c.choices[0].delta.content or "" for c in chunks)
    assert text.startswith("[demo]")
    assert all(c.usage is None for c in chunks), "usage was not requested by the caller"
    assert chunks[-1].choices[0].finish_reason == "stop"
    entry = gw.last_decision()
    assert entry["attempts"][0]["output_tokens"] == 25
    assert entry["cost_usd"] > 0


def test_streaming_passes_usage_when_asked(gw: Running) -> None:
    chunks = list(
        gw.openai().chat.completions.create(
            model="auto",
            messages=[{"role": "user", "content": "Hello"}],
            stream=True,
            stream_options={"include_usage": True},
        )
    )
    assert chunks[-1].usage and chunks[-1].usage.completion_tokens == 25


def test_stream_arrives_in_pieces_and_not_all_at_once(gw: Running) -> None:
    gw.upstream.faults[SMALL] = "slow_stream"
    with httpx.stream(
        "POST",
        f"{gw.url}/v1/chat/completions",
        json=ask(stream=True),
        headers={"Authorization": f"Bearer {gw.secret}"},
        timeout=20,
    ) as response:
        next(response.iter_lines())
        assert gw.store.decisions(gw.key_id, 1) == [], "first event arrived before the stream ended"


def test_tool_calls_pass_through(gw: Running) -> None:
    answer = gw.openai().chat.completions.create(
        model="auto",
        messages=[{"role": "user", "content": "Weather in Berlin?"}],
        tools=TOOLS,  # type: ignore[arg-type]
    )
    call = answer.choices[0].message.tool_calls[0]  # type: ignore[index]
    assert call.function.name == "get_weather"  # type: ignore[union-attr]
    assert json.loads(call.function.arguments) == {"city": "Berlin"}  # type: ignore[union-attr]
    assert gw.upstream.requests[0]["tools"] == TOOLS
    assert answer.model == MEDIUM, "requests with tools start at the medium tier"


def test_tool_calls_pass_through_a_stream(gw: Running) -> None:
    arguments, names = "", []
    for chunk in gw.openai().chat.completions.create(
        model="auto",
        messages=[{"role": "user", "content": "Weather in Berlin?"}],
        tools=TOOLS,  # type: ignore[arg-type]
        stream=True,
    ):
        for call in chunk.choices[0].delta.tool_calls or []:
            assert call.function
            names += [call.function.name] if call.function.name else []
            arguments += call.function.arguments or ""
    assert names == ["get_weather"]
    assert json.loads(arguments) == {"city": "Berlin"}


def test_tool_results_can_be_sent_back(gw: Running) -> None:
    call = {
        "id": "c1",
        "type": "function",
        "function": {"name": "get_weather", "arguments": "{}"},
    }
    messages = [
        {"role": "user", "content": "Weather?"},
        {"role": "assistant", "content": None, "tool_calls": [call]},
        {"role": "tool", "tool_call_id": "c1", "content": "12 degrees"},
    ]
    response = gw.post({"messages": messages, "tools": TOOLS})
    assert response.status_code == 200
    assert gw.upstream.requests[0]["messages"] == messages


@pytest.mark.parametrize(
    ("body", "part"),
    [
        ([], "JSON object"),
        ({}, "messages"),
        ({"messages": []}, "messages"),
        ({"messages": ["hi"]}, "role"),
        ({"messages": [{"role": "user", "content": 5}]}, "content"),
        (ask(model="gpt-unknown"), "model must be"),
        (ask(max_tokens=0), "max_tokens"),
        (ask(max_tokens=-5), "max_tokens"),
        (ask(max_tokens=True), "max_tokens"),
        (ask(n=1000), "n must be"),
        (ask(stream="yes"), "stream"),
        (ask(gateway={"typo": 1}), "gateway.typo"),
        (ask(gateway={"min_tier": "huge"}), "gateway.min_tier"),
        (ask(gateway="x"), "gateway"),
        (ask(response_format="json"), "response_format"),
        (ask(tools="none"), "tools"),
        (ask(stream_options="x"), "stream_options"),
    ],
)
def test_bad_requests_get_a_clear_400(gw: Running, body: object, part: str) -> None:
    response = gw.post(body)
    assert response.status_code == 400
    assert part in response.json()["error"]["message"]
    assert gw.upstream.requests == []


def test_body_that_is_not_json(gw: Running) -> None:
    headers = {"Authorization": f"Bearer {gw.secret}"}
    url = f"{gw.url}/v1/chat/completions"
    assert httpx.post(url, content=b"{nope", headers=headers).status_code == 400
    assert httpx.post(url, content=b"\xff\xfe", headers=headers).status_code == 400


def test_oversized_body_is_refused(start: Start) -> None:
    gw = start(gateway={"max_request_bytes": 500})
    assert gw.post(ask("x" * 600)).status_code == 413


@pytest.mark.parametrize("header", [{}, {"Authorization": "Bearer wrong"}, {"Authorization": "x"}])
def test_every_endpoint_needs_a_key(gw: Running, header: dict[str, str]) -> None:
    for method, path in [
        ("POST", "/v1/chat/completions"),
        ("POST", "/v1/gateway/route"),
        ("GET", "/v1/models"),
        ("GET", "/v1/gateway/decisions"),
        ("GET", "/v1/gateway/usage"),
    ]:
        assert httpx.request(method, gw.url + path, headers=header).status_code == 401
    assert httpx.get(gw.url + "/healthz").json() == {"status": "ok", "mode": "demo"}


def test_revoked_key_stops_working(gw: Running) -> None:
    assert gw.store.revoke_key(gw.key_id)
    assert gw.post(ask()).status_code == 401


def test_decisions_are_private_to_a_key(gw: Running) -> None:
    gw.post(ask())
    _, other = gw.store.create_key("other", 10**9)
    assert gw.get("/v1/gateway/decisions", other)["data"] == []


def test_route_can_be_explained_without_calling_a_model(start: Start) -> None:
    gw = start(router={"policy": "rules"})
    response = httpx.post(
        f"{gw.url}/v1/gateway/route",
        json=ask("What is the maximum total value? Compute the optimal choice."),
        headers={"Authorization": f"Bearer {gw.secret}"},
    )
    assert response.json()["tier"] == "large"
    assert response.json()["model"] == LARGE
    assert gw.upstream.requests == []


def test_rejection_by_the_model_is_passed_on(gw: Running) -> None:
    gw.upstream.faults[SMALL] = 400
    with pytest.raises(APIStatusError) as error:
        gw.openai().chat.completions.create(
            model="auto", messages=[{"role": "user", "content": "Hello"}]
        )
    assert error.value.status_code == 400
    assert "simulated status 400" in error.value.message
    assert gw.models_called() == [SMALL], "another tier would reject the same request"
