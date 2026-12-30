"""Reads an OpenAI chat request without narrowing it: unknown fields still reach the model."""

from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .router import TIERS, RequestShape, Tier, estimate_tokens

TOKENS_PER_IMAGE = 5_000  # deliberately high, only used for budget reservations and size guards
MAX_CHOICES = 8


class BadRequestError(Exception):
    pass


class GatewayOptions(BaseModel):
    """The optional `gateway` object in the request body. It is removed before the call upstream."""

    model_config = ConfigDict(extra="forbid")

    min_tier: Tier = "small"
    must_include: list[str] = Field(default_factory=list, max_length=20)
    cache: Literal["exact", "semantic", "off"] = "exact"


@dataclass(frozen=True)
class ChatRequest:
    body: dict[str, Any]  # what the caller sent, without the `gateway` object
    options: GatewayOptions
    pinned_tier: Tier | None
    shape: RequestShape
    max_input_tokens: int  # pessimistic, for reservations
    output_limit: int | None
    choices: int
    stream: bool

    @classmethod
    def parse(cls, raw: Any) -> ChatRequest:
        if not isinstance(raw, dict):
            raise BadRequestError("The request body must be a JSON object.")
        body = dict(raw)
        try:
            options = GatewayOptions.model_validate(body.pop("gateway", {}))
        except ValidationError as error:
            first = error.errors()[0]
            raise BadRequestError(
                f"gateway.{'.'.join(map(str, first['loc']))}: {first['msg']}"
            ) from error

        model = body.get("model", "auto")
        if model != "auto" and model not in TIERS:
            raise BadRequestError("model must be 'auto', 'small', 'medium' or 'large'.")
        messages = body.get("messages")
        if not isinstance(messages, list) or not messages:
            raise BadRequestError("messages must be a non-empty list.")
        if not all(isinstance(m, dict) and isinstance(m.get("role"), str) for m in messages):
            raise BadRequestError("Every message needs a role.")
        if not isinstance(body.get("stream", False), bool):
            raise BadRequestError("stream must be true or false.")

        for name, kind in (("tools", list), ("response_format", dict), ("stream_options", dict)):
            if not isinstance(body.get(name), kind | None):
                raise BadRequestError(f"{name} has the wrong type.")

        texts = [_content(m.get("content")) for m in messages]
        last_user = next(
            (t for m, t in zip(messages[::-1], texts[::-1], strict=True) if m["role"] == "user"),
            ("", 0),
        )
        images = sum(count for _, count in texts)
        extras = json.dumps([body.get("tools"), body.get("response_format")], ensure_ascii=False)
        calls = json.dumps([m.get("tool_calls") for m in messages if m.get("tool_calls")])
        everything = "".join(t for t, _ in texts) + extras + calls
        output_limit = _whole_number(body, "max_completion_tokens") or _whole_number(
            body, "max_tokens"
        )
        return cls(
            body=body,
            options=options,
            pinned_tier=None if model == "auto" else model,
            shape=RequestShape(
                text=last_user[0],
                input_tokens=estimate_tokens(everything) + images * TOKENS_PER_IMAGE,
                has_tools=bool(body.get("tools")),
                has_images=images > 0,
            ),
            max_input_tokens=len(everything.encode()) // 2
            + 20 * len(messages)
            + images * TOKENS_PER_IMAGE,
            output_limit=output_limit,
            choices=_whole_number(body, "n", MAX_CHOICES) or 1,
            stream=body.get("stream", False),
        )

    @property
    def wants_json(self) -> bool:
        kind = (self.body.get("response_format") or {}).get("type")
        return kind in ("json_object", "json_schema")

    @property
    def wants_usage(self) -> bool:
        return bool((self.body.get("stream_options") or {}).get("include_usage"))


def _content(content: Any) -> tuple[str, int]:
    """Return (text, number of non-text parts) of a message content."""
    if content is None:
        return "", 0
    if isinstance(content, str):
        return content, 0
    if not isinstance(content, list) or not all(isinstance(p, dict) for p in content):
        raise BadRequestError("Message content must be text or a list of content parts.")
    texts = [str(p.get("text", "")) for p in content if p.get("type") == "text"]
    return "\n".join(texts), len(content) - len(texts)


def _whole_number(body: dict[str, Any], name: str, maximum: int = 1_000_000) -> int | None:
    value = body.get(name)
    if value is None:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or not 1 <= value <= maximum:
        raise BadRequestError(f"{name} must be a whole number between 1 and {maximum}.")
    return value
