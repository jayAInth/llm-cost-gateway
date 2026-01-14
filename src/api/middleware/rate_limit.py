"""
Rate Limiting Middleware.

Provides configurable rate limiting with Redis backend for distributed
environments, with fallback to in-memory limiting.
"""

import asyncio
import logging
import time
from datetime import datetime, timedelta
from typing import Optional, Dict, Tuple, Callable
from dataclasses import dataclass, field
from collections import defaultdict

from fastapi import HTTPException, Request, Depends
from starlette.middleware.base import BaseHTTPMiddleware
from starlette.responses import Response

from ...utils.config import get_settings
from .auth import APIKeyData, get_current_api_key

logger = logging.getLogger(__name__)


@dataclass
class RateLimitConfig:
    """Configuration for rate limiting."""
    requests_per_window: int = 100
    window_seconds: int = 60
    tokens_per_minute: int = 100000
    burst_multiplier: float = 1.5  # Allow burst up to 1.5x normal rate
    penalty_seconds: int = 60  # Penalty time when limit exceeded


@dataclass
class RateLimitState:
    """State tracking for a single rate limit key."""
    request_count: int = 0
    token_count: int = 0
    window_start: float = field(default_factory=time.time)
    is_penalized: bool = False
    penalty_until: Optional[float] = None


class RateLimiter:
    """
    Distributed rate limiter with Redis backend.

    Features:
    - Sliding window rate limiting
    - Per-key and per-IP limits
    - Token-based limits (for LLM usage)
    - Automatic penalty for abuse
    - Redis backend for distributed systems
    - In-memory fallback
    """

    def __init__(
        self,
        redis_client=None,
        config: Optional[RateLimitConfig] = None,
    ):
        """
        Initialize rate limiter.

        Args:
            redis_client: Optional Redis client for distributed limiting
            config: Rate limit configuration
        """
        self.redis = redis_client
        self.config = config or RateLimitConfig()
        self._local_state: Dict[str, RateLimitState] = defaultdict(RateLimitState)
        self._lock = asyncio.Lock()

    async def _get_redis_state(self, key: str) -> Tuple[int, int, float]:
        """Get rate limit state from Redis."""
        if not self.redis:
            return 0, 0, time.time()

        try:
            pipe = self.redis.pipeline()
            pipe.get(f"rl:{key}:count")
            pipe.get(f"rl:{key}:tokens")
            pipe.get(f"rl:{key}:window")
            results = await pipe.execute()

            count = int(results[0] or 0)
            tokens = int(results[1] or 0)
            window = float(results[2] or time.time())

            return count, tokens, window
        except Exception as e:
            logger.warning(f"Redis rate limit read error: {e}")
            return 0, 0, time.time()

    async def _set_redis_state(
        self,
        key: str,
        count: int,
        tokens: int,
        window: float,
    ) -> None:
        """Set rate limit state in Redis."""
        if not self.redis:
            return

        try:
            pipe = self.redis.pipeline()
            ttl = self.config.window_seconds * 2  # Keep state for 2 windows

            pipe.setex(f"rl:{key}:count", ttl, count)
            pipe.setex(f"rl:{key}:tokens", ttl, tokens)
            pipe.setex(f"rl:{key}:window", ttl, window)
            await pipe.execute()
        except Exception as e:
            logger.warning(f"Redis rate limit write error: {e}")

    async def _check_penalty(self, key: str) -> Optional[float]:
        """Check if key is in penalty period."""
        if self.redis:
            try:
                penalty_until = await self.redis.get(f"rl:{key}:penalty")
                if penalty_until:
                    penalty_time = float(penalty_until)
                    if time.time() < penalty_time:
                        return penalty_time
            except Exception as e:
                logger.warning(f"Redis penalty check error: {e}")
        else:
            state = self._local_state.get(key)
            if state and state.is_penalized and state.penalty_until:
                if time.time() < state.penalty_until:
                    return state.penalty_until

        return None

    async def _set_penalty(self, key: str) -> float:
        """Set penalty for rate limit violation."""
        penalty_until = time.time() + self.config.penalty_seconds

        if self.redis:
            try:
                await self.redis.setex(
                    f"rl:{key}:penalty",
                    self.config.penalty_seconds,
                    penalty_until,
                )
            except Exception as e:
                logger.warning(f"Redis penalty set error: {e}")
        else:
            async with self._lock:
                state = self._local_state[key]
                state.is_penalized = True
                state.penalty_until = penalty_until

        return penalty_until

    async def check_rate_limit(
        self,
        key: str,
        tokens: int = 0,
        custom_rpm: Optional[int] = None,
        custom_tpm: Optional[int] = None,
    ) -> Tuple[bool, Dict]:
        """
        Check if request is within rate limits.

        Args:
            key: Rate limit key (usually API key hash or IP)
            tokens: Number of tokens for this request (estimated)
            custom_rpm: Custom requests per minute limit
            custom_tpm: Custom tokens per minute limit

        Returns:
            Tuple of (allowed: bool, info: dict with limit details)
        """
        # Check penalty first
        penalty_until = await self._check_penalty(key)
        if penalty_until:
            return False, {
                "error": "rate_limit_penalty",
                "retry_after": datetime.fromtimestamp(penalty_until).isoformat(),
                "penalty_seconds_remaining": int(penalty_until - time.time()),
            }

        rpm_limit = custom_rpm or self.config.requests_per_window
        tpm_limit = custom_tpm or self.config.tokens_per_minute
        window = self.config.window_seconds

        now = time.time()

        if self.redis:
            count, current_tokens, window_start = await self._get_redis_state(key)
        else:
            async with self._lock:
                state = self._local_state[key]
                count = state.request_count
                current_tokens = state.token_count
                window_start = state.window_start

        # Check if window has expired
        if now - window_start >= window:
            # Reset window
            count = 0
            current_tokens = 0
            window_start = now

        # Calculate remaining
        requests_remaining = max(0, rpm_limit - count)
        tokens_remaining = max(0, tpm_limit - current_tokens)

        # Check limits
        burst_rpm = int(rpm_limit * self.config.burst_multiplier)
        burst_tpm = int(tpm_limit * self.config.burst_multiplier)

        info = {
            "limit_requests": rpm_limit,
            "limit_tokens": tpm_limit,
            "remaining_requests": requests_remaining,
            "remaining_tokens": tokens_remaining,
            "reset_at": datetime.fromtimestamp(window_start + window).isoformat(),
            "reset_seconds": int(window - (now - window_start)),
        }

        # Check if over limit
        if count >= burst_rpm:
            # Set penalty for exceeding burst limit
            penalty_until = await self._set_penalty(key)
            info["penalty_until"] = datetime.fromtimestamp(penalty_until).isoformat()
            logger.warning(f"Rate limit exceeded for {key}: {count} requests")
            return False, info

        if tokens > 0 and current_tokens + tokens > burst_tpm:
            penalty_until = await self._set_penalty(key)
            info["penalty_until"] = datetime.fromtimestamp(penalty_until).isoformat()
            logger.warning(f"Token limit exceeded for {key}: {current_tokens} tokens")
            return False, info

        # Update counters
        new_count = count + 1
        new_tokens = current_tokens + tokens

        if self.redis:
            await self._set_redis_state(key, new_count, new_tokens, window_start)
        else:
            async with self._lock:
                state = self._local_state[key]
                state.request_count = new_count
                state.token_count = new_tokens
                state.window_start = window_start

        info["remaining_requests"] = max(0, rpm_limit - new_count)
        info["remaining_tokens"] = max(0, tpm_limit - new_tokens)

        return True, info

    async def record_tokens(self, key: str, tokens: int) -> None:
        """
        Record token usage after request completion.

        Use this to update actual token counts after getting response.
        """
        if self.redis:
            try:
                await self.redis.incrby(f"rl:{key}:tokens", tokens)
            except Exception as e:
                logger.warning(f"Redis token record error: {e}")
        else:
            async with self._lock:
                self._local_state[key].token_count += tokens


