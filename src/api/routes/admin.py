"""
Admin endpoints for management and analytics.

Includes API key management, provider key management, and system administration.
"""

import logging
import hashlib
import secrets
from datetime import datetime, timedelta
from typing import Optional, List
from pydantic import BaseModel, Field

from fastapi import APIRouter, HTTPException, Depends, Query, Body
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, update, delete

from ...schemas.requests import AdminOverrideRequest, GDPRDataRequest
from ...schemas.responses import MetricsResponse, TierMetrics
from ...db.session import get_session
from ...db.repositories import RequestLogRepository, MetricsRepository, GDPRAuditRepository
from ...db.models import ModelTier, APIKey, ProviderAPIKey, ProviderType as DBProviderType
from ...utils.config import get_settings
from ...utils.gdpr import GDPRHandler, anonymize_user_id
from ..middleware.auth import verify_api_key, require_admin, APIKeyData

logger = logging.getLogger(__name__)


# =============================================================================
# Request/Response Models for Key Management
# =============================================================================

class CreateAPIKeyRequest(BaseModel):
    """Request to create a new API key."""
    name: str = Field(..., min_length=1, max_length=100)
    description: Optional[str] = None
    user_id: Optional[str] = None
    is_admin: bool = False
    rate_limit_rpm: int = Field(100, ge=1, le=10000)
    rate_limit_tpm: int = Field(100000, ge=1000)
    monthly_budget: Optional[float] = Field(None, ge=0)
    daily_limit: Optional[float] = Field(None, ge=0)
    tier_override: Optional[str] = None
    expires_in_days: Optional[int] = Field(None, ge=1, le=365)


class UpdateAPIKeyRequest(BaseModel):
    """Request to update an API key."""
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    description: Optional[str] = None
    is_active: Optional[bool] = None
    rate_limit_rpm: Optional[int] = Field(None, ge=1, le=10000)
    rate_limit_tpm: Optional[int] = Field(None, ge=1000)
    monthly_budget: Optional[float] = Field(None, ge=0)
    daily_limit: Optional[float] = Field(None, ge=0)
    tier_override: Optional[str] = None


class CreateProviderKeyRequest(BaseModel):
    """Request to create a new provider API key."""
    provider: str = Field(..., description="Provider: openai, anthropic, azure_openai")
    name: str = Field(..., min_length=1, max_length=100)
    api_key: str = Field(..., min_length=10)
    assigned_tier: Optional[str] = None
    assigned_model: Optional[str] = None
    priority: int = Field(1, ge=1, le=10)
    rate_limit_rpm: int = Field(500, ge=1, le=10000)
    rate_limit_tpm: int = Field(100000, ge=1000)
    monthly_budget: Optional[float] = Field(None, ge=0)
    daily_limit: Optional[float] = Field(None, ge=0)
    cost_per_1k_input: Optional[float] = Field(None, ge=0)
    cost_per_1k_output: Optional[float] = Field(None, ge=0)
    # Azure specific
    endpoint_url: Optional[str] = None
    deployment_name: Optional[str] = None
    api_version: Optional[str] = None


class APIKeyResponse(BaseModel):
    """Response with API key details."""
    id: str
    key: Optional[str] = None  # Only returned on creation
    name: str
    is_active: bool
    is_admin: bool
    rate_limit_rpm: int
    monthly_budget: Optional[float]
    current_month_spend: float
    total_requests: int
    created_at: str


# =============================================================================
# Lazy imports to avoid circular dependencies
# =============================================================================

def get_routing_engine():
    from ..main import routing_engine
    return routing_engine

def get_model_pool():
    from ..main import model_pool
    return model_pool

def get_cache():
    from ..main import cache
    return cache

def get_provider_pool():
    from ..main import provider_pool
    return provider_pool


router = APIRouter()


