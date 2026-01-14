"""
Multi-provider LLM support.

Provides adapters for various LLM providers including OpenAI, Anthropic,
Azure OpenAI, and self-hosted vLLM endpoints.
"""

from .base import (
    BaseProvider,
    ProviderConfig,
    ProviderResponse,
    ProviderError,
    RateLimitError,
    AuthenticationError,
    QuotaExceededError,
)
from .openai import OpenAIProvider
from .anthropic import AnthropicProvider
from .azure_openai import AzureOpenAIProvider
from .key_pool import APIKeyPool, KeySelectionStrategy, PooledKey
from .usage_tracker import UsageTracker, UsageRecord

__all__ = [
    # Base
    "BaseProvider",
    "ProviderConfig",
    "ProviderResponse",
    "ProviderError",
    "RateLimitError",
    "AuthenticationError",
    "QuotaExceededError",
    # Providers
    "OpenAIProvider",
    "AnthropicProvider",
    "AzureOpenAIProvider",
    # Key management
    "APIKeyPool",
    "KeySelectionStrategy",
    "PooledKey",
    # Usage tracking
    "UsageTracker",
    "UsageRecord",
]
