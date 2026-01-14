"""
Base Provider Interface.

Defines the abstract interface that all LLM providers must implement,
along with common data structures and error types.
"""

import asyncio
import logging
from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime
from typing import Optional, Dict, Any, List, AsyncIterator
from enum import Enum

logger = logging.getLogger(__name__)


class ProviderType(str, Enum):
    """Supported provider types."""
    OPENAI = "openai"
    ANTHROPIC = "anthropic"
    AZURE_OPENAI = "azure_openai"
    VLLM = "vllm"
    CUSTOM = "custom"


@dataclass
class ProviderConfig:
    """Configuration for a provider."""
    provider_type: ProviderType
    api_key: str
    model: str
    base_url: Optional[str] = None
    timeout: float = 60.0
    max_retries: int = 3

    # Cost per 1K tokens (for tracking)
    cost_per_1k_input: float = 0.0
    cost_per_1k_output: float = 0.0

    # Rate limits (provider-level)
    rate_limit_rpm: int = 500
    rate_limit_tpm: int = 100000

    # Provider-specific settings
    extra: Dict[str, Any] = field(default_factory=dict)

    def __post_init__(self):
        # Set default costs based on provider/model if not specified
        if self.cost_per_1k_input == 0.0:
            self.cost_per_1k_input = self._default_input_cost()
        if self.cost_per_1k_output == 0.0:
            self.cost_per_1k_output = self._default_output_cost()

    def _default_input_cost(self) -> float:
        """Get default input cost based on model."""
        costs = {
            # OpenAI
            "gpt-4o": 0.0025,
            "gpt-4o-mini": 0.00015,
            "gpt-4-turbo": 0.01,
            "gpt-4": 0.03,
            "gpt-3.5-turbo": 0.0005,
            # Anthropic
            "claude-3-opus": 0.015,
            "claude-3-sonnet": 0.003,
            "claude-sonnet-4-20250514": 0.003,
            "claude-3-haiku": 0.00025,
            "claude-3-5-sonnet": 0.003,
            "claude-opus-4-20250514": 0.015,
        }
        for model_prefix, cost in costs.items():
            if model_prefix in self.model.lower():
                return cost
        return 0.01  # Default fallback

    def _default_output_cost(self) -> float:
        """Get default output cost based on model."""
        costs = {
            # OpenAI
            "gpt-4o": 0.01,
            "gpt-4o-mini": 0.0006,
            "gpt-4-turbo": 0.03,
            "gpt-4": 0.06,
            "gpt-3.5-turbo": 0.0015,
            # Anthropic
            "claude-3-opus": 0.075,
            "claude-3-sonnet": 0.015,
            "claude-sonnet-4-20250514": 0.015,
            "claude-3-haiku": 0.00125,
            "claude-3-5-sonnet": 0.015,
            "claude-opus-4-20250514": 0.075,
        }
        for model_prefix, cost in costs.items():
            if model_prefix in self.model.lower():
                return cost
        return 0.02  # Default fallback


@dataclass
class ProviderResponse:
    """Response from a provider."""
    text: str
    model: str
    provider: ProviderType
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    finish_reason: str
    latency_ms: float
    cost: float = 0.0

    # Key tracking
    api_key_id: Optional[str] = None

    # Additional metadata
    metadata: Dict[str, Any] = field(default_factory=dict)

    def calculate_cost(self, config: ProviderConfig) -> float:
        """Calculate cost based on token usage."""
        input_cost = (self.prompt_tokens / 1000) * config.cost_per_1k_input
        output_cost = (self.completion_tokens / 1000) * config.cost_per_1k_output
        self.cost = input_cost + output_cost
        return self.cost


class ProviderError(Exception):
    """Base exception for provider errors."""
    def __init__(
        self,
        message: str,
        provider: Optional[ProviderType] = None,
        status_code: Optional[int] = None,
        retryable: bool = False,
    ):
        super().__init__(message)
        self.provider = provider
        self.status_code = status_code
        self.retryable = retryable


class RateLimitError(ProviderError):
    """Raised when rate limit is exceeded."""
    def __init__(
        self,
        message: str,
        provider: Optional[ProviderType] = None,
        retry_after: Optional[float] = None,
    ):
        super().__init__(message, provider, 429, retryable=True)
        self.retry_after = retry_after


class AuthenticationError(ProviderError):
    """Raised when authentication fails."""
    def __init__(
        self,
        message: str,
        provider: Optional[ProviderType] = None,
    ):
        super().__init__(message, provider, 401, retryable=False)


class QuotaExceededError(ProviderError):
    """Raised when quota/budget is exceeded."""
    def __init__(
        self,
        message: str,
        provider: Optional[ProviderType] = None,
    ):
        super().__init__(message, provider, 402, retryable=False)


