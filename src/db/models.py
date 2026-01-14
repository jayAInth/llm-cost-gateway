"""
SQLAlchemy models for request logging and metrics.

GDPR-compliant data models with automatic PII handling,
retention policies, and audit capabilities.
"""

from datetime import datetime
from typing import Optional, Dict, Any
import uuid

from sqlalchemy import (
    Column, String, Float, Integer, DateTime, Boolean,
    Text, JSON, Index, Enum as SQLEnum, ForeignKey,
    BigInteger,
)
from sqlalchemy.dialects.postgresql import UUID, JSONB
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import relationship
import enum

Base = declarative_base()


class ComplexityLevel(str, enum.Enum):
    """Prompt complexity levels."""
    SIMPLE = "simple"
    MODERATE = "moderate"
    COMPLEX = "complex"


class ModelTier(str, enum.Enum):
    """Model tier assignments."""
    SMALL = "small"
    MEDIUM = "medium"
    LARGE = "large"


class RequestStatus(str, enum.Enum):
    """Request processing status."""
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    FAILED = "failed"
    CACHED = "cached"


class RequestLog(Base):
    """
    Log of all inference requests with routing decisions.

    GDPR Compliance:
    - prompt_hash: SHA-256 hash instead of raw prompt
    - user_id: Pseudonymized identifier
    - No PII stored directly
    - Automatic deletion after retention period
    """
    __tablename__ = "request_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    request_id = Column(String(64), unique=True, nullable=False, index=True)

    # Timing
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    completed_at = Column(DateTime)

    # Request metadata (GDPR-safe)
    prompt_hash = Column(String(64), nullable=False, index=True)
    prompt_length = Column(Integer)
    user_id_hash = Column(String(64), index=True)  # Pseudonymized
    session_id = Column(String(64))

    # Classification
    complexity = Column(SQLEnum(ComplexityLevel), nullable=False)
    classification_confidence = Column(Float)
    classification_method = Column(String(20))  # rule, llm, hybrid
    classification_time_ms = Column(Float)

    # Routing
    assigned_tier = Column(SQLEnum(ModelTier), nullable=False)
    actual_tier = Column(SQLEnum(ModelTier))  # May differ due to failover
    routing_reason = Column(String(255))
    failover_occurred = Column(Boolean, default=False)

    # Processing
    status = Column(SQLEnum(RequestStatus), default=RequestStatus.PENDING)
    model_name = Column(String(100))
    cache_hit = Column(Boolean, default=False)
    cache_similarity = Column(Float)

    # Tokens and costs
    prompt_tokens = Column(Integer)
    completion_tokens = Column(Integer)
    total_tokens = Column(Integer)
    cost_eur = Column(Float)
    estimated_savings_eur = Column(Float)  # vs using large model

    # Performance
    total_latency_ms = Column(Float)
    model_latency_ms = Column(Float)
    queue_time_ms = Column(Float)

    # Response metadata
    finish_reason = Column(String(50))
    response_length = Column(Integer)

    # Error handling
    error_message = Column(Text)
    error_type = Column(String(100))

    # Additional metadata (GDPR-filtered)
    request_metadata = Column(JSONB, default={})

    # Indexes for common queries
    __table_args__ = (
        Index("ix_request_logs_created_at", "created_at"),
        Index("ix_request_logs_tier_status", "assigned_tier", "status"),
        Index("ix_request_logs_user_date", "user_id_hash", "created_at"),
    )

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for API responses."""
        return {
            "id": str(self.id),
            "request_id": self.request_id,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "completed_at": self.completed_at.isoformat() if self.completed_at else None,
            "complexity": self.complexity.value if self.complexity else None,
            "classification_confidence": self.classification_confidence,
            "assigned_tier": self.assigned_tier.value if self.assigned_tier else None,
            "actual_tier": self.actual_tier.value if self.actual_tier else None,
            "status": self.status.value if self.status else None,
            "cache_hit": self.cache_hit,
            "prompt_tokens": self.prompt_tokens,
            "completion_tokens": self.completion_tokens,
            "cost_eur": self.cost_eur,
            "total_latency_ms": self.total_latency_ms,
            "error_message": self.error_message,
        }


class CostMetrics(Base):
    """
    Aggregated cost metrics by time period.

    Stores hourly/daily summaries for dashboard queries.
    """
    __tablename__ = "cost_metrics"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    period_start = Column(DateTime, nullable=False)
    period_end = Column(DateTime, nullable=False)
    granularity = Column(String(20), nullable=False)  # hourly, daily, weekly

    # Request counts
    total_requests = Column(Integer, default=0)
    simple_requests = Column(Integer, default=0)
    moderate_requests = Column(Integer, default=0)
    complex_requests = Column(Integer, default=0)
    cached_requests = Column(Integer, default=0)
    failed_requests = Column(Integer, default=0)

    # Token usage
    total_prompt_tokens = Column(BigInteger, default=0)
    total_completion_tokens = Column(BigInteger, default=0)

    # Costs
    total_cost_eur = Column(Float, default=0.0)
    small_tier_cost = Column(Float, default=0.0)
    medium_tier_cost = Column(Float, default=0.0)
    large_tier_cost = Column(Float, default=0.0)
    estimated_savings_eur = Column(Float, default=0.0)

    # Performance
    avg_latency_ms = Column(Float)
    p50_latency_ms = Column(Float)
    p95_latency_ms = Column(Float)
    p99_latency_ms = Column(Float)

    # Quality
    avg_classification_confidence = Column(Float)
    cache_hit_rate = Column(Float)

    created_at = Column(DateTime, default=datetime.utcnow)

    __table_args__ = (
        Index("ix_cost_metrics_period", "period_start", "granularity"),
    )


class ModelMetrics(Base):
    """
    Per-model performance metrics.

    Tracks health and performance of each model tier.
    """
    __tablename__ = "model_metrics"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    recorded_at = Column(DateTime, default=datetime.utcnow, nullable=False)
    model_tier = Column(SQLEnum(ModelTier), nullable=False)
    model_name = Column(String(100))

    # Availability
    is_healthy = Column(Boolean, default=True)
    uptime_percent = Column(Float)

    # Performance
    request_count = Column(Integer, default=0)
    error_count = Column(Integer, default=0)
    avg_latency_ms = Column(Float)
    p99_latency_ms = Column(Float)

    # Throughput
    tokens_per_second = Column(Float)
    requests_per_minute = Column(Float)

    # Queue stats
    queue_depth = Column(Integer, default=0)
    active_connections = Column(Integer, default=0)

    __table_args__ = (
        Index("ix_model_metrics_tier_time", "model_tier", "recorded_at"),
    )


class GDPRAuditLog(Base):
    """
    GDPR audit trail for data access and deletion.

    Required for compliance with data subject requests.
    """
    __tablename__ = "gdpr_audit_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    timestamp = Column(DateTime, default=datetime.utcnow, nullable=False)

    # Action details
    action_type = Column(String(50), nullable=False)  # access, export, delete
    user_id_hash = Column(String(64), nullable=False)
    affected_records = Column(Integer)

    # Request info
    requester_ip_hash = Column(String(64))
    request_reason = Column(String(255))

    # Result
    status = Column(String(20))  # pending, completed, failed
    completed_at = Column(DateTime)
    notes = Column(Text)

    __table_args__ = (
        Index("ix_gdpr_audit_user", "user_id_hash", "timestamp"),
    )


class RetentionPolicy(Base):
    """
    Data retention policy configuration.

    Defines how long different data types are kept.
    """
    __tablename__ = "retention_policies"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)
    table_name = Column(String(100), unique=True, nullable=False)
    retention_days = Column(Integer, nullable=False)
    deletion_strategy = Column(String(50), default="hard_delete")
    is_active = Column(Boolean, default=True)
    last_cleanup = Column(DateTime)
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)


# =============================================================================
# API Key Management Models (Multi-Provider Support)
# =============================================================================

class ProviderType(str, enum.Enum):
    """Supported LLM provider types."""
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    AZURE_OPENAI = "azure_openai"
    VLLM = "vllm"
    CUSTOM = "custom"


class APIKey(Base):
    """
    API key configuration for router authentication.

    Supports both internal authentication (users calling the router)
    and external provider keys (router calling LLM providers).
    """
    __tablename__ = "api_keys"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Key identification
    key_hash = Column(String(64), unique=True, nullable=False, index=True)
    name = Column(String(100), nullable=False)
    description = Column(Text)

    # Owner/organization
    user_id = Column(String(64), index=True)  # Optional user association
    organization_id = Column(String(64), index=True)

    # Key type
    key_type = Column(String(20), default="internal")  # internal (auth) or provider (LLM)
    provider = Column(SQLEnum(ProviderType))  # For provider keys only

    # Status
    is_active = Column(Boolean, default=True)
    is_admin = Column(Boolean, default=False)

    # Rate limiting
    rate_limit_rpm = Column(Integer, default=100)  # Requests per minute
    rate_limit_tpm = Column(Integer, default=100000)  # Tokens per minute
    is_rate_limited = Column(Boolean, default=False)
    rate_limited_until = Column(DateTime)

    # Budget management
    monthly_budget = Column(Float)  # NULL = unlimited
    daily_limit = Column(Float)  # NULL = unlimited
    current_month_spend = Column(Float, default=0.0)
    current_day_spend = Column(Float, default=0.0)

    # Tier override (force requests to specific tier)
    tier_override = Column(SQLEnum(ModelTier))

    # Usage tracking
    total_requests = Column(BigInteger, default=0)
    total_tokens = Column(BigInteger, default=0)
    total_cost = Column(Float, default=0.0)
    last_used_at = Column(DateTime)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    expires_at = Column(DateTime)  # Optional expiration

    # Extra data
    key_metadata = Column(JSONB, default={})

    # Relationships
    usage_logs = relationship("KeyUsageLog", back_populates="api_key", cascade="all, delete-orphan")

    __table_args__ = (
        Index("ix_api_keys_user", "user_id", "is_active"),
        Index("ix_api_keys_provider", "provider", "is_active"),
        Index("ix_api_keys_type", "key_type", "is_active"),
    )

    def to_dict(self, include_sensitive: bool = False) -> Dict[str, Any]:
        """Convert to dictionary for API responses."""
        data = {
            "id": str(self.id),
            "name": self.name,
            "description": self.description,
            "key_type": self.key_type,
            "provider": self.provider.value if self.provider else None,
            "is_active": self.is_active,
            "is_admin": self.is_admin,
            "rate_limit_rpm": self.rate_limit_rpm,
            "rate_limit_tpm": self.rate_limit_tpm,
            "is_rate_limited": self.is_rate_limited,
            "monthly_budget": self.monthly_budget,
            "daily_limit": self.daily_limit,
            "current_month_spend": round(self.current_month_spend, 4) if self.current_month_spend else 0,
            "current_day_spend": round(self.current_day_spend, 4) if self.current_day_spend else 0,
            "budget_remaining": (
                round(self.monthly_budget - self.current_month_spend, 4)
                if self.monthly_budget else None
            ),
            "tier_override": self.tier_override.value if self.tier_override else None,
            "total_requests": self.total_requests,
            "total_tokens": self.total_tokens,
            "total_cost": round(self.total_cost, 4) if self.total_cost else 0,
            "last_used_at": self.last_used_at.isoformat() if self.last_used_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
            "expires_at": self.expires_at.isoformat() if self.expires_at else None,
        }

        if include_sensitive:
            data["key_hash"] = self.key_hash[:16] + "..."  # Partial hash only
            data["user_id"] = self.user_id
            data["organization_id"] = self.organization_id

        return data


class ProviderAPIKey(Base):
    """
    API keys for external LLM providers (OpenAI, Anthropic, etc.).

    Separate table for provider keys to support key pooling and rotation.
    """
    __tablename__ = "provider_api_keys"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Provider info
    provider = Column(SQLEnum(ProviderType), nullable=False)
    name = Column(String(100), nullable=False)
    key_hash = Column(String(64), unique=True, nullable=False, index=True)

    # For Azure, we need additional config
    endpoint_url = Column(String(500))  # Azure endpoint
    deployment_name = Column(String(100))  # Azure deployment
    api_version = Column(String(50))

    # Model assignment (which tier this key is used for)
    assigned_tier = Column(SQLEnum(ModelTier))
    assigned_model = Column(String(100))

    # Status
    is_active = Column(Boolean, default=True)
    is_healthy = Column(Boolean, default=True)
    priority = Column(Integer, default=1)  # Higher = preferred

    # Rate limits (provider-enforced)
    rate_limit_rpm = Column(Integer, default=500)
    rate_limit_tpm = Column(Integer, default=100000)
    is_rate_limited = Column(Boolean, default=False)
    rate_limited_until = Column(DateTime)

    # Budget
    monthly_budget = Column(Float)
    daily_limit = Column(Float)
    current_month_spend = Column(Float, default=0.0)
    current_day_spend = Column(Float, default=0.0)
    current_month_tokens = Column(BigInteger, default=0)

    # Usage stats
    total_requests = Column(BigInteger, default=0)
    total_tokens = Column(BigInteger, default=0)
    total_cost = Column(Float, default=0.0)
    success_count = Column(BigInteger, default=0)
    error_count = Column(BigInteger, default=0)
    last_used_at = Column(DateTime)
    last_error_at = Column(DateTime)
    last_error_message = Column(Text)

    # Cost tracking (per 1K tokens)
    cost_per_1k_input = Column(Float)
    cost_per_1k_output = Column(Float)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow)
    updated_at = Column(DateTime, default=datetime.utcnow, onupdate=datetime.utcnow)
    month_reset_at = Column(DateTime, default=datetime.utcnow)
    day_reset_at = Column(DateTime, default=datetime.utcnow)

    # Extra data
    key_metadata = Column(JSONB, default={})

    __table_args__ = (
        Index("ix_provider_keys_provider_tier", "provider", "assigned_tier", "is_active"),
        Index("ix_provider_keys_health", "is_active", "is_healthy", "is_rate_limited"),
    )

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary."""
        return {
            "id": str(self.id),
            "provider": self.provider.value if self.provider else None,
            "name": self.name,
            "key_hash": self.key_hash[:16] + "...",
            "assigned_tier": self.assigned_tier.value if self.assigned_tier else None,
            "assigned_model": self.assigned_model,
            "is_active": self.is_active,
            "is_healthy": self.is_healthy,
            "is_rate_limited": self.is_rate_limited,
            "priority": self.priority,
            "monthly_budget": self.monthly_budget,
            "current_month_spend": round(self.current_month_spend, 4) if self.current_month_spend else 0,
            "budget_remaining": (
                round(self.monthly_budget - self.current_month_spend, 4)
                if self.monthly_budget else None
            ),
            "total_requests": self.total_requests,
            "total_tokens": self.total_tokens,
            "success_rate": (
                round(self.success_count / (self.success_count + self.error_count), 4)
                if (self.success_count + self.error_count) > 0 else 1.0
            ),
            "last_used_at": self.last_used_at.isoformat() if self.last_used_at else None,
            "created_at": self.created_at.isoformat() if self.created_at else None,
        }


