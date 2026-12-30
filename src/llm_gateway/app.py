"""The HTTP surface: OpenAI-compatible chat completions plus a few read-only gateway endpoints."""

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from typing import Annotated, Any

import anyio
from fastapi import Depends, FastAPI, Query, Request
from fastapi.responses import JSONResponse, StreamingResponse
from starlette.types import Receive, Scope, Send

from .config import Settings
from .gateway import NANO, AllTiersFailedError, Gateway, StreamSession
from .request import BadRequestError, ChatRequest
from .router import TIERS
from .store import BudgetExceededError, GatewayKey, Store
from .telemetry import configure_tracing


class ApiError(Exception):
    def __init__(self, status: int, message: str, kind: str, code: str) -> None:
        super().__init__(message)
        self.status = status
        self.body = {"error": {"message": message, "type": kind, "param": None, "code": code}}


class MeteredStreamingResponse(StreamingResponse):
    """Settles the budget however the response ends, even if the client leaves before the start."""

    def __init__(self, session: StreamSession) -> None:
        super().__init__(
            session.lines(),
            media_type="text/event-stream",
            headers={"cache-control": "no-cache", **session.trail.headers()},
        )
        self._session = session

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        try:
            await super().__call__(scope, receive, send)
        finally:
            with anyio.CancelScope(shield=True):
                await self._session.close()


def create_app(settings: Settings, store: Store, gateway: Gateway | None = None) -> FastAPI:
    gateway = gateway or Gateway(settings, store)

    @asynccontextmanager
    async def lifespan(_: FastAPI) -> AsyncIterator[None]:
        provider = configure_tracing()
        yield
        await gateway.upstream.close()
        if provider:
            provider.shutdown()

    app = FastAPI(title="LLM cost gateway", lifespan=lifespan)

    @app.exception_handler(ApiError)
    async def api_error(_: Request, error: ApiError) -> JSONResponse:
        return JSONResponse(error.body, status_code=error.status)

    async def authenticate(request: Request) -> GatewayKey:
        scheme, _, secret = request.headers.get("authorization", "").partition(" ")
        key = store.find_key(secret.strip()) if scheme.lower() == "bearer" else None
        if key is None:
            raise ApiError(
                401,
                "Missing or unknown gateway key. Send it as 'Authorization: Bearer <key>'.",
                "authentication_error",
                "invalid_api_key",
            )
        return key

    async def read_chat(request: Request) -> ChatRequest:
        limit = settings.gateway.max_request_bytes
        body = bytearray()
        async for chunk in request.stream():
            body += chunk
            if len(body) > limit:
                raise ApiError(
                    413,
                    f"The request is larger than {limit} bytes.",
                    "invalid_request_error",
                    "request_too_large",
                )
        try:
            return ChatRequest.parse(json.loads(body))
        except (json.JSONDecodeError, UnicodeDecodeError, RecursionError) as error:
            raise ApiError(
                400, "The request body is not valid JSON.", "invalid_request_error", "invalid_json"
            ) from error
        except BadRequestError as error:
            raise ApiError(400, str(error), "invalid_request_error", "invalid_request") from error

    Key = Annotated[GatewayKey, Depends(authenticate)]

    @app.post("/v1/chat/completions", response_model=None)
    async def chat(request: Request, key: Key) -> JSONResponse | StreamingResponse:
        chat_request = await read_chat(request)
        try:
            if chat_request.stream:
                return MeteredStreamingResponse(await gateway.stream(key, chat_request))
            answer, trail = await gateway.complete(key, chat_request)
        except BudgetExceededError as error:
            left = max(0, error.usage.budget - error.usage.spent - error.usage.reserved)
            # 402 and not 429: client libraries retry 429, and retrying cannot help here.
            raise ApiError(
                402,
                f"This call could cost up to ${error.needed / NANO:.6f}, but only "
                f"${left / NANO:.6f} of this month's budget is free. Lower max_tokens, wait for "
                "running requests to finish or raise the budget.",
                "insufficient_quota",
                "budget_exceeded",
            ) from error
        except AllTiersFailedError as error:
            last = error.last
            if last.kind == "caller":
                raise ApiError(
                    last.status or 400, last.message, "invalid_request_error", "rejected_by_model"
                ) from error
            status = 504 if last.kind == "timeout" else 502
            raise ApiError(status, last.message, "upstream_error", last.kind) from error
        return JSONResponse(answer, headers=trail.headers())

    @app.get("/v1/models")
    async def models(_: Key) -> dict[str, Any]:
        names = ("auto", *TIERS)
        return {
            "object": "list",
            "data": [
                {"id": n, "object": "model", "created": 0, "owned_by": "llm-gateway"} for n in names
            ],
        }

    @app.post("/v1/gateway/route")
    async def explain_route(request: Request, _: Key) -> dict[str, Any]:
        """Show where a chat request would go, without calling a model."""
        decision = gateway.decide(await read_chat(request))
        return {**decision.as_dict(), "model": settings.tiers[decision.tier].model}

    @app.get("/v1/gateway/decisions")
    async def decisions(
        key: Key, limit: Annotated[int, Query(ge=1, le=200)] = 20
    ) -> dict[str, Any]:
        return {"data": store.decisions(key.id, limit)}

    @app.get("/v1/gateway/usage")
    async def usage(key: Key) -> dict[str, Any]:
        used = store.usage(key.id)
        return {
            "key": key.name,
            "monthly_budget_usd": used.budget / NANO,
            "spent_usd": used.spent / NANO,
            "reserved_usd": used.reserved / NANO,
            "prices": "list prices from the gateway config",
        }

    @app.get("/healthz")
    async def health() -> dict[str, Any]:
        return {"status": "ok", "mode": "demo" if settings.demo else "live"}

    return app