class RateLimitMiddleware(BaseHTTPMiddleware):
    """
    FastAPI middleware for rate limiting.

    Applies rate limits based on:
    1. API key (if authenticated)
    2. IP address (fallback)
    """

    def __init__(
        self,
        app,
        limiter: RateLimiter,
        exclude_paths: Optional[list] = None,
    ):
        super().__init__(app)
        self.limiter = limiter
        self.exclude_paths = exclude_paths or ["/health", "/ready", "/metrics"]

    def _get_client_ip(self, request: Request) -> str:
        """Get client IP, considering proxies."""
        # Check X-Forwarded-For header
        forwarded = request.headers.get("X-Forwarded-For")
        if forwarded:
            return forwarded.split(",")[0].strip()

        # Check X-Real-IP header
        real_ip = request.headers.get("X-Real-IP")
        if real_ip:
            return real_ip

        # Fall back to direct connection
        if request.client:
            return request.client.host

        return "unknown"

    async def dispatch(self, request: Request, call_next) -> Response:
        """Process request through rate limiter."""
        # Skip excluded paths
        if any(request.url.path.startswith(p) for p in self.exclude_paths):
            return await call_next(request)

        # Determine rate limit key
        api_key_data: Optional[APIKeyData] = getattr(
            request.state, "api_key_data", None
        )

        if api_key_data and api_key_data.key_id:
            key = f"key:{api_key_data.key_hash[:16]}"
            rpm = api_key_data.rate_limit_rpm
            tpm = api_key_data.rate_limit_tpm
        else:
            ip = self._get_client_ip(request)
            key = f"ip:{ip}"
            settings = get_settings()
            rpm = settings.rate_limit_requests
            tpm = 100000  # Default TPM for IP-based

        # Check rate limit
        allowed, info = await self.limiter.check_rate_limit(
            key,
            custom_rpm=rpm,
            custom_tpm=tpm,
        )

        if not allowed:
            return Response(
                content='{"error": "rate_limit_exceeded", "message": "Too many requests. Please slow down.", "details": ' + str(info).replace("'", '"') + '}',
                status_code=429,
                media_type="application/json",
                headers={
                    "X-RateLimit-Limit": str(info.get("limit_requests", 0)),
                    "X-RateLimit-Remaining": "0",
                    "X-RateLimit-Reset": info.get("reset_at", ""),
                    "Retry-After": str(info.get("reset_seconds", 60)),
                }
            )

        # Add rate limit headers to response
        response = await call_next(request)
        response.headers["X-RateLimit-Limit"] = str(info.get("limit_requests", 0))
        response.headers["X-RateLimit-Remaining"] = str(info.get("remaining_requests", 0))
        response.headers["X-RateLimit-Reset"] = info.get("reset_at", "")

        return response


# Dependency for route-level rate limiting
async def rate_limit_dependency(
    request: Request,
    api_key: Optional[APIKeyData] = Depends(get_current_api_key),
) -> Dict:
    """
    Dependency for checking rate limits in individual routes.

    Returns rate limit info that can be used in the response.
    """
    settings = get_settings()

    if not settings.rate_limit_enabled:
        return {"rate_limited": False}

    # This is a simplified check - the middleware handles the actual limiting
    # This dependency is for routes that need rate limit info
    return {
        "rate_limited": False,
        "api_key_id": api_key.key_id if api_key else None,
    }