@router.get("/metrics", response_model=MetricsResponse)
async def get_metrics(
    start_date: Optional[str] = Query(None, description="Start date (ISO format)"),
    end_date: Optional[str] = Query(None, description="End date (ISO format)"),
    granularity: str = Query("hourly", description="Granularity: hourly, daily"),
    session: AsyncSession = Depends(get_session),
):
    """
    Get aggregated metrics for the dashboard.
    """
    # Parse dates
    if start_date:
        start = datetime.fromisoformat(start_date.replace("Z", "+00:00"))
    else:
        start = datetime.utcnow() - timedelta(hours=24)

    if end_date:
        end = datetime.fromisoformat(end_date.replace("Z", "+00:00"))
    else:
        end = datetime.utcnow()

    log_repo = RequestLogRepository(session)
    metrics_repo = MetricsRepository(session)

    # Get cost summary
    summary = await log_repo.get_cost_summary(start, end)

    # Get tier distribution
    tier_counts = await log_repo.count_by_tier(start, end)
    total = sum(tier_counts.values()) or 1
    tier_distribution = {
        tier: count / total
        for tier, count in tier_counts.items()
    }

    # Get model metrics
    model_metrics = await metrics_repo.get_latest_model_metrics()
    tier_metrics = [
        TierMetrics(
            tier=m.model_tier.value,
            request_count=m.request_count,
            error_count=m.error_count,
            avg_latency_ms=m.avg_latency_ms or 0,
            p99_latency_ms=m.p99_latency_ms or 0,
            is_healthy=m.is_healthy,
            cost_eur=0,  # Would need to aggregate from logs
        )
        for m in model_metrics
    ]

    # Calculate savings percentage
    total_cost = summary["total_cost_eur"]
    total_savings = summary["total_savings_eur"]
    savings_pct = (total_savings / (total_cost + total_savings) * 100) if (total_cost + total_savings) > 0 else 0

    # Get complexity distribution from tier counts (approximation)
    complexity_distribution = {
        "simple": tier_counts.get("small", 0),
        "moderate": tier_counts.get("medium", 0),
        "complex": tier_counts.get("large", 0),
    }

    return MetricsResponse(
        period_start=start,
        period_end=end,
        granularity=granularity,
        total_requests=summary["total_requests"],
        total_cost_eur=total_cost,
        total_savings_eur=total_savings,
        savings_percentage=savings_pct,
        cache_hit_rate=0.34,  # Would need separate tracking
        avg_latency_ms=summary["avg_latency_ms"],
        tier_distribution=tier_distribution,
        tier_metrics=tier_metrics,
        complexity_distribution=complexity_distribution,
    )


@router.get("/requests")
async def get_recent_requests(
    limit: int = Query(100, ge=1, le=1000),
    offset: int = Query(0, ge=0),
    tier: Optional[str] = Query(None),
    status: Optional[str] = Query(None),
    session: AsyncSession = Depends(get_session),
):
    """
    Get recent request logs.
    """
    log_repo = RequestLogRepository(session)
    logs = await log_repo.get_recent(limit=limit, offset=offset, tier=tier, status=status)

    return {
        "requests": [log.to_dict() for log in logs],
        "count": len(logs),
        "offset": offset,
        "limit": limit,
    }


@router.post("/overrides")
async def set_user_override(request: AdminOverrideRequest):
    """
    Set a user-specific tier override.
    """
    routing_engine = get_routing_engine()

    if request.tier:
        try:
            from ...router.decision_engine import ModelTier as RoutingTier
            tier = RoutingTier(request.tier)
            routing_engine.set_user_override(request.user_id, tier)
            return {
                "status": "success",
                "message": f"User {request.user_id} assigned to tier {request.tier}",
            }
        except ValueError:
            raise HTTPException(status_code=400, detail=f"Invalid tier: {request.tier}")
    else:
        routing_engine.remove_user_override(request.user_id)
        return {
            "status": "success",
            "message": f"Override removed for user {request.user_id}",
        }


@router.get("/overrides")
async def get_tier_status():
    """
    Get current tier health and statistics.
    """
    routing_engine = get_routing_engine()
    model_pool = get_model_pool()

    return {
        "tier_health": routing_engine.get_tier_stats(),
        "model_pool": model_pool.get_all_status() if model_pool else {},
    }


@router.post("/cache/clear")
async def clear_cache():
    """
    Clear the semantic cache.
    """
    cache = get_cache()
    if cache:
        await cache.clear()
        return {"status": "success", "message": "Cache cleared"}
    return {"status": "error", "message": "Cache not configured"}


