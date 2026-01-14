"""
Usage Tracker for API Key Spending.

Tracks and persists usage data per API key, including costs, tokens,
and request counts. Supports both in-memory and database-backed storage.
"""

import asyncio
import logging
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List
from dataclasses import dataclass, field
from collections import defaultdict
from enum import Enum
import json

logger = logging.getLogger(__name__)


class AggregationPeriod(str, Enum):
    """Time periods for usage aggregation."""
    MINUTE = "minute"
    HOUR = "hour"
    DAY = "day"
    WEEK = "week"
    MONTH = "month"


@dataclass
class UsageRecord:
    """A single usage record."""
    key_id: str
    provider: str
    model: str
    request_id: str
    timestamp: datetime = field(default_factory=datetime.utcnow)

    # Token counts
    prompt_tokens: int = 0
    completion_tokens: int = 0
    total_tokens: int = 0

    # Cost
    cost: float = 0.0

    # Request metadata
    tier: Optional[str] = None
    latency_ms: float = 0.0
    success: bool = True
    error_type: Optional[str] = None

    # Savings vs baseline
    baseline_cost: float = 0.0
    savings: float = 0.0

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "key_id": self.key_id,
            "provider": self.provider,
            "model": self.model,
            "request_id": self.request_id,
            "timestamp": self.timestamp.isoformat(),
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "total_tokens": self.total_tokens,
            "cost": round(self.cost, 6),
            "tier": self.tier,
            "latency_ms": round(self.latency_ms, 2),
            "success": self.success,
            "error_type": self.error_type,
            "baseline_cost": round(self.baseline_cost, 6),
            "savings": round(self.savings, 6),
        }


@dataclass
class UsageAggregate:
    """Aggregated usage statistics."""
    period: AggregationPeriod
    period_start: datetime
    key_id: Optional[str] = None  # None for global aggregates
    provider: Optional[str] = None

    # Counts
    request_count: int = 0
    success_count: int = 0
    error_count: int = 0

    # Tokens
    total_prompt_tokens: int = 0
    total_completion_tokens: int = 0
    total_tokens: int = 0

    # Cost
    total_cost: float = 0.0
    total_savings: float = 0.0

    # Latency
    avg_latency_ms: float = 0.0
    min_latency_ms: float = float('inf')
    max_latency_ms: float = 0.0

    # Tier distribution
    tier_counts: Dict[str, int] = field(default_factory=dict)

    def add_record(self, record: UsageRecord) -> None:
        """Add a usage record to the aggregate."""
        self.request_count += 1

        if record.success:
            self.success_count += 1
        else:
            self.error_count += 1

        self.total_prompt_tokens += record.prompt_tokens
        self.total_completion_tokens += record.completion_tokens
        self.total_tokens += record.total_tokens
        self.total_cost += record.cost
        self.total_savings += record.savings

        # Update latency stats
        if record.latency_ms > 0:
            n = self.request_count
            self.avg_latency_ms = (
                (self.avg_latency_ms * (n - 1) + record.latency_ms) / n
            )
            self.min_latency_ms = min(self.min_latency_ms, record.latency_ms)
            self.max_latency_ms = max(self.max_latency_ms, record.latency_ms)

        # Track tier distribution
        if record.tier:
            self.tier_counts[record.tier] = self.tier_counts.get(record.tier, 0) + 1

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "period": self.period.value,
            "period_start": self.period_start.isoformat(),
            "key_id": self.key_id,
            "provider": self.provider,
            "request_count": self.request_count,
            "success_count": self.success_count,
            "error_count": self.error_count,
            "error_rate": (
                self.error_count / self.request_count
                if self.request_count > 0 else 0
            ),
            "total_prompt_tokens": self.total_prompt_tokens,
            "total_completion_tokens": self.total_completion_tokens,
            "total_tokens": self.total_tokens,
            "total_cost": round(self.total_cost, 4),
            "total_savings": round(self.total_savings, 4),
            "avg_latency_ms": round(self.avg_latency_ms, 2),
            "min_latency_ms": round(self.min_latency_ms, 2) if self.min_latency_ms != float('inf') else 0,
            "max_latency_ms": round(self.max_latency_ms, 2),
            "tier_distribution": self.tier_counts,
        }


