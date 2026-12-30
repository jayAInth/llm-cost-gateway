"""Cheap checks on an answer that justify asking a stronger model.

They only catch answers that are visibly unusable. They cannot tell whether an answer is right.
"""

from __future__ import annotations

import json
from typing import Any

from .request import ChatRequest


def problem_with(answer: dict[str, Any], request: ChatRequest) -> str | None:
    """Return why the answer is unusable, or None."""
    choices = answer.get("choices")
    if not isinstance(choices, list) or not choices:
        return "no choices"
    for choice in choices:
        problem = _choice_problem(choice, request)
        if problem:
            return problem
    return None


def _choice_problem(choice: dict[str, Any], request: ChatRequest) -> str | None:
    message = choice.get("message") or {}
    finish = choice.get("finish_reason")
    if finish == "content_filter" or message.get("refusal"):
        return None  # A refusal is an answer. Do not shop around for a model that says yes.
    if message.get("tool_calls"):
        return _tool_call_problem(message["tool_calls"], request)
    content = message.get("content") or ""
    if not content.strip():
        return "empty answer"
    if finish == "length":
        # The caller's own limit was reached: a stronger model would hit it too.
        return None if request.output_limit else "answer was cut off"
    if request.wants_json:
        problem = _json_problem(content, request)
        if problem:
            return problem
    missing = [text for text in request.options.must_include if text not in content]
    return f"required text is missing: {missing[0]!r}" if missing else None


def _tool_call_problem(calls: list[dict[str, Any]], request: ChatRequest) -> str | None:
    offered = {(t.get("function") or {}).get("name") for t in request.body.get("tools") or []}
    for call in calls:
        function = call.get("function") or {}
        if function.get("name") not in offered:
            return "called a tool that was not offered"
        try:
            json.loads(function.get("arguments") or "{}")
        except json.JSONDecodeError:
            return "tool arguments are not valid JSON"
    return None


def _json_problem(content: str, request: ChatRequest) -> str | None:
    try:
        value = json.loads(content)
    except json.JSONDecodeError:
        return "not valid JSON"
    wrapper = request.body["response_format"].get("json_schema") or {}
    required = (wrapper.get("schema") or {}).get("required") or []
    if required and not (isinstance(value, dict) and all(name in value for name in required)):
        return "JSON lacks required fields"
    return None