@router.get("/cache/stats")
async def get_cache_stats():
    """
    Get cache statistics.
    """
    cache = get_cache()
    if cache:
        stats = await cache.get_stats()
        return stats
    return {"error": "Cache not configured"}


@router.post("/gdpr/export")
async def export_user_data(
    request: GDPRDataRequest,
    session: AsyncSession = Depends(get_session),
):
    """
    Export all data for a user (GDPR data subject access request).
    """
    settings = get_settings()
    gdpr_handler = GDPRHandler(
        retention_days=settings.data_retention_days,
    )

    log_repo = RequestLogRepository(session)
    audit_repo = GDPRAuditRepository(session)

    # Get user data
    user_hash = anonymize_user_id(request.user_id)
    logs = await log_repo.get_by_user(user_hash)

    # Anonymize for export
    export_data = gdpr_handler.anonymize_for_export([log.to_dict() for log in logs])

    # Log the export
    await audit_repo.log_export(
        user_id_hash=user_hash,
        requester_ip_hash="",  # Would get from request
        affected_records=len(logs),
    )
    await session.commit()

    return {
        "user_id": request.user_id,
        "record_count": len(export_data),
        "data": export_data,
        "exported_at": datetime.utcnow().isoformat(),
    }


@router.post("/gdpr/delete")
async def delete_user_data(
    request: GDPRDataRequest,
    session: AsyncSession = Depends(get_session),
):
    """
    Delete all data for a user (GDPR right to erasure).
    """
    settings = get_settings()
    gdpr_handler = GDPRHandler(
        retention_days=settings.data_retention_days,
    )

    log_repo = RequestLogRepository(session)
    audit_repo = GDPRAuditRepository(session)

    # Delete user data
    user_hash = anonymize_user_id(request.user_id)
    deleted_count = await log_repo.delete_by_user(user_hash)

    # Log the deletion
    await audit_repo.log_deletion(
        user_id_hash=user_hash,
        requester_ip_hash="",
        affected_records=deleted_count,
        reason=request.reason,
    )
    await session.commit()

    # Generate confirmation report
    report = gdpr_handler.prepare_deletion_report(request.user_id, deleted_count)

    return report


@router.post("/maintenance/cleanup")
async def run_data_cleanup(
    session: AsyncSession = Depends(get_session),
):
    """
    Run data retention cleanup.

    Deletes data older than the retention period.
    """
    settings = get_settings()
    gdpr_handler = GDPRHandler(
        retention_days=settings.data_retention_days,
    )

    log_repo = RequestLogRepository(session)
    cutoff = gdpr_handler.get_retention_cutoff()

    deleted_count = await log_repo.delete_before_date(cutoff)
    await session.commit()

    return {
        "status": "success",
        "deleted_records": deleted_count,
        "cutoff_date": cutoff.isoformat(),
        "retention_days": settings.data_retention_days,
    }


# =============================================================================
# API Key Management Endpoints
# =============================================================================

@router.post("/keys", response_model=APIKeyResponse)
async def create_api_key(
    request: CreateAPIKeyRequest,
    session: AsyncSession = Depends(get_session),
    auth: APIKeyData = Depends(require_admin),
):
    """
    Create a new API key for authentication.

    Requires admin privileges.
    """
    # Generate a secure random API key
    raw_key = f"ccr_{secrets.token_urlsafe(32)}"
    key_hash = hashlib.sha256(raw_key.encode()).hexdigest()

    # Calculate expiration if specified
    expires_at = None
    if request.expires_in_days:
        expires_at = datetime.utcnow() + timedelta(days=request.expires_in_days)

    # Handle tier override
    tier_override = None
    if request.tier_override:
        try:
            tier_override = ModelTier(request.tier_override.lower())
        except ValueError:
            raise HTTPException(400, f"Invalid tier: {request.tier_override}")

    # Create the key
    api_key = APIKey(
        key_hash=key_hash,
        name=request.name,
        description=request.description,
        user_id=request.user_id,
        key_type="internal",
        is_admin=request.is_admin,
        rate_limit_rpm=request.rate_limit_rpm,
        rate_limit_tpm=request.rate_limit_tpm,
        monthly_budget=request.monthly_budget,
        daily_limit=request.daily_limit,
        tier_override=tier_override,
        expires_at=expires_at,
    )

    session.add(api_key)
    await session.commit()
    await session.refresh(api_key)

    logger.info(f"Created API key: {api_key.name} (admin: {auth.key_id})")

    return APIKeyResponse(
        id=str(api_key.id),
        key=raw_key,  # Only returned on creation!
        name=api_key.name,
        is_active=api_key.is_active,
        is_admin=api_key.is_admin,
        rate_limit_rpm=api_key.rate_limit_rpm,
        monthly_budget=api_key.monthly_budget,
        current_month_spend=api_key.current_month_spend or 0,
        total_requests=api_key.total_requests or 0,
        created_at=api_key.created_at.isoformat(),
    )


