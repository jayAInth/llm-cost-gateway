"""
Configuration management with Pydantic settings.

Supports environment variables, .env files, and YAML config.
Includes multi-provider API key configuration for cost optimization.
"""

import os
import json
from typing import Optional, List, Dict, Any
from functools import lru_cache
from pydantic import Field, field_validator
from pydantic_settings import BaseSettings


class ModelTierConfig(BaseSettings):
    """Configuration for a model tier."""
    model_name: str
    endpoints: List[str] = []
    cost_per_1k_input: float = 0.01
    cost_per_1k_output: float = 0.02
    max_concurrent: int = 100
    timeout: float = 60.0


class ProviderKeyConfig:
    """Configuration for a single provider API key."""
    def __init__(
        self,
        key: str,
        name: str = "",
        monthly_budget: Optional[float] = None,
        daily_limit: Optional[float] = None,
        rate_limit_rpm: int = 500,
        rate_limit_tpm: int = 100000,
    ):
        self.key = key
        self.name = name
        self.monthly_budget = monthly_budget
        self.daily_limit = daily_limit
        self.rate_limit_rpm = rate_limit_rpm
        self.rate_limit_tpm = rate_limit_tpm


class Settings(BaseSettings):
    """
    Application settings loaded from environment.

    Environment variables take precedence over .env file.
    """

    # Application
    app_name: str = Field("Cost Control Model Router", alias="APP_NAME")
    app_version: str = Field("1.0.0", alias="APP_VERSION")
    environment: str = Field("development", alias="ENVIRONMENT")
    debug: bool = Field(False, alias="DEBUG")
    log_level: str = Field("INFO", alias="LOG_LEVEL")

    # API
    api_host: str = Field("0.0.0.0", alias="API_HOST")
    api_port: int = Field(8000, alias="API_PORT")
    api_workers: int = Field(4, alias="API_WORKERS")
    api_key: Optional[str] = Field(None, alias="API_KEY")

    # Database
    database_url: str = Field(
        "postgresql://postgres:postgres@localhost:5432/router",
        alias="DATABASE_URL",
    )
    db_pool_size: int = Field(20, alias="DB_POOL_SIZE")
    db_max_overflow: int = Field(10, alias="DB_MAX_OVERFLOW")

    # Redis
    redis_url: str = Field("redis://localhost:6379", alias="REDIS_URL")
    cache_ttl: int = Field(3600, alias="CACHE_TTL")
    cache_similarity_threshold: float = Field(0.92, alias="CACHE_SIMILARITY_THRESHOLD")

    # Classifier (Phi-4 Mini)
    classifier_endpoint: str = Field(
        "http://localhost:8001",
        alias="CLASSIFIER_ENDPOINT",
    )
    classifier_model: str = Field(
        "microsoft/phi-4-mini-instruct",
        alias="CLASSIFIER_MODEL",
    )
    classifier_timeout: float = Field(5.0, alias="CLASSIFIER_TIMEOUT")

    # Model tiers (stored as comma-separated strings, parsed to lists)
    small_tier_endpoints_str: str = Field(
        "http://localhost:8002",
        alias="SMALL_TIER_ENDPOINTS",
    )
    small_tier_model: str = Field(
        "meta-llama/Llama-4-Scout-8B-Instruct",
        alias="SMALL_TIER_MODEL",
    )

    medium_tier_endpoints_str: str = Field(
        "http://localhost:8003",
        alias="MEDIUM_TIER_ENDPOINTS",
    )
    medium_tier_model: str = Field(
        "meta-llama/Llama-4-Scout-17B-Instruct",
        alias="MEDIUM_TIER_MODEL",
    )

    large_tier_endpoints_str: str = Field(
        "http://localhost:8004",
        alias="LARGE_TIER_ENDPOINTS",
    )
    large_tier_model: str = Field(
        "meta-llama/Llama-4-Maverick-70B-Instruct",
        alias="LARGE_TIER_MODEL",
    )

    @property
    def small_tier_endpoints(self) -> List[str]:
        return [e.strip() for e in self.small_tier_endpoints_str.split(",") if e.strip()]

    @property
    def medium_tier_endpoints(self) -> List[str]:
        return [e.strip() for e in self.medium_tier_endpoints_str.split(",") if e.strip()]

    @property
    def large_tier_endpoints(self) -> List[str]:
        return [e.strip() for e in self.large_tier_endpoints_str.split(",") if e.strip()]

    # Routing
    confidence_threshold: float = Field(0.70, alias="CONFIDENCE_THRESHOLD")
    cost_optimization_mode: str = Field("balanced", alias="COST_OPTIMIZATION_MODE")
    enable_quality_guardrails: bool = Field(True, alias="ENABLE_QUALITY_GUARDRAILS")
    max_retries: int = Field(3, alias="MAX_RETRIES")

    # GDPR
    data_retention_days: int = Field(90, alias="DATA_RETENTION_DAYS")
    enable_pii_detection: bool = Field(True, alias="ENABLE_PII_DETECTION")
    anonymize_logs: bool = Field(True, alias="ANONYMIZE_LOGS")

    # Rate limiting
    rate_limit_enabled: bool = Field(True, alias="RATE_LIMIT_ENABLED")
    rate_limit_requests: int = Field(100, alias="RATE_LIMIT_REQUESTS")
    rate_limit_window: int = Field(60, alias="RATE_LIMIT_WINDOW")

    # Metrics
    metrics_enabled: bool = Field(True, alias="METRICS_ENABLED")
    metrics_port: int = Field(9090, alias="METRICS_PORT")

    # ==========================================================================
    # Multi-Provider API Key Configuration
    # ==========================================================================

    # Provider mode: "vllm" (self-hosted) or "cloud" (external providers)
    provider_mode: str = Field("vllm", alias="PROVIDER_MODE")

    # Key selection strategy: round_robin, least_spend, budget_aware, etc.
    key_selection_strategy: str = Field("budget_aware", alias="KEY_SELECTION_STRATEGY")

    # OpenAI Configuration
    openai_api_keys_str: str = Field("", alias="OPENAI_API_KEYS")
    openai_key_budgets_str: str = Field("", alias="OPENAI_KEY_BUDGETS")
    openai_base_url: str = Field("https://api.openai.com/v1", alias="OPENAI_BASE_URL")

    # Anthropic Configuration
    anthropic_api_keys_str: str = Field("", alias="ANTHROPIC_API_KEYS")
    anthropic_key_budgets_str: str = Field("", alias="ANTHROPIC_KEY_BUDGETS")

    # Azure OpenAI Configuration
    azure_openai_api_keys_str: str = Field("", alias="AZURE_OPENAI_API_KEYS")
    azure_openai_endpoints_str: str = Field("", alias="AZURE_OPENAI_ENDPOINTS")
    azure_openai_deployments_str: str = Field("", alias="AZURE_OPENAI_DEPLOYMENTS")
    azure_openai_api_version: str = Field("2024-02-15-preview", alias="AZURE_OPENAI_API_VERSION")

    # Provider-to-Tier Mapping (for cloud mode)
    small_tier_provider: str = Field("openai", alias="SMALL_TIER_PROVIDER")
    small_tier_cloud_model: str = Field("gpt-4o-mini", alias="SMALL_TIER_CLOUD_MODEL")

    medium_tier_provider: str = Field("openai", alias="MEDIUM_TIER_PROVIDER")
    medium_tier_cloud_model: str = Field("gpt-4o", alias="MEDIUM_TIER_CLOUD_MODEL")

    large_tier_provider: str = Field("anthropic", alias="LARGE_TIER_PROVIDER")
    large_tier_cloud_model: str = Field("claude-sonnet-4-20250514", alias="LARGE_TIER_CLOUD_MODEL")

    # Authentication settings
    require_api_key: bool = Field(True, alias="REQUIRE_API_KEY")
    allow_anonymous_dev: bool = Field(True, alias="ALLOW_ANONYMOUS_DEV")

    # CORS settings
    cors_origins_str: str = Field("", alias="CORS_ORIGINS")

    @property
    def cors_origins(self) -> List[str]:
        """Get CORS origins list."""
        if not self.cors_origins_str:
            return ["*"] if self.debug else []
        return [o.strip() for o in self.cors_origins_str.split(",") if o.strip()]

    @property
    def openai_api_keys(self) -> List[str]:
        """Parse OpenAI API keys from comma-separated string."""
        if not self.openai_api_keys_str:
            return []
        return [k.strip() for k in self.openai_api_keys_str.split(",") if k.strip()]

    @property
    def openai_key_budgets(self) -> List[float]:
        """Parse OpenAI key budgets from comma-separated string."""
        if not self.openai_key_budgets_str:
            return []
        return [float(b.strip()) for b in self.openai_key_budgets_str.split(",") if b.strip()]

    @property
    def anthropic_api_keys(self) -> List[str]:
        """Parse Anthropic API keys from comma-separated string."""
        if not self.anthropic_api_keys_str:
            return []
        return [k.strip() for k in self.anthropic_api_keys_str.split(",") if k.strip()]

    @property
    def anthropic_key_budgets(self) -> List[float]:
        """Parse Anthropic key budgets from comma-separated string."""
        if not self.anthropic_key_budgets_str:
            return []
        return [float(b.strip()) for b in self.anthropic_key_budgets_str.split(",") if b.strip()]

    @property
    def azure_openai_api_keys(self) -> List[str]:
        """Parse Azure OpenAI API keys."""
        if not self.azure_openai_api_keys_str:
            return []
        return [k.strip() for k in self.azure_openai_api_keys_str.split(",") if k.strip()]

    @property
    def azure_openai_endpoints(self) -> List[str]:
        """Parse Azure OpenAI endpoints."""
        if not self.azure_openai_endpoints_str:
            return []
        return [e.strip() for e in self.azure_openai_endpoints_str.split(",") if e.strip()]

    @property
    def azure_openai_deployments(self) -> List[str]:
        """Parse Azure OpenAI deployment names."""
        if not self.azure_openai_deployments_str:
            return []
        return [d.strip() for d in self.azure_openai_deployments_str.split(",") if d.strip()]

    @property
    def is_cloud_mode(self) -> bool:
        """Check if running in cloud provider mode."""
        return self.provider_mode.lower() == "cloud"

    @property
    def is_production(self) -> bool:
        """Check if running in production."""
        return self.environment.lower() == "production"

    def get_provider_key_configs(self, provider: str) -> List[ProviderKeyConfig]:
        """Get API key configurations for a provider."""
        if provider == "openai":
            keys = self.openai_api_keys
            budgets = self.openai_key_budgets
        elif provider == "anthropic":
            keys = self.anthropic_api_keys
            budgets = self.anthropic_key_budgets
        else:
            return []

        configs = []
        for i, key in enumerate(keys):
            budget = budgets[i] if i < len(budgets) else None
            configs.append(ProviderKeyConfig(
                key=key,
                name=f"{provider}-key-{i+1}",
                monthly_budget=budget,
            ))
        return configs

    def get_tier_provider_config(self, tier: str) -> Dict[str, Any]:
        """Get provider configuration for a tier (cloud mode)."""
        tier_configs = {
            "small": {
                "provider": self.small_tier_provider,
                "model": self.small_tier_cloud_model,
            },
            "medium": {
                "provider": self.medium_tier_provider,
                "model": self.medium_tier_cloud_model,
            },
            "large": {
                "provider": self.large_tier_provider,
                "model": self.large_tier_cloud_model,
            },
        }
        return tier_configs.get(tier, {"provider": "openai", "model": "gpt-4o-mini"})

    @field_validator("environment")
    @classmethod
    def validate_environment(cls, v):
        """Validate environment value."""
        valid = ["development", "staging", "production"]
        if v not in valid:
            raise ValueError(f"environment must be one of {valid}")
        return v

    @field_validator("cost_optimization_mode")
    @classmethod
    def validate_optimization_mode(cls, v):
        """Validate optimization mode."""
        valid = ["aggressive", "balanced", "quality"]
        if v not in valid:
            raise ValueError(f"cost_optimization_mode must be one of {valid}")
        return v

    @field_validator("provider_mode")
    @classmethod
    def validate_provider_mode(cls, v):
        """Validate provider mode."""
        valid = ["vllm", "cloud", "hybrid"]
        if v.lower() not in valid:
            raise ValueError(f"provider_mode must be one of {valid}")
        return v.lower()

    @field_validator("key_selection_strategy")
    @classmethod
    def validate_key_selection_strategy(cls, v):
        """Validate key selection strategy."""
        valid = [
            "round_robin", "least_used", "least_spend",
            "budget_aware", "rate_limit_aware", "random", "weighted"
        ]
        if v.lower() not in valid:
            raise ValueError(f"key_selection_strategy must be one of {valid}")
        return v.lower()

    def get_tier_config(self, tier: str) -> Dict[str, Any]:
        """Get configuration for a specific tier."""
        configs = {
            "small": {
                "endpoints": self.small_tier_endpoints,
                "model_name": self.small_tier_model,
                "cost_per_1k_input": 0.0015,
                "cost_per_1k_output": 0.002,
            },
            "medium": {
                "endpoints": self.medium_tier_endpoints,
                "model_name": self.medium_tier_model,
                "cost_per_1k_input": 0.006,
                "cost_per_1k_output": 0.008,
            },
            "large": {
                "endpoints": self.large_tier_endpoints,
                "model_name": self.large_tier_model,
                "cost_per_1k_input": 0.020,
                "cost_per_1k_output": 0.025,
            },
        }
        return configs.get(tier, {})

    model_config = {
        "env_file": ".env",
        "env_file_encoding": "utf-8",
        "case_sensitive": False,
        "extra": "ignore",
        "env_parse_none_str": "None",
    }


@lru_cache()
def get_settings() -> Settings:
    """
    Get cached settings instance.

    Returns:
        Settings instance with values from environment
    """
    return Settings()


def reload_settings() -> Settings:
    """
    Reload settings (clears cache).

    Returns:
        Fresh Settings instance
    """
    get_settings.cache_clear()
    return get_settings()
