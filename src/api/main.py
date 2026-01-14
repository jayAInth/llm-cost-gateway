"""
FastAPI application for the Cost-Control Smart Model Router.

Production-ready async API with OpenAI-compatible endpoints,
multi-provider support, and API key management.
"""

import logging
import asyncio
from contextlib import asynccontextmanager
from typing import AsyncGenerator
from datetime import datetime
import uuid

from fastapi import FastAPI, Request, HTTPException, Depends
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
import redis.asyncio as redis

from ..utils.config import get_settings, Settings
from ..utils.metrics import metrics
from ..db.session import init_db, get_db
from ..cache.semantic_cache import SemanticCache, CacheConfig
from ..models.model_pool import ModelPool, ModelConfig
from ..models.vllm_client import VLLMClient
from ..router.classifier import PromptClassifier
from ..router.decision_engine import RoutingEngine
from ..providers.provider_pool import ProviderPool, ProviderPoolConfig
from ..providers.key_pool import KeySelectionStrategy
from .middleware.rate_limit import RateLimiter, RateLimitMiddleware

logger = logging.getLogger(__name__)

# Global instances
classifier: PromptClassifier = None
routing_engine: RoutingEngine = None
model_pool: ModelPool = None
provider_pool: ProviderPool = None
cache: SemanticCache = None
rate_limiter: RateLimiter = None
redis_client = None


