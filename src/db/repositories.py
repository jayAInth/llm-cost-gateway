"""
Data access repositories for database operations.

Provides clean abstraction over SQLAlchemy for common operations
with optimized queries for dashboard and analytics.
"""

import logging
from datetime import datetime, timedelta
from typing import Optional, List, Dict, Any
from uuid import UUID

from sqlalchemy import select, func, and_, or_, desc
from sqlalchemy.ext.asyncio import AsyncSession

from .models import (
    RequestLog, CostMetrics, ModelMetrics, GDPRAuditLog,
    ComplexityLevel, ModelTier, RequestStatus,
)

logger = logging.getLogger(__name__)


class RequestLogRepository:
    """Repository for request log operations."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create(self, log: RequestLog) -> RequestLog:
        """Create a new request log entry."""
        self.session.add(log)
        await self.session.flush()
        return log

    async def get_by_id(self, log_id: UUID) -> Optional[RequestLog]:
        """Get log by ID."""
        result = await self.session.execute(
            select(RequestLog).where(RequestLog.id == log_id)
        )
        return result.scalar_one_or_none()

    async def get_by_request_id(self, request_id: str) -> Optional[RequestLog]:
        """Get log by request ID."""
        result = await self.session.execute(
            select(RequestLog).where(RequestLog.request_id == request_id)
        )
        return result.scalar_one_or_none()

    async def update_completion(
        self,
        request_id: str,
        status: RequestStatus,
        completion_tokens: int,
        cost_eur: float,
        total_latency_ms: float,
        model_latency_ms: float,
        finish_reason: str = "stop",
        error_message: Optional[str] = None,
    ) -> Optional[RequestLog]:
        """Update log with completion data."""
        log = await self.get_by_request_id(request_id)
        if log:
            log.status = status
            log.completed_at = datetime.utcnow()
            log.completion_tokens = completion_tokens
            log.total_tokens = (log.prompt_tokens or 0) + completion_tokens
            log.cost_eur = cost_eur
            log.total_latency_ms = total_latency_ms
            log.model_latency_ms = model_latency_ms
            log.finish_reason = finish_reason
            log.error_message = error_message

            # Calculate estimated savings vs always using large
            large_cost = (log.total_tokens or 0) / 1000 * 0.025
            log.estimated_savings_eur = large_cost - cost_eur

            await self.session.flush()
        return log

    async def get_recent(
        self,
        limit: int = 100,
        offset: int = 0,
        tier: Optional[str] = None,
        status: Optional[str] = None,
    ) -> List[RequestLog]:
        """Get recent request logs with optional filtering."""
        query = select(RequestLog).order_by(desc(RequestLog.created_at))

        if tier:
            query = query.where(RequestLog.assigned_tier == ModelTier(tier))
        if status:
            query = query.where(RequestLog.status == RequestStatus(status))

        query = query.offset(offset).limit(limit)
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def get_by_user(
        self,
        user_id_hash: str,
        start_date: Optional[datetime] = None,
        end_date: Optional[datetime] = None,
    ) -> List[RequestLog]:
        """Get logs for a specific user (GDPR data subject request)."""
        query = select(RequestLog).where(
            RequestLog.user_id_hash == user_id_hash
        )

        if start_date:
            query = query.where(RequestLog.created_at >= start_date)
        if end_date:
            query = query.where(RequestLog.created_at <= end_date)

        query = query.order_by(desc(RequestLog.created_at))
        result = await self.session.execute(query)
        return list(result.scalars().all())

    async def delete_by_user(self, user_id_hash: str) -> int:
        """Delete all logs for a user (GDPR right to erasure)."""
        from sqlalchemy import delete

        result = await self.session.execute(
            delete(RequestLog).where(RequestLog.user_id_hash == user_id_hash)
        )
        return result.rowcount

    async def delete_before_date(self, before_date: datetime) -> int:
        """Delete logs older than specified date (retention policy)."""
        from sqlalchemy import delete

        result = await self.session.execute(
            delete(RequestLog).where(RequestLog.created_at < before_date)
        )
        return result.rowcount

    async def count_by_tier(
        self,
        start_date: datetime,
        end_date: datetime,
    ) -> Dict[str, int]:
        """Count requests by tier in time range."""
        result = await self.session.execute(
            select(
                RequestLog.assigned_tier,
                func.count(RequestLog.id).label("count"),
            )
            .where(and_(
                RequestLog.created_at >= start_date,
                RequestLog.created_at < end_date,
            ))
            .group_by(RequestLog.assigned_tier)
        )

        counts = {tier.value: 0 for tier in ModelTier}
        for row in result:
            if row.assigned_tier:
                counts[row.assigned_tier.value] = row.count
        return counts

    async def get_cost_summary(
        self,
        start_date: datetime,
        end_date: datetime,
    ) -> Dict[str, Any]:
        """Get cost summary for time range."""
        result = await self.session.execute(
            select(
                func.count(RequestLog.id).label("total_requests"),
                func.sum(RequestLog.cost_eur).label("total_cost"),
                func.sum(RequestLog.estimated_savings_eur).label("total_savings"),
                func.sum(RequestLog.total_tokens).label("total_tokens"),
                func.avg(RequestLog.total_latency_ms).label("avg_latency"),
            )
            .where(and_(
                RequestLog.created_at >= start_date,
                RequestLog.created_at < end_date,
                RequestLog.status == RequestStatus.COMPLETED,
            ))
        )

        row = result.first()
        return {
            "total_requests": row.total_requests or 0,
            "total_cost_eur": float(row.total_cost or 0),
            "total_savings_eur": float(row.total_savings or 0),
            "total_tokens": row.total_tokens or 0,
            "avg_latency_ms": float(row.avg_latency or 0),
        }


class MetricsRepository:
    """Repository for aggregated metrics operations."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def create_cost_metrics(self, metrics: CostMetrics) -> CostMetrics:
        """Create cost metrics entry."""
        self.session.add(metrics)
        await self.session.flush()
        return metrics

    async def get_cost_metrics(
        self,
        granularity: str,
        start_date: datetime,
        end_date: datetime,
    ) -> List[CostMetrics]:
        """Get cost metrics for time range."""
        result = await self.session.execute(
            select(CostMetrics)
            .where(and_(
                CostMetrics.granularity == granularity,
                CostMetrics.period_start >= start_date,
                CostMetrics.period_start < end_date,
            ))
            .order_by(CostMetrics.period_start)
        )
        return list(result.scalars().all())

    async def get_latest_model_metrics(
        self,
        tier: Optional[ModelTier] = None,
    ) -> List[ModelMetrics]:
        """Get latest metrics for each model tier."""
        if tier:
            # Get latest for specific tier
            result = await self.session.execute(
                select(ModelMetrics)
                .where(ModelMetrics.model_tier == tier)
                .order_by(desc(ModelMetrics.recorded_at))
                .limit(1)
            )
        else:
            # Get latest for each tier using subquery
            from sqlalchemy.orm import aliased

            subquery = (
                select(
                    ModelMetrics.model_tier,
                    func.max(ModelMetrics.recorded_at).label("max_time"),
                )
                .group_by(ModelMetrics.model_tier)
                .subquery()
            )

            result = await self.session.execute(
                select(ModelMetrics)
                .join(
                    subquery,
                    and_(
                        ModelMetrics.model_tier == subquery.c.model_tier,
                        ModelMetrics.recorded_at == subquery.c.max_time,
                    ),
                )
            )

        return list(result.scalars().all())

    async def record_model_metrics(
        self,
        tier: ModelTier,
        model_name: str,
        is_healthy: bool,
        request_count: int,
        error_count: int,
        avg_latency_ms: float,
        p99_latency_ms: float,
        queue_depth: int = 0,
        active_connections: int = 0,
    ) -> ModelMetrics:
        """Record current model metrics."""
        metrics = ModelMetrics(
            model_tier=tier,
            model_name=model_name,
            is_healthy=is_healthy,
            request_count=request_count,
            error_count=error_count,
            avg_latency_ms=avg_latency_ms,
            p99_latency_ms=p99_latency_ms,
            queue_depth=queue_depth,
            active_connections=active_connections,
        )
        self.session.add(metrics)
        await self.session.flush()
        return metrics

    async def aggregate_hourly_costs(
        self,
        hour_start: datetime,
    ) -> Optional[CostMetrics]:
        """Aggregate cost metrics for an hour from request logs."""
        hour_end = hour_start + timedelta(hours=1)

        # Aggregate from request logs
        result = await self.session.execute(
            select(
                func.count(RequestLog.id).label("total"),
                func.count(RequestLog.id).filter(
                    RequestLog.complexity == ComplexityLevel.SIMPLE
                ).label("simple"),
                func.count(RequestLog.id).filter(
                    RequestLog.complexity == ComplexityLevel.MODERATE
                ).label("moderate"),
                func.count(RequestLog.id).filter(
                    RequestLog.complexity == ComplexityLevel.COMPLEX
                ).label("complex"),
                func.count(RequestLog.id).filter(
                    RequestLog.cache_hit == True
                ).label("cached"),
                func.count(RequestLog.id).filter(
                    RequestLog.status == RequestStatus.FAILED
                ).label("failed"),
                func.sum(RequestLog.prompt_tokens).label("prompt_tokens"),
                func.sum(RequestLog.completion_tokens).label("completion_tokens"),
                func.sum(RequestLog.cost_eur).label("total_cost"),
                func.sum(RequestLog.estimated_savings_eur).label("savings"),
                func.avg(RequestLog.total_latency_ms).label("avg_latency"),
                func.percentile_cont(0.5).within_group(
                    RequestLog.total_latency_ms
                ).label("p50_latency"),
                func.percentile_cont(0.95).within_group(
                    RequestLog.total_latency_ms
                ).label("p95_latency"),
                func.percentile_cont(0.99).within_group(
                    RequestLog.total_latency_ms
                ).label("p99_latency"),
                func.avg(RequestLog.classification_confidence).label("avg_confidence"),
            )
            .where(and_(
                RequestLog.created_at >= hour_start,
                RequestLog.created_at < hour_end,
            ))
        )

        row = result.first()
        if not row or row.total == 0:
            return None

        # Calculate tier-specific costs
        tier_costs = await self.session.execute(
            select(
                RequestLog.actual_tier,
                func.sum(RequestLog.cost_eur).label("cost"),
            )
            .where(and_(
                RequestLog.created_at >= hour_start,
                RequestLog.created_at < hour_end,
            ))
            .group_by(RequestLog.actual_tier)
        )

        tier_cost_map = {r.actual_tier: float(r.cost or 0) for r in tier_costs}

        metrics = CostMetrics(
            period_start=hour_start,
            period_end=hour_end,
            granularity="hourly",
            total_requests=row.total,
            simple_requests=row.simple or 0,
            moderate_requests=row.moderate or 0,
            complex_requests=row.complex or 0,
            cached_requests=row.cached or 0,
            failed_requests=row.failed or 0,
            total_prompt_tokens=row.prompt_tokens or 0,
            total_completion_tokens=row.completion_tokens or 0,
            total_cost_eur=float(row.total_cost or 0),
            small_tier_cost=tier_cost_map.get(ModelTier.SMALL, 0),
            medium_tier_cost=tier_cost_map.get(ModelTier.MEDIUM, 0),
            large_tier_cost=tier_cost_map.get(ModelTier.LARGE, 0),
            estimated_savings_eur=float(row.savings or 0),
            avg_latency_ms=float(row.avg_latency or 0),
            p50_latency_ms=float(row.p50_latency or 0),
            p95_latency_ms=float(row.p95_latency or 0),
            p99_latency_ms=float(row.p99_latency or 0),
            avg_classification_confidence=float(row.avg_confidence or 0),
            cache_hit_rate=(row.cached or 0) / row.total if row.total > 0 else 0,
        )

        self.session.add(metrics)
        await self.session.flush()
        return metrics