class UsageTracker:
    """
    Tracks usage across API keys and providers.

    Features:
    - Real-time usage recording
    - Periodic aggregation
    - Budget monitoring
    - Cost analytics
    - Alert thresholds
    """

    def __init__(
        self,
        db_session_factory=None,
        retention_hours: int = 24,
        aggregation_intervals: List[AggregationPeriod] = None,
    ):
        """
        Initialize usage tracker.

        Args:
            db_session_factory: Optional async session factory for persistence
            retention_hours: Hours to retain detailed records in memory
            aggregation_intervals: Periods to aggregate (default: hour, day)
        """
        self.db_session_factory = db_session_factory
        self.retention_hours = retention_hours
        self.aggregation_intervals = aggregation_intervals or [
            AggregationPeriod.HOUR,
            AggregationPeriod.DAY,
        ]

        # In-memory storage
        self._records: List[UsageRecord] = []
        self._aggregates: Dict[str, UsageAggregate] = {}

        # Per-key tracking
        self._key_usage: Dict[str, Dict[str, float]] = defaultdict(
            lambda: {"cost": 0.0, "tokens": 0, "requests": 0}
        )

        # Budget alerts
        self._budget_alerts: Dict[str, List[Dict]] = defaultdict(list)
        self._alert_callbacks: List[callable] = []

        # Lock for thread safety
        self._lock = asyncio.Lock()

        # Background task for cleanup
        self._cleanup_task: Optional[asyncio.Task] = None

    async def start(self) -> None:
        """Start background cleanup task."""
        self._cleanup_task = asyncio.create_task(self._cleanup_loop())
        logger.info("Usage tracker started")

    async def stop(self) -> None:
        """Stop background tasks."""
        if self._cleanup_task:
            self._cleanup_task.cancel()
            try:
                await self._cleanup_task
            except asyncio.CancelledError:
                pass
        logger.info("Usage tracker stopped")

    async def _cleanup_loop(self) -> None:
        """Periodically clean up old records."""
        while True:
            try:
                await asyncio.sleep(3600)  # Every hour
                await self._cleanup_old_records()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Cleanup error: {e}")

    async def _cleanup_old_records(self) -> None:
        """Remove records older than retention period."""
        async with self._lock:
            cutoff = datetime.utcnow() - timedelta(hours=self.retention_hours)
            original_count = len(self._records)
            self._records = [r for r in self._records if r.timestamp > cutoff]
            removed = original_count - len(self._records)
            if removed > 0:
                logger.info(f"Cleaned up {removed} old usage records")

    async def record(self, record: UsageRecord) -> None:
        """
        Record a usage event.

        Args:
            record: Usage record to track
        """
        async with self._lock:
            # Store in memory
            self._records.append(record)

            # Update per-key tracking
            key_stats = self._key_usage[record.key_id]
            key_stats["cost"] += record.cost
            key_stats["tokens"] += record.total_tokens
            key_stats["requests"] += 1

            # Update aggregates
            for period in self.aggregation_intervals:
                key = self._get_aggregate_key(
                    period,
                    record.timestamp,
                    record.key_id,
                    record.provider,
                )
                if key not in self._aggregates:
                    self._aggregates[key] = UsageAggregate(
                        period=period,
                        period_start=self._get_period_start(period, record.timestamp),
                        key_id=record.key_id,
                        provider=record.provider,
                    )
                self._aggregates[key].add_record(record)

            # Check budget alerts
            await self._check_budget_alerts(record)

        # Persist to database if available
        if self.db_session_factory:
            await self._persist_record(record)

    async def _persist_record(self, record: UsageRecord) -> None:
        """Persist record to database."""
        try:
            async with self.db_session_factory() as session:
                from ..db.models import KeyUsageLog

                log_entry = KeyUsageLog(
                    key_id=record.key_id,
                    provider=record.provider,
                    model=record.model,
                    request_id=record.request_id,
                    prompt_tokens=record.prompt_tokens,
                    completion_tokens=record.completion_tokens,
                    total_tokens=record.total_tokens,
                    cost=record.cost,
                    tier=record.tier,
                    latency_ms=record.latency_ms,
                    success=record.success,
                    error_type=record.error_type,
                    savings=record.savings,
                )
                session.add(log_entry)
                await session.commit()
        except Exception as e:
            logger.warning(f"Failed to persist usage record: {e}")

    def _get_aggregate_key(
        self,
        period: AggregationPeriod,
        timestamp: datetime,
        key_id: str,
        provider: str,
    ) -> str:
        """Generate a unique key for aggregate storage."""
        period_start = self._get_period_start(period, timestamp)
        return f"{period.value}:{period_start.isoformat()}:{key_id}:{provider}"

    def _get_period_start(
        self,
        period: AggregationPeriod,
        timestamp: datetime,
    ) -> datetime:
        """Get the start of the aggregation period."""
        if period == AggregationPeriod.MINUTE:
            return timestamp.replace(second=0, microsecond=0)
        elif period == AggregationPeriod.HOUR:
            return timestamp.replace(minute=0, second=0, microsecond=0)
        elif period == AggregationPeriod.DAY:
            return timestamp.replace(hour=0, minute=0, second=0, microsecond=0)
        elif period == AggregationPeriod.WEEK:
            days_since_monday = timestamp.weekday()
            start = timestamp - timedelta(days=days_since_monday)
            return start.replace(hour=0, minute=0, second=0, microsecond=0)
        elif period == AggregationPeriod.MONTH:
            return timestamp.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
        return timestamp

    async def _check_budget_alerts(self, record: UsageRecord) -> None:
        """Check if any budget thresholds are crossed."""
        key_stats = self._key_usage[record.key_id]

        # Define alert thresholds (percentage of some assumed budget)
        # In production, this would be tied to actual budget configs
        thresholds = [0.5, 0.75, 0.9, 1.0]

        for callback in self._alert_callbacks:
            try:
                await callback(record, key_stats)
            except Exception as e:
                logger.error(f"Alert callback error: {e}")

    def add_alert_callback(self, callback: callable) -> None:
        """Add a callback for budget alerts."""
        self._alert_callbacks.append(callback)

    async def get_key_usage(
        self,
        key_id: str,
        period: AggregationPeriod = AggregationPeriod.DAY,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """
        Get usage statistics for a specific key.

        Args:
            key_id: API key ID
            period: Aggregation period
            start_time: Start of time range
            end_time: End of time range

        Returns:
            Usage statistics dictionary
        """
        async with self._lock:
            end_time = end_time or datetime.utcnow()
            start_time = start_time or (end_time - timedelta(days=1))

            # Find matching aggregates
            matching = []
            for key, aggregate in self._aggregates.items():
                if (
                    aggregate.key_id == key_id and
                    aggregate.period == period and
                    aggregate.period_start >= start_time and
                    aggregate.period_start <= end_time
                ):
                    matching.append(aggregate.to_dict())

            # Sort by time
            matching.sort(key=lambda x: x["period_start"])

            # Calculate totals
            totals = self._key_usage.get(key_id, {})

            return {
                "key_id": key_id,
                "period": period.value,
                "start_time": start_time.isoformat(),
                "end_time": end_time.isoformat(),
                "totals": {
                    "cost": round(totals.get("cost", 0), 4),
                    "tokens": totals.get("tokens", 0),
                    "requests": totals.get("requests", 0),
                },
                "aggregates": matching,
            }

    async def get_provider_usage(
        self,
        provider: str,
        period: AggregationPeriod = AggregationPeriod.DAY,
    ) -> Dict[str, Any]:
        """Get usage statistics for a provider."""
        async with self._lock:
            matching = []
            for aggregate in self._aggregates.values():
                if aggregate.provider == provider and aggregate.period == period:
                    matching.append(aggregate.to_dict())

            matching.sort(key=lambda x: x["period_start"])

            return {
                "provider": provider,
                "period": period.value,
                "aggregates": matching,
            }

    async def get_summary(
        self,
        period: AggregationPeriod = AggregationPeriod.DAY,
    ) -> Dict[str, Any]:
        """Get overall usage summary."""
        async with self._lock:
            total_cost = sum(k["cost"] for k in self._key_usage.values())
            total_tokens = sum(k["tokens"] for k in self._key_usage.values())
            total_requests = sum(k["requests"] for k in self._key_usage.values())

            # Per-provider breakdown
            provider_stats = defaultdict(
                lambda: {"cost": 0.0, "tokens": 0, "requests": 0}
            )

            for record in self._records:
                stats = provider_stats[record.provider]
                stats["cost"] += record.cost
                stats["tokens"] += record.total_tokens
                stats["requests"] += 1

            return {
                "period": period.value,
                "totals": {
                    "cost": round(total_cost, 4),
                    "tokens": total_tokens,
                    "requests": total_requests,
                    "keys_active": len(self._key_usage),
                },
                "providers": {
                    provider: {
                        "cost": round(stats["cost"], 4),
                        "tokens": stats["tokens"],
                        "requests": stats["requests"],
                    }
                    for provider, stats in provider_stats.items()
                },
                "records_in_memory": len(self._records),
                "aggregates_count": len(self._aggregates),
            }

    async def get_recent_records(
        self,
        limit: int = 100,
        key_id: Optional[str] = None,
        provider: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        """Get recent usage records."""
        async with self._lock:
            records = self._records.copy()

            if key_id:
                records = [r for r in records if r.key_id == key_id]
            if provider:
                records = [r for r in records if r.provider == provider]

            # Sort by timestamp descending
            records.sort(key=lambda r: r.timestamp, reverse=True)

            return [r.to_dict() for r in records[:limit]]

    async def export_data(
        self,
        start_time: Optional[datetime] = None,
        end_time: Optional[datetime] = None,
    ) -> Dict[str, Any]:
        """Export all usage data for a time range."""
        async with self._lock:
            end_time = end_time or datetime.utcnow()
            start_time = start_time or (end_time - timedelta(days=30))

            records = [
                r.to_dict() for r in self._records
                if start_time <= r.timestamp <= end_time
            ]

            aggregates = [
                a.to_dict() for a in self._aggregates.values()
                if start_time <= a.period_start <= end_time
            ]

            return {
                "export_time": datetime.utcnow().isoformat(),
                "start_time": start_time.isoformat(),
                "end_time": end_time.isoformat(),
                "records": records,
                "aggregates": aggregates,
                "key_totals": dict(self._key_usage),
            }
