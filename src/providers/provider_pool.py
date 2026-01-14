"""
Provider Pool for Multi-Provider LLM Support.

Integrates the provider adapters with the API key pool manager to provide
a unified interface for routing requests to different LLM providers.
"""

import asyncio
import logging
from typing import Optional, Dict, Any, List
from dataclasses import dataclass

from .base import (
    BaseProvider,
    ProviderConfig,
    ProviderResponse,
    ProviderType,
    ProviderError,
    RateLimitError,
)
from .openai import OpenAIProvider
from .anthropic import AnthropicProvider
from .azure_openai import AzureOpenAIProvider
from .key_pool import APIKeyPool, PooledKey, KeySelectionStrategy
from .usage_tracker import UsageTracker, UsageRecord

from ..utils.config import get_settings

logger = logging.getLogger(__name__)


@dataclass
class ProviderPoolConfig:
    """Configuration for the provider pool."""
    key_selection_strategy: KeySelectionStrategy = KeySelectionStrategy.BUDGET_AWARE
    enable_usage_tracking: bool = True
    enable_failover: bool = True
    max_retries: int = 3


class ProviderPool:
    """
    Manages a pool of LLM providers with intelligent key selection.

    Features:
    - Multi-provider support (OpenAI, Anthropic, Azure, vLLM)
    - API key pooling and rotation
    - Budget-aware key selection
    - Rate limit handling
    - Usage tracking
    - Automatic failover
    """

    def __init__(
        self,
        config: Optional[ProviderPoolConfig] = None,
        key_pool: Optional[APIKeyPool] = None,
        usage_tracker: Optional[UsageTracker] = None,
    ):
        """
        Initialize provider pool.

        Args:
            config: Pool configuration
            key_pool: API key pool (created if not provided)
            usage_tracker: Usage tracker (created if not provided)
        """
        self.config = config or ProviderPoolConfig()
        self.key_pool = key_pool or APIKeyPool(strategy=self.config.key_selection_strategy)
        self.usage_tracker = usage_tracker or UsageTracker()

        # Provider instances cache (keyed by provider type)
        self._providers: Dict[str, Dict[str, BaseProvider]] = {}

        # Tier to provider mapping
        self._tier_mapping: Dict[str, Dict[str, str]] = {}

    async def start(self) -> None:
        """Start the provider pool."""
        await self.usage_tracker.start()
        logger.info("Provider pool started")

    async def stop(self) -> None:
        """Stop the provider pool and close all connections."""
        await self.usage_tracker.stop()

        for provider_dict in self._providers.values():
            for provider in provider_dict.values():
                await provider.close()

        logger.info("Provider pool stopped")

    def configure_from_settings(self) -> None:
        """
        Configure providers from application settings.

        Reads API keys from environment and sets up providers accordingly.
        """
        settings = get_settings()

        # Configure OpenAI keys
        openai_configs = settings.get_provider_key_configs("openai")
        for i, config in enumerate(openai_configs):
            key = PooledKey(
                key_id=f"openai-{i+1}",
                api_key=config.key,
                provider="openai",
                name=config.name or f"OpenAI Key {i+1}",
                monthly_budget=config.monthly_budget,
                daily_limit=config.daily_limit,
                rate_limit_rpm=config.rate_limit_rpm,
                rate_limit_tpm=config.rate_limit_tpm,
            )
            self.key_pool.add_key(key)

        # Configure Anthropic keys
        anthropic_configs = settings.get_provider_key_configs("anthropic")
        for i, config in enumerate(anthropic_configs):
            key = PooledKey(
                key_id=f"anthropic-{i+1}",
                api_key=config.key,
                provider="anthropic",
                name=config.name or f"Anthropic Key {i+1}",
                monthly_budget=config.monthly_budget,
                daily_limit=config.daily_limit,
                rate_limit_rpm=config.rate_limit_rpm,
                rate_limit_tpm=config.rate_limit_tpm,
            )
            self.key_pool.add_key(key)

        # Configure Azure keys
        azure_keys = settings.azure_openai_api_keys
        azure_endpoints = settings.azure_openai_endpoints
        azure_deployments = settings.azure_openai_deployments

        for i, (key, endpoint, deployment) in enumerate(
            zip(azure_keys, azure_endpoints, azure_deployments)
        ):
            pooled_key = PooledKey(
                key_id=f"azure-{i+1}",
                api_key=key,
                provider="azure_openai",
                name=f"Azure Key {i+1}",
            )
            self.key_pool.add_key(pooled_key)

        # Configure tier mapping
        self._tier_mapping = {
            "small": settings.get_tier_provider_config("small"),
            "medium": settings.get_tier_provider_config("medium"),
            "large": settings.get_tier_provider_config("large"),
        }

        logger.info(
            f"Configured provider pool with {len(self.key_pool.get_all_keys())} keys"
        )

    def add_provider_key(
        self,
        provider: str,
        api_key: str,
        name: str = "",
        monthly_budget: Optional[float] = None,
        **kwargs,
    ) -> str:
        """
        Add a provider API key to the pool.

        Args:
            provider: Provider name (openai, anthropic, azure_openai)
            api_key: The API key
            name: Friendly name for the key
            monthly_budget: Optional monthly budget
            **kwargs: Additional key configuration

        Returns:
            Key ID
        """
        key_id = f"{provider}-{len(self.key_pool.get_provider_keys(provider)) + 1}"

        key = PooledKey(
            key_id=key_id,
            api_key=api_key,
            provider=provider,
            name=name or key_id,
            monthly_budget=monthly_budget,
            **kwargs,
        )

        self.key_pool.add_key(key)
        return key_id

    def _get_provider_type(self, provider_name: str) -> ProviderType:
        """Convert provider name to ProviderType."""
        mapping = {
            "openai": ProviderType.OPENAI,
            "anthropic": ProviderType.ANTHROPIC,
            "azure_openai": ProviderType.AZURE_OPENAI,
            "vllm": ProviderType.VLLM,
        }
        return mapping.get(provider_name, ProviderType.CUSTOM)

    def _create_provider(
        self,
        provider_type: str,
        api_key: str,
        model: str,
        **kwargs,
    ) -> BaseProvider:
        """Create a provider instance."""
        settings = get_settings()

        if provider_type == "openai":
            config = ProviderConfig(
                provider_type=ProviderType.OPENAI,
                api_key=api_key,
                model=model,
                base_url=settings.openai_base_url,
            )
            return OpenAIProvider(config)

        elif provider_type == "anthropic":
            config = ProviderConfig(
                provider_type=ProviderType.ANTHROPIC,
                api_key=api_key,
                model=model,
            )
            return AnthropicProvider(config)

        elif provider_type == "azure_openai":
            config = ProviderConfig(
                provider_type=ProviderType.AZURE_OPENAI,
                api_key=api_key,
                model=kwargs.get("deployment", model),
                base_url=kwargs.get("endpoint"),
                extra={
                    "api_version": kwargs.get("api_version", settings.azure_openai_api_version),
                },
            )
            return AzureOpenAIProvider(config)

        else:
            raise ValueError(f"Unsupported provider type: {provider_type}")

    async def get_provider_for_tier(
        self,
        tier: str,
        estimated_tokens: int = 0,
        estimated_cost: float = 0.0,
    ) -> tuple[BaseProvider, PooledKey]:
        """
        Get a provider instance for a tier.

        Args:
            tier: Model tier (small, medium, large)
            estimated_tokens: Estimated tokens for the request
            estimated_cost: Estimated cost for the request

        Returns:
            Tuple of (provider instance, pooled key used)
        """
        # Get tier configuration
        tier_config = self._tier_mapping.get(tier)
        if not tier_config:
            raise ValueError(f"Unknown tier: {tier}")

        provider_name = tier_config["provider"]
        model = tier_config["model"]

        # Select a key from the pool
        key = await self.key_pool.select_key(
            provider_name,
            estimated_tokens=estimated_tokens,
            estimated_cost=estimated_cost,
        )

        if not key:
            raise ProviderError(
                f"No available keys for provider {provider_name}",
                self._get_provider_type(provider_name),
            )

        # Get or create provider instance
        cache_key = f"{provider_name}:{key.key_id}"

        if provider_name not in self._providers:
            self._providers[provider_name] = {}

        if cache_key not in self._providers[provider_name]:
            provider = self._create_provider(
                provider_name,
                key.api_key,
                model,
            )
            self._providers[provider_name][cache_key] = provider

        return self._providers[provider_name][cache_key], key

    async def chat(
        self,
        tier: str,
        messages: List[Dict[str, str]],
        request_id: str = "",
        temperature: float = 0.7,
        max_tokens: int = 2048,
        **kwargs,
    ) -> ProviderResponse:
        """
        Generate chat completion using the appropriate provider for the tier.

        Args:
            tier: Model tier
            messages: Chat messages
            request_id: Request ID for tracking
            temperature: Sampling temperature
            max_tokens: Maximum tokens
            **kwargs: Additional parameters

        Returns:
            ProviderResponse
        """
        # Estimate tokens/cost for key selection
        prompt_text = " ".join(m.get("content", "") for m in messages)
        estimated_tokens = len(prompt_text) // 4 + max_tokens

        tier_config = self._tier_mapping.get(tier, {})
        cost_per_1k = tier_config.get("cost_per_1k_input", 0.01)
        estimated_cost = (estimated_tokens / 1000) * cost_per_1k

        # Get provider and key
        provider, key = await self.get_provider_for_tier(
            tier,
            estimated_tokens=estimated_tokens,
            estimated_cost=estimated_cost,
        )

        try:
            # Make the request
            response = await provider.chat(
                messages=messages,
                temperature=temperature,
                max_tokens=max_tokens,
                **kwargs,
            )

            # Record usage
            response.api_key_id = key.key_id
            await self.key_pool.record_usage(
                key.key_id,
                tokens=response.total_tokens,
                cost=response.cost,
                success=True,
            )

            if self.config.enable_usage_tracking:
                await self.usage_tracker.record(UsageRecord(
                    key_id=key.key_id,
                    provider=provider.provider_type.value,
                    model=response.model,
                    request_id=request_id,
                    prompt_tokens=response.prompt_tokens,
                    completion_tokens=response.completion_tokens,
                    total_tokens=response.total_tokens,
                    cost=response.cost,
                    tier=tier,
                    latency_ms=response.latency_ms,
                    success=True,
                ))

            return response

        except RateLimitError as e:
            # Mark key as rate limited
            retry_after = e.retry_after or 60
            await self.key_pool.mark_rate_limited(key.key_id, int(retry_after))

            # Record failure
            await self.key_pool.record_usage(key.key_id, success=False)

            if self.config.enable_usage_tracking:
                await self.usage_tracker.record(UsageRecord(
                    key_id=key.key_id,
                    provider=provider.provider_type.value,
                    model=provider.model,
                    request_id=request_id,
                    tier=tier,
                    success=False,
                    error_type="rate_limit",
                ))

            # Try with another key if failover is enabled
            if self.config.enable_failover:
                return await self.chat(
                    tier, messages, request_id, temperature, max_tokens, **kwargs
                )
            raise

        except Exception as e:
            # Record failure
            await self.key_pool.record_usage(key.key_id, success=False)

            if self.config.enable_usage_tracking:
                await self.usage_tracker.record(UsageRecord(
                    key_id=key.key_id,
                    provider=provider.provider_type.value,
                    model=provider.model,
                    request_id=request_id,
                    tier=tier,
                    success=False,
                    error_type=type(e).__name__,
                ))

            raise

    async def stream_chat(
        self,
        tier: str,
        messages: List[Dict[str, str]],
        **kwargs,
    ):
        """Stream chat completion."""
        provider, key = await self.get_provider_for_tier(tier)

        async for chunk in provider.stream_chat(messages, **kwargs):
            yield chunk

    def get_pool_status(self) -> Dict[str, Any]:
        """Get status of the provider pool."""
        return {
            "key_pool": self.key_pool.get_stats(),
            "tier_mapping": self._tier_mapping,
            "providers_cached": {
                provider: list(instances.keys())
                for provider, instances in self._providers.items()
            },
        }

    async def get_usage_summary(self) -> Dict[str, Any]:
        """Get usage summary from the tracker."""
        return await self.usage_tracker.get_summary()