class GDPRAuditRepository:
    """Repository for GDPR audit operations."""

    def __init__(self, session: AsyncSession):
        self.session = session

    async def log_access(
        self,
        user_id_hash: str,
        requester_ip_hash: str,
        affected_records: int,
        reason: Optional[str] = None,
    ) -> GDPRAuditLog:
        """Log a data access event."""
        log = GDPRAuditLog(
            action_type="access",
            user_id_hash=user_id_hash,
            requester_ip_hash=requester_ip_hash,
            affected_records=affected_records,
            request_reason=reason,
            status="completed",
            completed_at=datetime.utcnow(),
        )
        self.session.add(log)
        await self.session.flush()
        return log

    async def log_deletion(
        self,
        user_id_hash: str,
        requester_ip_hash: str,
        affected_records: int,
        reason: Optional[str] = None,
    ) -> GDPRAuditLog:
        """Log a data deletion event."""
        log = GDPRAuditLog(
            action_type="delete",
            user_id_hash=user_id_hash,
            requester_ip_hash=requester_ip_hash,
            affected_records=affected_records,
            request_reason=reason,
            status="completed",
            completed_at=datetime.utcnow(),
        )
        self.session.add(log)
        await self.session.flush()
        return log

    async def log_export(
        self,
        user_id_hash: str,
        requester_ip_hash: str,
        affected_records: int,
    ) -> GDPRAuditLog:
        """Log a data export event."""
        log = GDPRAuditLog(
            action_type="export",
            user_id_hash=user_id_hash,
            requester_ip_hash=requester_ip_hash,
            affected_records=affected_records,
            status="completed",
            completed_at=datetime.utcnow(),
        )
        self.session.add(log)
        await self.session.flush()
        return log

    async def get_audit_trail(
        self,
        user_id_hash: str,
    ) -> List[GDPRAuditLog]:
        """Get complete audit trail for a user."""
        result = await self.session.execute(
            select(GDPRAuditLog)
            .where(GDPRAuditLog.user_id_hash == user_id_hash)
            .order_by(desc(GDPRAuditLog.timestamp))
        )
        return list(result.scalars().all())
