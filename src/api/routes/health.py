"""
Health check endpoints for monitoring and orchestration.
"""

import logging
from datetime import datetime
from typing import Dict, Any

from fastapi import APIRouter, Response
from fastapi.responses import PlainTextResponse

from ...schemas.responses import HealthResponse
from ...utils.config import get_settings
from ...utils.metrics import metrics
from ...db.session import get_db

logger = logging.getLogger(__name__)

# Lazy imports to avoid circular dependencies
def get_model_pool():
    from ..main import model_pool
    return model_pool

def get_cache():
    from ..main import cache
    return cache
router = APIRouter()


@router.get("/health", response_model=HealthResponse)
async def health_check():
    """
    Comprehensive health check for all components.

    Returns detailed status of database, cache, and model tiers.
    """
    settings = get_settings()
    components: Dict[str, Dict[str, Any]] = {}
    overall_healthy = True

    # Check database
    try:
        db = get_db()
        db_healthy = await db.health_check()
        components["database"] = {
            "status": "healthy" if db_healthy else "unhealthy",
        }
        if not db_healthy:
            overall_healthy = False
    except Exception as e:
        logger.error(f"Database health check failed: {e}")
        components["database"] = {"status": "unhealthy", "error": str(e)}
        overall_healthy = False

    # Check cache
    try:
        cache = get_cache()
        if cache:
            cache_stats = await cache.get_stats()
            components["cache"] = {
                "status": "healthy",
                "backend": cache_stats.get("backend", "unknown"),
                "entries": cache_stats.get("total_entries", 0),
            }
        else:
            components["cache"] = {"status": "not_configured"}
    except Exception as e:
        logger.error(f"Cache health check failed: {e}")
        components["cache"] = {"status": "unhealthy", "error": str(e)}

    # Check model tiers
    try:
        model_pool = get_model_pool()
        if model_pool:
            pool_status = model_pool.get_all_status()
            model_components = {}

            for tier, status in pool_status.items():
                tier_healthy = status.get("healthy_endpoints", 0) > 0
                model_components[tier] = {
                    "status": "healthy" if tier_healthy else "unhealthy",
                    "endpoints": status.get("total_endpoints", 0),
                    "healthy_endpoints": status.get("healthy_endpoints", 0),
                }
                if not tier_healthy:
                    overall_healthy = False
                metrics.set_model_health(tier, tier_healthy)

            components["models"] = model_components
        else:
            components["models"] = {"status": "not_configured"}
    except Exception as e:
        logger.error(f"Model pool health check failed: {e}")
        components["models"] = {"status": "unhealthy", "error": str(e)}
        overall_healthy = False

    # Determine overall status
    if overall_healthy:
        status = "healthy"
    elif components.get("database", {}).get("status") == "healthy":
        status = "degraded"
    else:
        status = "unhealthy"

    return HealthResponse(
        status=status,
        version=settings.app_version,
        timestamp=datetime.utcnow(),
        components=components,
    )


@router.get("/health/live")
async def liveness_probe():
    """
    Kubernetes liveness probe.

    Returns 200 if the application is running.
    """
    return {"status": "alive"}


@router.get("/health/ready")
async def readiness_probe():
    """
    Kubernetes readiness probe.

    Returns 200 if the application is ready to serve traffic.
    """
    try:
        # Check critical dependencies
        db = get_db()
        if not await db.health_check():
            return Response(status_code=503, content="Database not ready")

        model_pool = get_model_pool()
        if model_pool:
            available = model_pool.get_available_tiers()
            if not available:
                return Response(status_code=503, content="No model tiers available")

        return {"status": "ready"}

    except Exception as e:
        logger.error(f"Readiness check failed: {e}")
        return Response(status_code=503, content=str(e))


@router.get("/metrics")
async def prometheus_metrics():
    """
    Prometheus metrics endpoint.

    Returns metrics in Prometheus text format.
    """
    return PlainTextResponse(
        content=metrics.get_metrics(),
        media_type=metrics.get_content_type(),
    )


@router.get("/status")
async def detailed_status():
    """
    Detailed system status for debugging.

    Returns comprehensive information about all components.
    """
    settings = get_settings()

    status = {
        "application": {
            "name": settings.app_name,
            "version": settings.app_version,
            "environment": settings.environment,
            "timestamp": datetime.utcnow().isoformat(),
        },
        "configuration": {
            "confidence_threshold": settings.confidence_threshold,
            "cost_optimization_mode": settings.cost_optimization_mode,
            "cache_similarity_threshold": settings.cache_similarity_threshold,
            "rate_limiting_enabled": settings.rate_limit_enabled,
        },
    }

    # Model pool status
    model_pool = get_model_pool()
    if model_pool:
        status["model_pool"] = model_pool.get_all_status()

    # Cache stats
    cache = get_cache()
    if cache:
        try:
            status["cache"] = await cache.get_stats()
        except Exception as e:
            status["cache"] = {"error": str(e)}

    return status