@asynccontextmanager
async def lifespan(app: FastAPI) -> AsyncGenerator:
    """Application lifespan manager."""
    settings = get_settings()
    logger.info(f"Starting {settings.app_name} v{settings.app_version}")
    logger.info(f"Environment: {settings.environment}, Provider mode: {settings.provider_mode}")

    # Initialize database
    db = init_db(
        settings.database_url,
        pool_size=settings.db_pool_size,
        max_overflow=settings.db_max_overflow,
    )
    await db.connect()
    await db.create_tables()
    logger.info("Database initialized")

    # Initialize Redis client for rate limiting
    global redis_client, rate_limiter
    try:
        redis_client = redis.from_url(settings.redis_url, decode_responses=True)
        await redis_client.ping()
        rate_limiter = RateLimiter(redis_client=redis_client)
        logger.info("Redis rate limiter initialized")
    except Exception as e:
        logger.warning(f"Redis not available, using in-memory rate limiter: {e}")
        rate_limiter = RateLimiter()

    # Initialize cache
    global cache
    cache = SemanticCache(CacheConfig(
        redis_url=settings.redis_url,
        similarity_threshold=settings.cache_similarity_threshold,
        ttl_seconds=settings.cache_ttl,
    ))
    await cache.connect()
    logger.info("Cache initialized")

    # Initialize classifier model client
    classifier_client = VLLMClient(
        base_url=settings.classifier_endpoint,
        model_name=settings.classifier_model,
        timeout=settings.classifier_timeout,
    )

    global classifier
    classifier = PromptClassifier(
        model_client=classifier_client,
        default_language="de",
    )
    logger.info("Classifier initialized")

    # Initialize routing engine
    global routing_engine
    routing_engine = RoutingEngine(
        confidence_threshold=settings.confidence_threshold,
        enable_quality_guardrails=settings.enable_quality_guardrails,
        cost_optimization_mode=settings.cost_optimization_mode,
    )
    logger.info("Routing engine initialized")

    # Initialize model pool (for vLLM mode)
    global model_pool
    if settings.provider_mode in ["vllm", "hybrid"]:
        model_configs = [
            ModelConfig(
                tier="small",
                model_name=settings.small_tier_model,
                endpoints=settings.small_tier_endpoints,
                cost_per_1k_input=0.0015,
                cost_per_1k_output=0.002,
            ),
            ModelConfig(
                tier="medium",
                model_name=settings.medium_tier_model,
                endpoints=settings.medium_tier_endpoints,
                cost_per_1k_input=0.006,
                cost_per_1k_output=0.008,
            ),
            ModelConfig(
                tier="large",
                model_name=settings.large_tier_model,
                endpoints=settings.large_tier_endpoints,
                cost_per_1k_input=0.020,
                cost_per_1k_output=0.025,
            ),
        ]
        model_pool = ModelPool(model_configs)
        await model_pool.start()
        logger.info("vLLM model pool initialized")

    # Initialize provider pool (for cloud mode)
    global provider_pool
    if settings.provider_mode in ["cloud", "hybrid"]:
        strategy = KeySelectionStrategy(settings.key_selection_strategy)
        pool_config = ProviderPoolConfig(key_selection_strategy=strategy)
        provider_pool = ProviderPool(config=pool_config)
        provider_pool.configure_from_settings()
        await provider_pool.start()
        logger.info("Cloud provider pool initialized")

    yield

    # Cleanup
    logger.info("Shutting down...")

    if model_pool:
        await model_pool.stop()

    if provider_pool:
        await provider_pool.stop()

    await cache.close()

    if redis_client:
        await redis_client.close()

    await db.disconnect()
    logger.info("Shutdown complete")


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    settings = get_settings()

    # Determine if docs should be exposed
    expose_docs = settings.debug or settings.environment == "development"

    app = FastAPI(
        title=settings.app_name,
        version=settings.app_version,
        description="Intelligent LLM routing for cost optimization with multi-provider support",
        lifespan=lifespan,
        docs_url="/docs" if expose_docs else None,
        redoc_url="/redoc" if expose_docs else None,
        openapi_url="/openapi.json" if expose_docs else None,
    )

    # CORS middleware - use configured origins or restrict in production
    cors_origins = settings.cors_origins
    if not cors_origins and settings.is_production:
        cors_origins = []  # No CORS in production without explicit config
    elif not cors_origins:
        cors_origins = ["*"]  # Allow all in development

    app.add_middleware(
        CORSMiddleware,
        allow_origins=cors_origins,
        allow_credentials=True,
        allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS"],
        allow_headers=["*"],
        expose_headers=["X-Request-ID", "X-RateLimit-Limit", "X-RateLimit-Remaining", "X-RateLimit-Reset"],
    )

    # Request ID middleware
    @app.middleware("http")
    async def add_request_id(request: Request, call_next):
        request_id = request.headers.get("X-Request-ID", str(uuid.uuid4()))
        request.state.request_id = request_id

        response = await call_next(request)
        response.headers["X-Request-ID"] = request_id
        return response

    # Add rate limiting middleware if enabled
    if settings.rate_limit_enabled:
        @app.middleware("http")
        async def rate_limit_middleware(request: Request, call_next):
            # Skip rate limiting for health endpoints
            if request.url.path.startswith("/health") or request.url.path.startswith("/ready"):
                return await call_next(request)

            # Rate limiting is handled in the dependency for now
            # Full middleware integration happens after auth
            return await call_next(request)

    # Security headers middleware
    @app.middleware("http")
    async def add_security_headers(request: Request, call_next):
        response = await call_next(request)

        if settings.is_production:
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["X-XSS-Protection"] = "1; mode=block"
            response.headers["Strict-Transport-Security"] = "max-age=31536000; includeSubDomains"

        return response

    # Error handling
    @app.exception_handler(HTTPException)
    async def http_exception_handler(request: Request, exc: HTTPException):
        # Don't expose internal details in production
        detail = exc.detail
        if settings.is_production and exc.status_code >= 500:
            detail = "Internal server error"

        return JSONResponse(
            status_code=exc.status_code,
            content={
                "error": {
                    "message": detail if isinstance(detail, str) else str(detail),
                    "type": "api_error",
                    "code": exc.status_code,
                }
            },
        )

    @app.exception_handler(Exception)
    async def general_exception_handler(request: Request, exc: Exception):
        logger.exception("Unhandled exception")

        # Don't expose exception details in production
        message = "Internal server error"
        if not settings.is_production:
            message = str(exc)

        return JSONResponse(
            status_code=500,
            content={
                "error": {
                    "message": message,
                    "type": "internal_error",
                    "code": 500,
                }
            },
        )

    # Import and include routers
    from .routes import inference, health, admin
    app.include_router(inference.router, prefix="/v1", tags=["inference"])
    app.include_router(health.router, tags=["health"])
    app.include_router(admin.router, prefix="/admin", tags=["admin"])

    return app


# Create application instance
app = create_app()


def get_classifier() -> PromptClassifier:
    """Get the classifier instance."""
    return classifier


def get_routing_engine() -> RoutingEngine:
    """Get the routing engine instance."""
    return routing_engine


def get_model_pool() -> ModelPool:
    """Get the model pool instance."""
    return model_pool


def get_cache() -> SemanticCache:
    """Get the cache instance."""
    return cache


def get_provider_pool() -> ProviderPool:
    """Get the provider pool instance."""
    return provider_pool


def get_rate_limiter() -> RateLimiter:
    """Get the rate limiter instance."""
    return rate_limiter


def get_redis_client():
    """Get the Redis client instance."""
    return redis_client
