"""The request flow: route, look in the cache, reserve budget, call, check, escalate, log."""

from __future__ import annotations

import json
import secrets
import time
from collections.abc import AsyncIterator
from dataclasses import asdict, dataclass, field
from typing import Any

from opentelemetry import trace

from . import telemetry
from .cache import AnswerCache
from .config import Settings
from .request import ChatRequest
from .router import TIERS, Reason, RouteDecision, Router, Tier
from .store import BudgetExceededError, GatewayKey, Store
from .upstream import Stream, Upstream, UpstreamError
from .validate import problem_with

NANO = 1_000_000_000


@dataclass
class Attempt:
    tier: Tier
    model: str
    outcome: str = "started"  # ok, an UpstreamError kind, "unusable: ..." or "client_disconnected"
    input_tokens: int = 0
    output_tokens: int = 0
    cost_usd: float = 0.0
    seconds: float = 0.0
    tokens_estimated: bool = False


@dataclass
class Trail:
    """What happened to one request. It becomes the decision log entry and the headers."""

    request_id: str
    requested: str
    decision: RouteDecision
    stream: bool
    cache: str = "miss"
    served_tier: Tier | None = None
    validation: str | None = None  # why the final answer still looks unusable
    status: str = "ok"
    attempts: list[Attempt] = field(default_factory=list)

    @property
    def cost_usd(self) -> float:
        return round(sum(a.cost_usd for a in self.attempts), 9)

    def entry(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "requested": self.requested,
            "routed_tier": self.decision.tier,
            "served_tier": self.served_tier,
            "score": self.decision.score,
            "margin": self.decision.margin,
            "reasons": [asdict(r) for r in self.decision.reasons],
            "cache": self.cache,
            "stream": self.stream,
            "validation": self.validation,
            "cost_usd": self.cost_usd,
            "attempts": [asdict(a) for a in self.attempts],
        }

    def headers(self) -> dict[str, str]:
        headers = {
            "x-gateway-request-id": self.request_id,
            "x-gateway-routed-tier": self.decision.tier,
            "x-gateway-served-tier": self.served_tier or "none",
            "x-gateway-cache": self.cache,
            "x-gateway-attempts": str(len(self.attempts)),
        }
        if not self.stream:  # a stream's cost is only known after its last event
            headers["x-gateway-cost-usd"] = f"{self.cost_usd:.9f}"
        if self.validation:
            headers["x-gateway-validation"] = "failed"
        return headers


class AllTiersFailedError(Exception):
    def __init__(self, last: UpstreamError) -> None:
        super().__init__(last.message)
        self.last = last


