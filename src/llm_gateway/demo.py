"""A small stand-in for a model endpoint. It is used by --demo and by the tests.

It speaks the OpenAI chat format over real HTTP, including streams and tool calls, but there is no
model behind it: every answer says so. Tests can make it misbehave through `faults`.
"""

from __future__ import annotations

import asyncio
import contextlib
import json
import socket
import threading
import time
from collections.abc import AsyncIterator, Iterator
from typing import Any

import uvicorn
from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, Response, StreamingResponse


class DemoUpstream:
    """`faults` maps a model name to one fault: an HTTP status, or one of the words below.

    hang, garbage, empty, no_usage, cut_stream, error_in_stream, slow_stream, truncated,
    bad_tool_json, refusal
    """

    def __init__(self) -> None:
        self.requests: list[dict[str, Any]] = []
        self.faults: dict[str, int | str] = {}
        self.replies: dict[str, str] = {}
        self.app = FastAPI()
        self.app.post("/v1/chat/completions", response_model=None)(self._chat)

    async def _chat(self, request: Request) -> Response:
        body = await request.json()
        self.requests.append(body)
        model = body["model"]
        fault = self.faults.get(model)
        if isinstance(fault, int):
            message = f"simulated status {fault}"
            return JSONResponse({"error": {"message": message}}, status_code=fault)
        if fault == "hang":
            await asyncio.sleep(3)
        if fault == "garbage":
            return Response("<html>not json</html>")
        reply, finish = self._message(body, fault)
        words = len(json.dumps(body["messages"])) // 4
        usage = {
            "prompt_tokens": words,
            "completion_tokens": 25,
            "total_tokens": words + 25,
        }
        head = {"id": "chatcmpl-demo", "created": int(time.time()), "model": model}
        if body.get("stream"):
            events = self._events(head, reply, finish, usage, fault, body)
            return StreamingResponse(events, media_type="text/event-stream")
        answer = {
            **head,
            "object": "chat.completion",
            "choices": [{"index": 0, "message": reply, "finish_reason": finish}],
        }
        if fault != "no_usage":
            answer["usage"] = usage
        return JSONResponse(answer)

    def _message(self, body: dict[str, Any], fault: int | str | None) -> tuple[dict[str, Any], str]:
        last = body["messages"][-1]
        if body.get("tools") and last["role"] != "tool":
            arguments = "{broken" if fault == "bad_tool_json" else '{"city": "Berlin"}'
            function = {"name": body["tools"][0]["function"]["name"], "arguments": arguments}
            call = {"id": "call_demo", "type": "function", "function": function}
            return {"role": "assistant", "content": None, "tool_calls": [call]}, "tool_calls"
        text = self.replies.get(
            body["model"],
            f"[demo] No model was called. A live gateway would now show the answer of "
            f"{body['model']}.",
        )
        if (body.get("response_format") or {}).get("type") and body["model"] not in self.replies:
            text = json.dumps({"demo": True, "note": "No model was called."})
        if fault == "refusal":
            return {"role": "assistant", "content": "", "refusal": "No."}, "content_filter"
        if fault == "empty":
            text = ""
        return {"role": "assistant", "content": text}, "length" if fault == "truncated" else "stop"

    async def _events(
        self,
        head: dict[str, Any],
        message: dict[str, Any],
        finish: str,
        usage: dict[str, Any],
        fault: int | str | None,
        body: dict[str, Any],
    ) -> AsyncIterator[str]:
        def event(choices: list[dict[str, Any]], **extra: Any) -> str:
            chunk = {**head, "object": "chat.completion.chunk", "choices": choices, **extra}
            return f"data: {json.dumps(chunk)}\n\n"

        def delta(value: dict[str, Any], reason: str | None = None) -> str:
            return event([{"index": 0, "delta": value, "finish_reason": reason}])

        if fault == "empty":
            return
        yield delta({"role": "assistant"})
        for call in message.get("tool_calls") or []:
            name, arguments = call["function"]["name"], call["function"]["arguments"]
            start = {**call, "index": 0, "function": {"name": name, "arguments": ""}}
            yield delta({"tool_calls": [start]})
            for piece in (arguments[:5], arguments[5:]):
                yield delta({"tool_calls": [{"index": 0, "function": {"arguments": piece}}]})
        for word in (message.get("content") or "").split(" "):
            yield delta({"content": f"{word} "})
            if fault == "cut_stream":
                return
            if fault == "error_in_stream":
                yield 'data: {"error": {"message": "simulated"}}\n\n'
                return
            await asyncio.sleep(0.2 if fault == "slow_stream" else 0.005)
        yield delta({}, finish)
        if (body.get("stream_options") or {}).get("include_usage") and fault != "no_usage":
            yield event([], usage=usage)
        yield "data: [DONE]\n\n"

    @contextlib.contextmanager
    def serve(self) -> Iterator[str]:
        with serve_app(self.app) as origin:
            yield f"{origin}/v1"


@contextlib.contextmanager
def serve_app(app: FastAPI) -> Iterator[str]:
    """Listen on a free loopback port in a background thread and yield the origin."""
    listener = socket.create_server(("127.0.0.1", 0))
    port = listener.getsockname()[1]
    server = uvicorn.Server(uvicorn.Config(app, log_level="error"))
    thread = threading.Thread(target=server.run, kwargs={"sockets": [listener]}, daemon=True)
    thread.start()
    while not server.started:
        time.sleep(0.01)
    try:
        yield f"http://127.0.0.1:{port}"
    finally:
        server.should_exit = True
        thread.join(timeout=5)
