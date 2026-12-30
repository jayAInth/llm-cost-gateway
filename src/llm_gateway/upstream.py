"""HTTP calls to OpenAI-compatible model endpoints."""

from __future__ import annotations

import asyncio
import json
from collections.abc import AsyncIterator, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from typing import Any, cast

import anyio
import httpx

from .config import Settings
from .request import ChatRequest
from .router import Tier

RETRYABLE = frozenset({408, 409, 425, 429, 500, 502, 503, 504, 529})
CALLER_ERRORS = frozenset({400, 413, 422})


@dataclass
class UpstreamError(Exception):
    kind: str  # timeout, connection, rate_limit, server_error, bad_response, caller, configuration
    message: str
    status: int | None = None

    @property
    def try_another_tier(self) -> bool:
        # A wrong key or model name is not hidden by silently paying for another tier.
        return self.kind not in ("caller", "configuration")


class Stream:
    """An open server-sent event stream whose first event has already arrived."""

    def __init__(
        self, response: httpx.Response, events: AsyncIterator[dict[str, Any]], first: dict[str, Any]
    ) -> None:
        self._response = response
        self._events = events
        self._first = first

    async def __aiter__(self) -> AsyncIterator[dict[str, Any]]:
        yield self._first
        async for event in self._events:
            yield event

    async def close(self) -> None:
        with anyio.CancelScope(shield=True):
            await self._response.aclose()


class Upstream:
    def __init__(self, settings: Settings) -> None:
        self._settings = settings
        self._client = httpx.AsyncClient()

    async def close(self) -> None:
        await self._client.aclose()

    def output_limit(self, tier: Tier, request: ChatRequest) -> int:
        return request.output_limit or self._settings.tiers[tier].max_output_tokens

    def _build(self, tier: Tier, request: ChatRequest) -> httpx.Request:
        config = self._settings.tiers[tier]
        endpoint = self._settings.endpoints[tier]
        body = {**request.body, "model": config.model}
        body.pop("max_tokens", None)
        body.pop("max_completion_tokens", None)
        body[self._settings.gateway.max_tokens_field] = self.output_limit(tier, request)
        if request.stream:
            # Always ask for token counts, otherwise a streamed answer could not be billed.
            options = body.get("stream_options") or {}
            body["stream_options"] = {**options, "include_usage": True}
        return self._client.build_request(
            "POST",
            f"{endpoint.base_url}/chat/completions",
            json=body,
            headers={"Authorization": f"Bearer {endpoint.api_key}"},
            timeout=config.timeout_seconds,
        )

    async def _send(self, tier: Tier, request: ChatRequest) -> httpx.Response:
        response = await self._client.send(self._build(tier, request), stream=True)
        if response.is_success:
            return response
        try:
            await response.aread()
        finally:
            await response.aclose()
        raise _error_from(response)

    async def complete(self, tier: Tier, request: ChatRequest) -> dict[str, Any]:
        """The tier's timeout covers the whole answer, not just each network read."""
        seconds = self._settings.tiers[tier].timeout_seconds
        with _translated_errors(seconds):
            async with asyncio.timeout(seconds):
                response = await self._send(tier, request)
                try:
                    await response.aread()
                finally:
                    await response.aclose()
            answer = response.json()
        if not _is_chat_answer(answer):
            raise UpstreamError("bad_response", "The model endpoint sent an unexpected answer.")
        return cast(dict[str, Any], answer)

    async def stream(self, tier: Tier, request: ChatRequest) -> Stream:
        """Return once the first event is here. Until then another tier can still take over."""
        seconds = self._settings.tiers[tier].timeout_seconds
        response: httpx.Response | None = None
        try:
            with _translated_errors(seconds):
                async with asyncio.timeout(seconds):
                    response = await self._send(tier, request)
                    events = _events(response, seconds)
                    first = await anext(events, None)
            if first is None:
                raise UpstreamError("bad_response", "The model endpoint sent an empty stream.")
        except BaseException:
            if response is not None:
                with anyio.CancelScope(shield=True):
                    await response.aclose()
            raise
        return Stream(response, events, first)


@contextmanager
def _translated_errors(seconds: float) -> Iterator[None]:
    try:
        yield
    except (TimeoutError, httpx.TimeoutException) as error:
        raise UpstreamError("timeout", f"No answer within {seconds:g} seconds.") from error
    except httpx.HTTPError as error:
        raise UpstreamError("connection", "Could not reach the model endpoint.") from error
    except json.JSONDecodeError as error:
        raise UpstreamError("bad_response", "The model endpoint did not send JSON.") from error


async def _events(response: httpx.Response, seconds: float) -> AsyncIterator[dict[str, Any]]:
    finished = False
    with _translated_errors(seconds):
        async for line in response.aiter_lines():
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                finished = True
                break
            event = json.loads(data)
            if isinstance(event, dict) and event.get("error"):
                raise UpstreamError("server_error", "The model endpoint reported an error.")
            # Not every server sends [DONE], but a finish reason also means nothing is missing.
            finished = finished or any(c.get("finish_reason") for c in event.get("choices") or [])
            yield event
    if not finished:
        raise UpstreamError("connection", "The model endpoint ended the stream early.")


def _is_chat_answer(answer: Any) -> bool:
    return (
        isinstance(answer, dict)
        and isinstance(answer.get("choices"), list)
        and all(
            isinstance(c, dict) and isinstance(c.get("message"), dict) for c in answer["choices"]
        )
        and isinstance(answer.get("usage") or {}, dict)
    )


def _error_from(response: httpx.Response) -> UpstreamError:
    status = response.status_code
    if status in CALLER_ERRORS:
        try:
            message = str(response.json()["error"]["message"])
        except (ValueError, KeyError, TypeError):
            message = "The model endpoint rejected the request."
        return UpstreamError("caller", message, status)
    if status in RETRYABLE or status >= 500:
        kind = "rate_limit" if status == 429 else "server_error"
        return UpstreamError(kind, f"The model endpoint answered with status {status}.", status)
    return UpstreamError(
        "configuration",
        f"The model endpoint answered with status {status}. Check its URL, key and model name.",
        status,
    )