@router.get("/keys")
async def list_api_keys(
    include_inactive: bool = Query(False),
    session: AsyncSession = Depends(get_session),
    auth: APIKeyData = Depends(require_admin),
):
    """
    List all API keys.

    Requires admin privileges.
    """
    query = select(APIKey)
    if not include_inactive:
        query = query.where(APIKey.is_active == True)

    result = await session.execute(query.order_by(APIKey.created_at.desc()))
    keys = result.scalars().all()

    return {
        "keys": [key.to_dict() for key in keys],
        "total": len(keys),
    }


@router.get("/keys/{key_id}")
async def get_api_key(
    key_id: str,
    session: AsyncSession = Depends(get_session),
    auth: APIKeyData = Depends(require_admin),
):
    """
    Get details for a specific API key.

    Requires admin privileges.
    """
    result = await session.execute(
        select(APIKey).where(APIKey.id == key_id)
    )
    api_key = result.scalar_one_or_none()

    if not api_key:
        raise HTTPException(404, "API key not found")

    return api_key.to_dict(include_sensitive=True)


@router.patch("/keys/{key_id}")
async def update_api_key(
    key_id: str,
    request: UpdateAPIKeyRequest,
    session: AsyncSession = Depends(get_session),
    auth: APIKeyData = Depends(require_admin),
):
    """
    Update an API key.

    Requires admin privileges.
    """
    result = await session.execute(
        select(APIKey).where(APIKey.id == key_id)
    )
    api_key = result.scalar_one_or_none()

    if not api_key:
        raise HTTPException(404, "API key not found")

    # Update fields
    update_data = request.model_dump(exclude_unset=True)

    if "tier_override" in update_data and update_data["tier_override"]:
        try:
            update_data["tier_override"] = ModelTier(update_data["tier_override"].lower())
        except ValueError:
            raise HTTPException(400, f"Invalid tier: {update_data['tier_override']}")

    for field, value in update_data.items():
        setattr(api_key, field, value)

    await session.commit()
    await session.refresh(api_key)

    logger.info(f"Updated API key: {api_key.name} (admin: {auth.key_id})")

    return api_key.to_dict()


@router.delete("/keys/{key_id}")
async def delete_api_key(
    key_id: str,
    session: AsyncSession = Depends(get_session),
    auth: APIKeyData = Depends(require_admin),
):
    """
    Deactivate an API key (soft delete).

    Requires admin privileges.
    """
    result = await session.execute(
        select(APIKey).where(APIKey.id == key_id)
    )
    api_key = result.scalar_one_or_none()

    if not api_key:
        raise HTTPException(404, "API key not found")

    # Soft delete
    api_key.is_active = False
    await session.commit()

    logger.info(f"Deactivated API key: {api_key.name} (admin: {auth.key_id})")

    return {"status": "success", "message": f"API key {api_key.name} deactivated"}


@router.post("/keys/{key_id}/reset-spend")
async def reset_api_key_spend(
    key_id: str,
    reset_type: str = Query("monthly", description="Reset type: monthly, daily, all"),
    session: AsyncSession = Depends(get_session),
    auth: APIKeyData = Depends(require_admin),
):
    """
    Reset spend counters for an API key.

    Requires admin privileges.
    """
    result = await session.execute(
        select(APIKey).where(APIKey.id == key_id)
    )
    api_key = result.scalar_one_or_none()

    if not api_key:
        raise HTTPException(404, "API key not found")

    if reset_type in ["monthly", "all"]:
        api_key.current_month_spend = 0.0
    if reset_type in ["daily", "all"]:
        api_key.current_day_spend = 0.0

    await session.commit()

    logger.info(f"Reset {reset_type} spend for API key: {api_key.name} (admin: {auth.key_id})")

    return {"status": "success", "message": f"{reset_type.capitalize()} spend reset for {api_key.name}"}