class Gateway:
    def __init__(
        self,
        settings: Settings,
        store: Store,
        upstream: Upstream | None = None,
        cache: AnswerCache | None = None,
        tracer: trace.Tracer | None = None,
    ) -> None:
        self.settings = settings
        self.store = store
        self.upstream = upstream or Upstream(settings)
        self.cache = cache or AnswerCache(store, settings)
        self._router = Router(small_first=settings.router.policy == "small_first")
        self._tracer = tracer or trace.get_tracer("llm_gateway")

    # --- routing ----------------------------------------------------------------------------

    def decide(self, request: ChatRequest) -> RouteDecision:
        if request.pinned_tier:
            reason = Reason("pinned", 0, f"caller asked for the {request.pinned_tier} tier")
            return RouteDecision(request.pinned_tier, 0, 0, [reason])
        decision = self._router.route(request.shape)
        minimum = request.options.min_tier
        if TIERS.index(minimum) > TIERS.index(decision.tier):
            reason = Reason("min_tier", 0, f"caller allows no tier below {minimum}")
            return RouteDecision(
                minimum, decision.score, decision.margin, [*decision.reasons, reason]
            )
        return decision

    def _floor(self, request: ChatRequest) -> int:
        """The weakest tier that may serve this request, even when others are down."""
        guard_only = self._router.route(
            type(request.shape)(
                text="",
                input_tokens=request.shape.input_tokens,
                has_tools=request.shape.has_tools,
                has_images=request.shape.has_images,
            )
        )
        return max(TIERS.index(guard_only.tier), TIERS.index(request.options.min_tier))

    def _next_tier(self, request: ChatRequest, trail: Trail, stronger_only: bool) -> Tier | None:
        """Go up first. Go down only when nothing above works, because a weak answer beats none."""
        if request.pinned_tier or len(trail.attempts) >= self.settings.gateway.max_attempts:
            return None
        tried = {a.tier for a in trail.attempts}
        current = TIERS.index(trail.attempts[-1].tier)
        above = [t for t in TIERS[current + 1 :] if t not in tried]
        if above:
            return above[0]
        if stronger_only:
            return None
        below = [t for t in TIERS[self._floor(request) : current] if t not in tried]
        return below[-1] if below else None

    # --- budget -----------------------------------------------------------------------------

    def _reserve(self, key: GatewayKey, tier: Tier, request: ChatRequest) -> str:
        config = self.settings.tiers[tier]
        worst_case = config.cost_nanousd(
            request.max_input_tokens,
            self.upstream.output_limit(tier, request) * request.choices,
        )
        # A stream may legitimately run longer than the timeout, which then applies per read.
        lifetime = config.timeout_seconds * 10
        return self.store.reserve(key.id, worst_case, lifetime)

    def _settle(
        self,
        key: GatewayKey,
        reservation: str,
        attempt: Attempt,
        usage: dict[str, Any] | None,
        request: ChatRequest,
        output_text: str,
    ) -> None:
        if usage:
            attempt.input_tokens = int(usage.get("prompt_tokens") or 0)
            attempt.output_tokens = int(usage.get("completion_tokens") or 0)
        elif attempt.outcome in ("ok", "client_disconnected") or output_text:
            attempt.tokens_estimated = True
            attempt.input_tokens = request.shape.input_tokens
            attempt.output_tokens = -(-len(output_text) // 4)
        cost = self.settings.tiers[attempt.tier].cost_nanousd(
            attempt.input_tokens, attempt.output_tokens
        )
        attempt.cost_usd = cost / NANO
        self.store.settle(reservation, key.id, cost)

    # --- requests ---------------------------------------------------------------------------

    def _start(self, request: ChatRequest) -> Trail:
        return Trail(
            request_id=f"req_{secrets.token_hex(10)}",
            requested=request.pinned_tier or "auto",
            decision=self.decide(request),
            stream=request.stream,
            cache="miss" if self.cache.usable(request) else "off",
        )

    def _finish(self, key: GatewayKey, trail: Trail, span: trace.Span) -> None:
        self.store.log_decision(trail.request_id, key.id, trail.entry())
        span.set_attribute("gateway.request.id", trail.request_id)
        span.set_attribute("gateway.tier.routed", trail.decision.tier)
        span.set_attribute("gateway.tier.served", trail.served_tier or "none")
        span.set_attribute("gateway.route.reasons", [r.id for r in trail.decision.reasons])
        span.set_attribute("gateway.cache", trail.cache)
        span.set_attribute("gateway.cost_usd", trail.cost_usd)
        if trail.status != "ok":
            telemetry.record_error(span, trail.status)
        span.end()

    async def complete(self, key: GatewayKey, request: ChatRequest) -> tuple[dict[str, Any], Trail]:
        trail = self._start(request)
        span = telemetry.start_request_span(self._tracer)
        try:
            hit = self.cache.find(key.id, request, trail.decision.tier)
            if hit:
                trail.cache, cached = hit
                trail.served_tier = cached.tier  # type: ignore[assignment]
                return cached.body, trail
            answer = await self._complete_with_escalation(key, request, trail, span)
            if trail.validation is None and trail.served_tier:
                self.cache.save(key.id, request, trail.served_tier, answer)
            return answer, trail
        except BudgetExceededError:
            trail.status = "budget_exceeded"
            raise
        except AllTiersFailedError as error:
            trail.status = error.last.kind
            raise
        except BaseException:
            trail.status = "aborted"
            raise
        finally:
            self._finish(key, trail, span)

    async def _complete_with_escalation(
        self, key: GatewayKey, request: ChatRequest, trail: Trail, span: trace.Span
    ) -> dict[str, Any]:
        tier: Tier | None = trail.decision.tier
        unusable: dict[str, Any] | None = None
        while tier:
            try:
                answer = await self._attempt(key, tier, request, trail, span)
            except BudgetExceededError:
                if unusable is None:
                    raise
                break  # An imperfect answer that is already paid for beats an error.
            except UpstreamError as error:
                tier = None
                if error.try_another_tier:
                    tier = self._next_tier(request, trail, stronger_only=unusable is not None)
                if tier is None and unusable is None:
                    raise AllTiersFailedError(error) from error
                continue
            trail.validation = problem_with(answer, request)
            trail.served_tier = tier
            if trail.validation is None:
                return answer
            trail.attempts[-1].outcome = f"unusable: {trail.validation}"
            unusable = answer
            tier = self._next_tier(request, trail, stronger_only=True)
        if unusable is None:
            raise RuntimeError("no attempt was made")
        return unusable

    async def _attempt(
        self, key: GatewayKey, tier: Tier, request: ChatRequest, trail: Trail, parent: trace.Span
    ) -> dict[str, Any]:
        config = self.settings.tiers[tier]
        reservation = self._reserve(key, tier, request)
        attempt = Attempt(tier, config.model)
        trail.attempts.append(attempt)
        span = telemetry.start_attempt_span(
            self._tracer, parent, config, self.settings.endpoints[tier], request
        )
        started = time.monotonic()
        usage: dict[str, Any] | None = None
        text = ""
        try:
            answer = await self.upstream.complete(tier, request)
            attempt.outcome = "ok"
            usage = answer.get("usage")
            choices = answer["choices"]
            text = "".join(json.dumps(c.get("message"), ensure_ascii=False) for c in choices)
            return answer
        except UpstreamError as error:
            attempt.outcome = error.kind
            telemetry.record_error(span, error.kind)
            raise
        except BaseException:
            attempt.outcome = "client_disconnected"
            raise
        finally:
            attempt.seconds = round(time.monotonic() - started, 3)
            self._settle(key, reservation, attempt, usage, request, text)
            if attempt.outcome == "ok":
                telemetry.record_answer(
                    span,
                    answer.get("id"),
                    answer.get("model"),
                    [str(c.get("finish_reason")) for c in choices],
                    (attempt.input_tokens, attempt.output_tokens),
                )
            span.end()

    async def stream(self, key: GatewayKey, request: ChatRequest) -> StreamSession:
        """Open a stream. Another tier can only take over before the first event is delivered."""
        trail = self._start(request)
        span = telemetry.start_request_span(self._tracer)
        tier: Tier | None = trail.decision.tier
        try:
            while tier:
                config = self.settings.tiers[tier]
                reservation = self._reserve(key, tier, request)
                attempt = Attempt(tier, config.model)
                trail.attempts.append(attempt)
                attempt_span = telemetry.start_attempt_span(
                    self._tracer, span, config, self.settings.endpoints[tier], request
                )
                started = time.monotonic()
                try:
                    source = await self.upstream.stream(tier, request)
                except BaseException as error:
                    known = isinstance(error, UpstreamError)
                    attempt.outcome = error.kind if known else "client_disconnected"  # type: ignore[attr-defined]
                    attempt.seconds = round(time.monotonic() - started, 3)
                    self._settle(key, reservation, attempt, None, request, "")
                    telemetry.record_error(attempt_span, attempt.outcome)
                    attempt_span.end()
                    if not isinstance(error, UpstreamError):
                        raise
                    tier = self._next_tier(request, trail, stronger_only=False)
                    if tier is None or not error.try_another_tier:
                        raise AllTiersFailedError(error) from error
                    continue
                trail.served_tier = tier
                return StreamSession(
                    self, key, request, trail, source, reservation, (span, attempt_span), started
                )
            raise RuntimeError("no attempt was made")
        except BaseException as error:
            trail.status = "aborted"
            if isinstance(error, BudgetExceededError):
                trail.status = "budget_exceeded"
            elif isinstance(error, AllTiersFailedError):
                trail.status = error.last.kind
            self._finish(key, trail, span)
            raise


class StreamSession:
    """Passes events through, counts what was used and settles the budget exactly once."""

    def __init__(
        self,
        gateway: Gateway,
        key: GatewayKey,
        request: ChatRequest,
        trail: Trail,
        source: Stream,
        reservation: str,
        spans: tuple[trace.Span, trace.Span],
        started: float,
    ) -> None:
        self._gateway = gateway
        self._key = key
        self._request = request
        self.trail = trail
        self._source = source
        self._reservation = reservation
        self._span, self._attempt_span = spans
        self._started = started
        self._usage: dict[str, Any] | None = None
        self._text = ""
        self._answer_id: Any = None
        self._model: Any = None
        self._finish_reasons: list[str] = []
        self._outcome = "client_disconnected"
        self._closed = False

    async def lines(self) -> AsyncIterator[str]:
        try:
            async for event in self._source:
                self._observe(event)
                if event.get("usage") and not self._request.wants_usage:
                    if not event.get("choices"):
                        continue  # The caller did not ask for the extra usage event.
                    event = {k: v for k, v in event.items() if k != "usage"}
                yield f"data: {json.dumps(event, ensure_ascii=False)}\n\n"
            self._outcome = "ok"
            yield "data: [DONE]\n\n"
        except UpstreamError as error:
            self._outcome = error.kind
            body = {
                "error": {"message": error.message, "type": "upstream_error", "code": error.kind}
            }
            yield f"data: {json.dumps(body)}\n\n"

    def _observe(self, event: dict[str, Any]) -> None:
        self._answer_id = self._answer_id or event.get("id")
        self._model = self._model or event.get("model")
        self._usage = event.get("usage") or self._usage
        for choice in event.get("choices") or []:
            delta = choice.get("delta") or {}
            self._text += delta.get("content") or ""
            for call in delta.get("tool_calls") or []:
                self._text += json.dumps(call.get("function") or {}, ensure_ascii=False)
            if choice.get("finish_reason"):
                self._finish_reasons.append(str(choice["finish_reason"]))

    async def close(self) -> None:
        """Runs after the last event and also when the client disappears."""
        if self._closed:
            return
        self._closed = True
        attempt = self.trail.attempts[-1]
        attempt.outcome = self._outcome
        attempt.seconds = round(time.monotonic() - self._started, 3)
        self._gateway._settle(
            self._key, self._reservation, attempt, self._usage, self._request, self._text
        )
        telemetry.record_answer(
            self._attempt_span,
            self._answer_id,
            self._model,
            self._finish_reasons,
            (attempt.input_tokens, attempt.output_tokens),
        )
        if self._outcome != "ok":
            self.trail.status = self._outcome
            telemetry.record_error(self._attempt_span, self._outcome)
        self._attempt_span.end()
        self._gateway._finish(self._key, self.trail, self._span)
        await self._source.close()