class KeyUsageLog(Base):
    """
    Detailed usage log per API key request.

    Tracks every request for billing, analytics, and debugging.
    """
    __tablename__ = "key_usage_logs"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Key reference
    key_id = Column(String(64), index=True)  # Can be internal or provider key
    api_key_id = Column(UUID(as_uuid=True), ForeignKey("api_keys.id"), nullable=True)
    provider_key_id = Column(UUID(as_uuid=True), ForeignKey("provider_api_keys.id"), nullable=True)

    # Request reference
    request_id = Column(String(64), index=True)

    # Provider/model info
    provider = Column(String(50))
    model = Column(String(100))
    tier = Column(String(20))

    # Tokens
    prompt_tokens = Column(Integer, default=0)
    completion_tokens = Column(Integer, default=0)
    total_tokens = Column(Integer, default=0)

    # Cost
    cost = Column(Float, default=0.0)
    baseline_cost = Column(Float, default=0.0)  # What it would cost with large model
    savings = Column(Float, default=0.0)

    # Performance
    latency_ms = Column(Float)
    queue_time_ms = Column(Float)

    # Status
    success = Column(Boolean, default=True)
    error_type = Column(String(100))
    error_message = Column(Text)

    # Timestamps
    created_at = Column(DateTime, default=datetime.utcnow, nullable=False)

    # Relationships
    api_key = relationship("APIKey", back_populates="usage_logs")

    __table_args__ = (
        Index("ix_key_usage_key_time", "key_id", "created_at"),
        Index("ix_key_usage_provider_time", "provider", "created_at"),
        Index("ix_key_usage_request", "request_id"),
    )


class BudgetAlert(Base):
    """
    Budget alert configuration and history.

    Tracks when budget thresholds are crossed.
    """
    __tablename__ = "budget_alerts"

    id = Column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)

    # Alert configuration
    key_id = Column(UUID(as_uuid=True), index=True)  # Can be API key or provider key
    key_type = Column(String(20))  # "internal" or "provider"
    threshold_percent = Column(Float, nullable=False)  # 0.5, 0.75, 0.9, 1.0

    # Alert status
    triggered_at = Column(DateTime, default=datetime.utcnow)
    acknowledged_at = Column(DateTime)
    acknowledged_by = Column(String(64))

    # Budget info at time of alert
    budget_amount = Column(Float)
    spent_amount = Column(Float)

    # Notification
    notification_sent = Column(Boolean, default=False)
    notification_channel = Column(String(50))  # email, slack, webhook

    __table_args__ = (
        Index("ix_budget_alerts_key", "key_id", "triggered_at"),
    )
