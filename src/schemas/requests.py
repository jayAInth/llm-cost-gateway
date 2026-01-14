"""
Request schemas for API endpoints.

OpenAI-compatible request formats for seamless integration.
"""

from typing import Optional, List, Dict, Any, Literal
from pydantic import BaseModel, Field, field_validator


class Message(BaseModel):
    """Chat message in OpenAI format."""
    role: Literal["system", "user", "assistant"] = Field(
        ...,
        description="Role of the message author",
    )
    content: str = Field(
        ...,
        description="Content of the message",
        min_length=1,
        max_length=100000,
    )
    name: Optional[str] = Field(
        None,
        description="Optional name for the author",
    )

    class Config:
        json_schema_extra = {
            "example": {
                "role": "user",
                "content": "Hello, how are you?",
            }
        }


class ChatCompletionRequest(BaseModel):
    """
    OpenAI-compatible chat completion request.

    Extended with routing hints for the smart router.
    """
    messages: List[Message] = Field(
        ...,
        description="List of messages in the conversation",
        min_length=1,
    )
    model: Optional[str] = Field(
        None,
        description="Model hint (ignored, router decides)",
    )
    temperature: float = Field(
        0.7,
        ge=0.0,
        le=2.0,
        description="Sampling temperature",
    )
    top_p: float = Field(
        0.95,
        ge=0.0,
        le=1.0,
        description="Nucleus sampling probability",
    )
    max_tokens: Optional[int] = Field(
        None,
        ge=1,
        le=32768,
        description="Maximum tokens to generate",
    )
    stream: bool = Field(
        False,
        description="Enable streaming response",
    )
    stop: Optional[List[str]] = Field(
        None,
        description="Stop sequences",
    )
    presence_penalty: float = Field(
        0.0,
        ge=-2.0,
        le=2.0,
    )
    frequency_penalty: float = Field(
        0.0,
        ge=-2.0,
        le=2.0,
    )
    user: Optional[str] = Field(
        None,
        description="User identifier for tracking",
    )

    # Router-specific extensions
    force_tier: Optional[Literal["small", "medium", "large"]] = Field(
        None,
        description="Force routing to specific tier (bypasses classifier)",
    )
    skip_cache: bool = Field(
        False,
        description="Skip semantic cache lookup",
    )
    include_routing_info: bool = Field(
        False,
        description="Include routing decision in response metadata",
    )
    language_hint: Optional[str] = Field(
        None,
        description="Language hint for classifier (en, de)",
    )

    @field_validator("messages")
    @classmethod
    def validate_messages(cls, v: List[Message]) -> List[Message]:
        """Ensure at least one user message exists."""
        has_user = any(m.role == "user" for m in v)
        if not has_user:
            raise ValueError("At least one user message is required")
        return v

    def get_prompt_text(self) -> str:
        """Extract the primary prompt text for classification."""
        # Get the last user message
        for msg in reversed(self.messages):
            if msg.role == "user":
                return msg.content
        return self.messages[-1].content

    class Config:
        json_schema_extra = {
            "example": {
                "messages": [
                    {"role": "user", "content": "Explain quantum computing"}
                ],
                "temperature": 0.7,
                "max_tokens": 1000,
            }
        }


class ClassifyRequest(BaseModel):
    """Request to classify a prompt without generating a response."""
    prompt: str = Field(
        ...,
        description="Prompt to classify",
        min_length=1,
        max_length=50000,
    )
    include_features: bool = Field(
        True,
        description="Include extracted features in response",
    )
    include_task_type: bool = Field(
        False,
        description="Also classify task type",
    )
    language: Optional[str] = Field(
        None,
        description="Language hint (en, de)",
    )

    class Config:
        json_schema_extra = {
            "example": {
                "prompt": "Write a Python function to sort a list",
                "include_features": True,
            }
        }


class AdminOverrideRequest(BaseModel):
    """Request to set admin overrides."""
    user_id: str = Field(
        ...,
        description="User ID to apply override",
    )
    tier: Optional[Literal["small", "medium", "large"]] = Field(
        None,
        description="Force tier for this user (None to remove)",
    )
    reason: Optional[str] = Field(
        None,
        description="Reason for override",
    )


class GDPRDataRequest(BaseModel):
    """Request for GDPR data operations."""
    user_id: str = Field(
        ...,
        description="Pseudonymized user ID",
    )
    action: Literal["export", "delete"] = Field(
        ...,
        description="GDPR action to perform",
    )
    reason: Optional[str] = Field(
        None,
        description="Reason for request",
    )


class MetricsQueryRequest(BaseModel):
    """Request for metrics query."""
    start_date: Optional[str] = Field(
        None,
        description="Start date (ISO format)",
    )
    end_date: Optional[str] = Field(
        None,
        description="End date (ISO format)",
    )
    granularity: Literal["hourly", "daily", "weekly"] = Field(
        "hourly",
        description="Metrics granularity",
    )
    tier: Optional[str] = Field(
        None,
        description="Filter by model tier",
    )