# =============================================================================
# Provider Key Management Endpoints
# =============================================================================

@router.post("/provider-keys")
async def create_provider_key(
    request: CreateProviderKeyRequest,
    session: AsyncSession = Depends(get_session),
    auth: APIKeyData = Depends(require_admin),
):
    """
    Add a new provider API key (OpenAI, Anthropic, Azure).

    Requires admin privileges.
    """
    # Validate provider
    try:
        provider_type = DBProviderType(request.provider.lower())
    except ValueError:
        raise HTTPException(400, f"Invalid provider: {request.provider}")

    # Hash the API key
    key_hash = hashlib.sha256(request.api_key.encode()).hexdigest()

    # Check if key already exists
    result = await session.execute(
        select(ProviderAPIKey).where(ProviderAPIKey.key_hash == key_hash)
    )
    if result.scalar_one_or_none():
        raise HTTPException(409, "This API key already exists")

    # Handle tier assignment
    assigned_tier = None
    if request.assigned_tier:
        try:
            assigned_tier = ModelTier(request.assigned_tier.lower())
        except ValueError:
            raise HTTPException(400, f"Invalid tier: {request.assigned_tier}")

    # Create the provider key
    provider_key = ProviderAPIKey(
        provider=provider_type,
        name=request.name,
        key_hash=key_hash,
        endpoint_url=request.endpoint_url,
        deployment_name=request.deployment_name,
        api_version=request.api_version,
        assigned_tier=assigned_tier,
        assigned_model=request.assigned_model,
        priority=request.priority,
        rate_limit_rpm=request.rate_limit_rpm,
        rate_limit_tpm=request.rate_limit_tpm,
        monthly_budget=request.monthly_budget,
        daily_limit=request.daily_limit,
        cost_per_1k_input=request.cost_per_1k_input,
        cost_per_1k_output=request.cost_per_1k_output,
    )

    session.add(provider_key)
    await session.commit()
    await session.refresh(provider_key)

    logger.info(f"Created provider key: {provider_key.name} for {provider_type.value} (admin: {auth.key_id})")

    return provider_key.to_dict()


@router.get("/provider-keys")
async def list_provider_keys(
    provider: Optional[str] = Query(None),
    tier: Optional[str] = Query(None),
    include_inactive: bool = Query(False),
    session: AsyncSession = Depends(get_session),
    auth: APIKeyData = Depends(require_admin),
):
    """
    List all provider API keys.

    Requires admin privileges.
    """
    query = select(ProviderAPIKey)

    if provider:
        try:
            provider_type = DBProviderType(provider.lower())
            query = query.where(ProviderAPIKey.provider == provider_type)
        except ValueError:
            raise HTTPException(400, f"Invalid provider: {provider}")

    if tier:
        try:
            tier_enum = ModelTier(tier.lower())
            query = query.where(ProviderAPIKey.assigned_tier == tier_enum)
        except ValueError:
            raise HTTPException(400, f"Invalid tier: {tier}")

    if not include_inactive:
        query = query.where(ProviderAPIKey.is_active == True)

    result = await session.execute(query.order_by(ProviderAPIKey.priority.desc(), ProviderAPIKey.created_at.desc()))
    keys = result.scalars().all()

    return {
        "keys": [key.to_dict() for key in keys],
        "total": len(keys),
    }


@router.get("/provider-keys/{key_id}")
async def get_provider_key(
    key_id: str,
    session: AsyncSession = Depends(get_session),
    auth: APIKeyData = Depends(require_admin),
):
    """
    Get details for a specific provider key.

    Requires admin privileges.
    """
    result = await session.execute(
        select(ProviderAPIKey).where(ProviderAPIKey.id == key_id)
    )
    provider_key = result.scalar_one_or_none()

    if not provider_key:
        raise HTTPException(404, "Provider key not found")

    return provider_key.to_dict()


