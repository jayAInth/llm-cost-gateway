"""
Response schemas for API endpoints.

OpenAI-compatible response formats with router extensions.
"""

from typing import Optional, List, Dict, Any, Literal
from datetime import datetime
from pydantic import BaseModel, Field


class Usage(BaseModel):
    """Token usage information."""
    prompt_tokens: int = Field(..., description="Input tokens")
    completion_tokens: int = Field(..., description="Output tokens")
    total_tokens: int = Field(..., description="Total tokens")


class Choice(BaseModel):
    """Response choice in OpenAI format."""
    index: int = Field(0, description="Choice index")
    message: Dict[str, str] = Field(
        ...,
        description="Response message",
    )
    finish_reason: str = Field(
        "stop",
        description="Reason for completion",
    )


class RoutingInfo(BaseModel):
    """Routing decision information."""
    assigned_tier: str = Field(..., description="Assigned model tier")
    model_name: str = Field(..., description="Actual model used")
    complexity: str = Field(..., description="Classified complexity")
    confidence: float = Field(..., description="Classification confidence")
    classification_method: str = Field(..., description="Classification method used")
    classification_time_ms: float = Field(..., description="Classification latency")
    routing_reason: str = Field(..., description="Reason for routing decision")
    cache_hit: bool = Field(False, description="Whether response was cached")
    cache_similarity: Optional[float] = Field(None, description="Cache similarity score")
    failover_occurred: bool = Field(False, description="Whether failover was used")
    estimated_cost_eur: float = Field(..., description="Estimated cost")
    estimated_savings_eur: float = Field(..., description="Savings vs large model")


class ChatCompletionResponse(BaseModel):
    """
    OpenAI-compatible chat completion response.

    Extended with routing information for transparency.
    """
    id: str = Field(..., description="Unique response ID")
    object: Literal["chat.completion"] = "chat.completion"
    created: int = Field(..., description="Unix timestamp")
    model: str = Field(..., description="Model used")
    choices: List[Choice] = Field(..., description="Response choices")
    usage: Usage = Field(..., description="Token usage")

    # Router extensions
    routing_info: Optional[RoutingInfo] = Field(
        None,
        description="Routing decision details (if requested)",
    )

    class Config:
        json_schema_extra = {
            "example": {
                "id": "chatcmpl-abc123",
                "object": "chat.completion",
                "created": 1704067200,
                "model": "llama-4-scout-8b",
                "choices": [
                    {
                        "index": 0,
                        "message": {
                            "role": "assistant",
                            "content": "Hello! I'm doing well, thank you for asking.",
                        },
                        "finish_reason": "stop",
                    }
                ],
                "usage": {
                    "prompt_tokens": 10,
                    "completion_tokens": 15,
                    "total_tokens": 25,
                },
            }
        }


class StreamDelta(BaseModel):
    """Delta for streaming response."""
    role: Optional[str] = None
    content: Optional[str] = None


class StreamChoice(BaseModel):
    """Choice for streaming response."""
    index: int = 0
    delta: StreamDelta
    finish_reason: Optional[str] = None


class ChatCompletionChunk(BaseModel):
    """Streaming chunk response."""
    id: str
    object: Literal["chat.completion.chunk"] = "chat.completion.chunk"
    created: int
    model: str
    choices: List[StreamChoice]


class ClassificationResponse(BaseModel):
    """Response for classification endpoint."""
    complexity: str = Field(..., description="Complexity level")
    confidence: float = Field(..., description="Classification confidence")
    recommended_tier: str = Field(..., description="Recommended model tier")
    task_type: Optional[str] = Field(None, description="Detected task type")
    classification_time_ms: float = Field(..., description="Classification latency")
    method: str = Field(..., description="Classification method")
    features: Optional[Dict[str, Any]] = Field(None, description="Extracted features")

    class Config:
        json_schema_extra = {
            "example": {
                "complexity": "MODERATE",
                "confidence": 0.87,
                "recommended_tier": "medium",
                "task_type": "CODE",
                "classification_time_ms": 12.5,
                "method": "llm",
                "features": {
                    "word_count": 25,
                    "has_code_markers": True,
                },
            }
        }


class HealthResponse(BaseModel):
    """Health check response."""
    status: Literal["healthy", "degraded", "unhealthy"]
    version: str
    timestamp: datetime
    components: Dict[str, Dict[str, Any]] = Field(
        ...,
        description="Component health status",
    )

    class Config:
        json_schema_extra = {
            "example": {
                "status": "healthy",
                "version": "1.0.0",
                "timestamp": "2024-01-01T00:00:00Z",
                "components": {
                    "database": {"status": "healthy", "latency_ms": 5},
                    "cache": {"status": "healthy", "hit_rate": 0.34},
                    "models": {
                        "small": {"status": "healthy"},
                        "medium": {"status": "healthy"},
                        "large": {"status": "healthy"},
                    },
                },
            }
        }


class TierMetrics(BaseModel):
    """Metrics for a model tier."""
    tier: str
    request_count: int
    error_count: int
    avg_latency_ms: float
    p99_latency_ms: float
    is_healthy: bool
    cost_eur: float


class MetricsResponse(BaseModel):
    """Response for metrics endpoint."""
    period_start: datetime
    period_end: datetime
    granularity: str
    total_requests: int
    total_cost_eur: float
    total_savings_eur: float
    savings_percentage: float
    cache_hit_rate: float
    avg_latency_ms: float
    tier_distribution: Dict[str, float]
    tier_metrics: List[TierMetrics]
    complexity_distribution: Dict[str, int]

    class Config:
        json_schema_extra = {
            "example": {
                "period_start": "2024-01-01T00:00:00Z",
                "period_end": "2024-01-01T01:00:00Z",
                "granularity": "hourly",
                "total_requests": 4167,
                "total_cost_eur": 31.50,
                "total_savings_eur": 143.70,
                "savings_percentage": 82.0,
                "cache_hit_rate": 0.34,
                "avg_latency_ms": 245,
                "tier_distribution": {
                    "small": 0.623,
                    "medium": 0.281,
                    "large": 0.096,
                },
                "tier_metrics": [],
                "complexity_distribution": {
                    "simple": 2600,
                    "moderate": 1170,
                    "complex": 397,
                },
            }
        }


class ErrorResponse(BaseModel):
    """Error response format."""
    error: Dict[str, Any] = Field(
        ...,
        description="Error details",
    )

    class Config:
        json_schema_extra = {
            "example": {
                "error": {
                    "message": "Rate limit exceeded",
                    "type": "rate_limit_error",
                    "code": "rate_limit_exceeded",
                }
            }
        }
