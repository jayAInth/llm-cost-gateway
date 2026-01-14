"""
Prometheus metrics collection for monitoring.

Provides counters, histograms, and gauges for observability.
"""

import time
import logging
from typing import Optional, Dict, Any, Callable
from functools import wraps
from contextlib import contextmanager

logger = logging.getLogger(__name__)

try:
    from prometheus_client import (
        Counter, Histogram, Gauge, Summary,
        generate_latest, CONTENT_TYPE_LATEST,
        CollectorRegistry, multiprocess, REGISTRY,
    )
    PROMETHEUS_AVAILABLE = True
except ImportError:
    PROMETHEUS_AVAILABLE = False
    logger.warning("prometheus_client not installed, metrics disabled")


class MetricsCollector:
    """
    Centralized metrics collection.

    Provides Prometheus metrics for:
    - Request counts and latencies
    - Model tier usage
    - Cache hit rates
    - Cost tracking
    - Error rates
    """

    def __init__(self, namespace: str = "router"):
        """
        Initialize metrics collector.

        Args:
            namespace: Prometheus metrics namespace
        """
        self.namespace = namespace
        self._enabled = PROMETHEUS_AVAILABLE

        if self._enabled:
            self._init_metrics()
        else:
            self._init_noop_metrics()

    def _init_metrics(self) -> None:
        """Initialize Prometheus metrics."""
        # Request metrics
        self.requests_total = Counter(
            f"{self.namespace}_requests_total",
            "Total number of requests",
            ["tier", "status", "complexity"],
        )

        self.request_latency = Histogram(
            f"{self.namespace}_request_latency_seconds",
            "Request latency in seconds",
            ["tier", "cached"],
            buckets=(0.01, 0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0),
        )

        self.classification_latency = Histogram(
            f"{self.namespace}_classification_latency_seconds",
            "Classification latency in seconds",
            ["method"],
            buckets=(0.001, 0.005, 0.01, 0.025, 0.05, 0.1),
        )

        # Tier metrics
        self.tier_requests = Counter(
            f"{self.namespace}_tier_requests_total",
            "Requests per model tier",
            ["tier"],
        )

        self.tier_active = Gauge(
            f"{self.namespace}_tier_active_requests",
            "Currently active requests per tier",
            ["tier"],
        )

        # Cache metrics
        self.cache_hits = Counter(
            f"{self.namespace}_cache_hits_total",
            "Cache hit count",
        )

        self.cache_misses = Counter(
            f"{self.namespace}_cache_misses_total",
            "Cache miss count",
        )

        self.cache_similarity = Histogram(
            f"{self.namespace}_cache_similarity",
            "Cache hit similarity scores",
            buckets=(0.9, 0.92, 0.94, 0.96, 0.98, 0.99, 1.0),
        )

        # Cost metrics
        self.cost_total = Counter(
            f"{self.namespace}_cost_eur_total",
            "Total cost in EUR",
            ["tier"],
        )

        self.savings_total = Counter(
            f"{self.namespace}_savings_eur_total",
            "Total savings vs large model in EUR",
        )

        # Token metrics
        self.tokens_total = Counter(
            f"{self.namespace}_tokens_total",
            "Total tokens processed",
            ["type"],  # prompt, completion
        )

        # Error metrics
        self.errors_total = Counter(
            f"{self.namespace}_errors_total",
            "Total errors",
            ["tier", "error_type"],
        )

        # Model health
        self.model_healthy = Gauge(
            f"{self.namespace}_model_healthy",
            "Model tier health status (1=healthy, 0=unhealthy)",
            ["tier"],
        )

        # Classification confidence
        self.classification_confidence = Histogram(
            f"{self.namespace}_classification_confidence",
            "Classification confidence scores",
            buckets=(0.5, 0.6, 0.7, 0.8, 0.85, 0.9, 0.95, 1.0),
        )

    def _init_noop_metrics(self) -> None:
        """Initialize no-op metrics when Prometheus unavailable."""
        class NoOpMetric:
            def labels(self, *args, **kwargs): return self
            def inc(self, *args, **kwargs): pass
            def dec(self, *args, **kwargs): pass
            def set(self, *args, **kwargs): pass
            def observe(self, *args, **kwargs): pass

        noop = NoOpMetric()
        self.requests_total = noop
        self.request_latency = noop
        self.classification_latency = noop
        self.tier_requests = noop
        self.tier_active = noop
        self.cache_hits = noop
        self.cache_misses = noop
        self.cache_similarity = noop
        self.cost_total = noop
        self.savings_total = noop
        self.tokens_total = noop
        self.errors_total = noop
        self.model_healthy = noop
        self.classification_confidence = noop

    def record_request(
        self,
        tier: str,
        status: str,
        complexity: str,
        latency_seconds: float,
        cached: bool = False,
    ) -> None:
        """Record a completed request."""
        self.requests_total.labels(
            tier=tier,
            status=status,
            complexity=complexity,
        ).inc()

        self.request_latency.labels(
            tier=tier,
            cached=str(cached).lower(),
        ).observe(latency_seconds)

        self.tier_requests.labels(tier=tier).inc()

    def record_classification(
        self,
        method: str,
        latency_seconds: float,
        confidence: float,
    ) -> None:
        """Record a classification event."""
        self.classification_latency.labels(method=method).observe(latency_seconds)
        self.classification_confidence.observe(confidence)

    def record_cache_hit(self, similarity: float) -> None:
        """Record a cache hit."""
        self.cache_hits.inc()
        self.cache_similarity.observe(similarity)

    def record_cache_miss(self) -> None:
        """Record a cache miss."""
        self.cache_misses.inc()

    def record_cost(self, tier: str, cost_eur: float, savings_eur: float) -> None:
        """Record cost and savings."""
        self.cost_total.labels(tier=tier).inc(cost_eur)
        self.savings_total.inc(savings_eur)

    def record_tokens(self, prompt_tokens: int, completion_tokens: int) -> None:
        """Record token usage."""
        self.tokens_total.labels(type="prompt").inc(prompt_tokens)
        self.tokens_total.labels(type="completion").inc(completion_tokens)

    def record_error(self, tier: str, error_type: str) -> None:
        """Record an error."""
        self.errors_total.labels(tier=tier, error_type=error_type).inc()

    def set_tier_active(self, tier: str, count: int) -> None:
        """Set active request count for a tier."""
        self.tier_active.labels(tier=tier).set(count)

    def set_model_health(self, tier: str, healthy: bool) -> None:
        """Set model health status."""
        self.model_healthy.labels(tier=tier).set(1 if healthy else 0)

    @contextmanager
    def track_request_time(self, tier: str, cached: bool = False):
        """Context manager to track request timing."""
        start = time.perf_counter()
        try:
            yield
        finally:
            elapsed = time.perf_counter() - start
            self.request_latency.labels(
                tier=tier,
                cached=str(cached).lower(),
            ).observe(elapsed)

    def get_metrics(self) -> bytes:
        """Get metrics in Prometheus format."""
        if self._enabled:
            return generate_latest()
        return b""

    def get_content_type(self) -> str:
        """Get Prometheus content type."""
        if self._enabled:
            return CONTENT_TYPE_LATEST
        return "text/plain"


# Global metrics instance
metrics = MetricsCollector()


def timed(metric_name: str = "operation"):
    """
    Decorator to time function execution.

    Args:
        metric_name: Name for the operation in metrics
    """
    def decorator(func: Callable):
        @wraps(func)
        async def async_wrapper(*args, **kwargs):
            start = time.perf_counter()
            try:
                return await func(*args, **kwargs)
            finally:
                elapsed = time.perf_counter() - start
                logger.debug(f"{metric_name} completed in {elapsed:.3f}s")

        @wraps(func)
        def sync_wrapper(*args, **kwargs):
            start = time.perf_counter()
            try:
                return func(*args, **kwargs)
            finally:
                elapsed = time.perf_counter() - start
                logger.debug(f"{metric_name} completed in {elapsed:.3f}s")

        import asyncio
        if asyncio.iscoroutinefunction(func):
            return async_wrapper
        return sync_wrapper

    return decorator