@router.patch("/provider-keys/{key_id}")
async def update_provider_key(
    key_id: str,
    is_active: Optional[bool] = Body(None),
    priority: Optional[int] = Body(None, ge=1, le=10),
    monthly_budget: Optional[float] = Body(None, ge=0),
    daily_limit: Optional[float] = Body(None, ge=0),
    assigned_tier: Optional[str] = Body(None),
    session: AsyncSession = Depends(get_session),
    auth: APIKeyData = Depends(require_admin),
):
    """
    Update a provider key.

    Requires admin privileges.
    """
    result = await session.execute(
        select(ProviderAPIKey).where(ProviderAPIKey.id == key_id)
    )
    provider_key = result.scalar_one_or_none()

    if not provider_key:
        raise HTTPException(404, "Provider key not found")

    # Update fields
    if is_active is not None:
        provider_key.is_active = is_active
    if priority is not None:
        provider_key.priority = priority
    if monthly_budget is not None:
        provider_key.monthly_budget = monthly_budget
    if daily_limit is not None:
        provider_key.daily_limit = daily_limit
    if assigned_tier:
        try:
            provider_key.assigned_tier = ModelTier(assigned_tier.lower())
        except ValueError:
            raise HTTPException(400, f"Invalid tier: {assigned_tier}")

    await session.commit()
    await session.refresh(provider_key)

    logger.info(f"Updated provider key: {provider_key.name} (admin: {auth.key_id})")

    return provider_key.to_dict()


@router.delete("/provider-keys/{key_id}")
async def delete_provider_key(
    key_id: str,
    session: AsyncSession = Depends(get_session),
    auth: APIKeyData = Depends(require_admin),
):
    """
    Deactivate a provider key (soft delete).

    Requires admin privileges.
    """
    result = await session.execute(
        select(ProviderAPIKey).where(ProviderAPIKey.id == key_id)
    )
    provider_key = result.scalar_one_or_none()

    if not provider_key:
        raise HTTPException(404, "Provider key not found")

    provider_key.is_active = False
    await session.commit()

    logger.info(f"Deactivated provider key: {provider_key.name} (admin: {auth.key_id})")

    return {"status": "success", "message": f"Provider key {provider_key.name} deactivated"}


@router.post("/provider-keys/{key_id}/reset-spend")
async def reset_provider_key_spend(
    key_id: str,
    reset_type: str = Query("monthly", description="Reset type: monthly, daily, all"),
    session: AsyncSession = Depends(get_session),
    auth: APIKeyData = Depends(require_admin),
):
    """
    Reset spend counters for a provider key.

    Requires admin privileges.
    """
    result = await session.execute(
        select(ProviderAPIKey).where(ProviderAPIKey.id == key_id)
    )
    provider_key = result.scalar_one_or_none()

    if not provider_key:
        raise HTTPException(404, "Provider key not found")

    if reset_type in ["monthly", "all"]:
        provider_key.current_month_spend = 0.0
        provider_key.current_month_tokens = 0
    if reset_type in ["daily", "all"]:
        provider_key.current_day_spend = 0.0

    await session.commit()

    logger.info(f"Reset {reset_type} spend for provider key: {provider_key.name} (admin: {auth.key_id})")

    return {"status": "success", "message": f"{reset_type.capitalize()} spend reset for {provider_key.name}"}


# =============================================================================
# Provider Pool Status Endpoints
# =============================================================================

@router.get("/provider-pool/status")
async def get_provider_pool_status(
    auth: APIKeyData = Depends(require_admin),
):
    """
    Get the status of the provider pool.

    Requires admin privileges.
    """
    provider_pool = get_provider_pool()

    if not provider_pool:
        return {"status": "not_configured", "message": "Provider pool not configured (vLLM mode)"}

    return provider_pool.get_pool_status()


@router.get("/provider-pool/usage")
async def get_provider_pool_usage(
    auth: APIKeyData = Depends(require_admin),
):
    """
    Get usage summary from the provider pool.

    Requires admin privileges.
    """
    provider_pool = get_provider_pool()

    if not provider_pool:
        return {"status": "not_configured", "message": "Provider pool not configured"}

    return await provider_pool.get_usage_summary()