class BaseProvider(ABC):
    """
    Abstract base class for LLM providers.

    All provider implementations must inherit from this class and
    implement the required methods.
    """

    def __init__(self, config: ProviderConfig):
        """
        Initialize provider.

        Args:
            config: Provider configuration
        """
        self.config = config
        self._session = None
        self._is_healthy = True
        self._last_error: Optional[Exception] = None
        self._request_count = 0
        self._error_count = 0

    @property
    def provider_type(self) -> ProviderType:
        """Get provider type."""
        return self.config.provider_type

    @property
    def model(self) -> str:
        """Get model name."""
        return self.config.model

    @property
    def is_healthy(self) -> bool:
        """Check if provider is healthy."""
        return self._is_healthy

    @abstractmethod
    async def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 2048,
        top_p: float = 1.0,
        stop: Optional[List[str]] = None,
        **kwargs,
    ) -> ProviderResponse:
        """
        Generate chat completion.

        Args:
            messages: List of message dicts with 'role' and 'content'
            temperature: Sampling temperature
            max_tokens: Maximum tokens to generate
            top_p: Top-p sampling parameter
            stop: Stop sequences
            **kwargs: Provider-specific parameters

        Returns:
            ProviderResponse with generated text and metadata
        """
        pass

    @abstractmethod
    async def stream_chat(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 2048,
        top_p: float = 1.0,
        stop: Optional[List[str]] = None,
        **kwargs,
    ) -> AsyncIterator[str]:
        """
        Stream chat completion.

        Args:
            messages: List of message dicts
            temperature: Sampling temperature
            max_tokens: Maximum tokens to generate
            top_p: Top-p sampling parameter
            stop: Stop sequences
            **kwargs: Provider-specific parameters

        Yields:
            Generated text chunks
        """
        pass

    async def complete(
        self,
        prompt: str,
        temperature: float = 0.7,
        max_tokens: int = 2048,
        **kwargs,
    ) -> ProviderResponse:
        """
        Generate completion (non-chat).

        Default implementation converts to chat format.

        Args:
            prompt: Input prompt
            temperature: Sampling temperature
            max_tokens: Maximum tokens to generate
            **kwargs: Additional parameters

        Returns:
            ProviderResponse
        """
        messages = [{"role": "user", "content": prompt}]
        return await self.chat(messages, temperature, max_tokens, **kwargs)

    @abstractmethod
    async def health_check(self) -> bool:
        """
        Check if provider is available.

        Returns:
            True if provider is healthy
        """
        pass

    async def close(self) -> None:
        """Close provider connections."""
        if self._session and hasattr(self._session, 'close'):
            await self._session.close()
            self._session = None

    def mark_unhealthy(self, error: Optional[Exception] = None) -> None:
        """Mark provider as unhealthy."""
        self._is_healthy = False
        self._last_error = error
        self._error_count += 1
        logger.warning(
            f"Provider {self.provider_type.value} marked unhealthy: {error}"
        )

    def mark_healthy(self) -> None:
        """Mark provider as healthy."""
        self._is_healthy = True
        self._last_error = None

    def record_request(self, success: bool = True) -> None:
        """Record request for metrics."""
        self._request_count += 1
        if not success:
            self._error_count += 1

    def get_stats(self) -> Dict[str, Any]:
        """Get provider statistics."""
        return {
            "provider": self.provider_type.value,
            "model": self.model,
            "is_healthy": self._is_healthy,
            "request_count": self._request_count,
            "error_count": self._error_count,
            "error_rate": (
                self._error_count / self._request_count
                if self._request_count > 0 else 0
            ),
            "last_error": str(self._last_error) if self._last_error else None,
        }

    async def _retry_with_backoff(
        self,
        func,
        *args,
        max_retries: Optional[int] = None,
        **kwargs,
    ):
        """
        Execute function with exponential backoff retry.

        Args:
            func: Async function to execute
            *args: Function arguments
            max_retries: Override max retries
            **kwargs: Function keyword arguments

        Returns:
            Function result

        Raises:
            Last exception if all retries fail
        """
        retries = max_retries or self.config.max_retries
        last_error = None

        for attempt in range(retries):
            try:
                return await func(*args, **kwargs)
            except RateLimitError as e:
                last_error = e
                wait_time = e.retry_after or (2 ** attempt)
                logger.warning(
                    f"Rate limit hit, waiting {wait_time}s (attempt {attempt + 1})"
                )
                await asyncio.sleep(wait_time)
            except ProviderError as e:
                if not e.retryable:
                    raise
                last_error = e
                wait_time = 2 ** attempt
                logger.warning(
                    f"Retryable error, waiting {wait_time}s (attempt {attempt + 1}): {e}"
                )
                await asyncio.sleep(wait_time)
            except Exception as e:
                last_error = e
                wait_time = 2 ** attempt
                logger.warning(
                    f"Unexpected error, waiting {wait_time}s (attempt {attempt + 1}): {e}"
                )
                await asyncio.sleep(wait_time)

        self.mark_unhealthy(last_error)
        raise last_error
