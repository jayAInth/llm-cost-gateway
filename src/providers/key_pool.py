"""
API Key Pool Manager.

Manages pools of API keys per provider with intelligent selection,
rotation, rate limit awareness, and budget tracking.
"""

import asyncio
import logging
import random
import time
from datetime import datetime, timedelta
from typing import Optional, Dict, Any, List, Callable
from dataclasses import dataclass, field
from enum import Enum
from collections import defaultdict
import hashlib

logger = logging.getLogger(__name__)


class KeySelectionStrategy(str, Enum):
    """Strategies for selecting API keys from the pool."""
    ROUND_ROBIN = "round_robin"          # Distribute evenly across keys
    LEAST_USED = "least_used"            # Use key with lowest current usage
    LEAST_SPEND = "least_spend"          # Use key with lowest current spend
    BUDGET_AWARE = "budget_aware"        # Prioritize keys with remaining budget
    RATE_LIMIT_AWARE = "rate_limit_aware"  # Avoid rate-limited keys
    RANDOM = "random"                    # Random selection from available keys
    WEIGHTED = "weighted"                # Weight by remaining capacity


@dataclass
class PooledKey:
    """Represents an API key in the pool."""
    key_id: str
    api_key: str
    provider: str
    name: str = ""

    # Budget configuration
    monthly_budget: Optional[float] = None
    daily_limit: Optional[float] = None

    # Current usage tracking (reset periodically)
    current_month_spend: float = 0.0
    current_day_spend: float = 0.0
    current_month_tokens: int = 0
    current_day_tokens: int = 0
    current_minute_requests: int = 0

    # Rate limiting
    rate_limit_rpm: int = 500  # Requests per minute
    rate_limit_tpm: int = 100000  # Tokens per minute
    is_rate_limited: bool = False
    rate_limited_until: Optional[datetime] = None

    # Health tracking
    is_active: bool = True
    is_healthy: bool = True
    last_used: Optional[datetime] = None
    last_error: Optional[str] = None
    error_count: int = 0
    success_count: int = 0

    # Timestamps
    created_at: datetime = field(default_factory=datetime.utcnow)
    month_reset_at: datetime = field(default_factory=lambda: datetime.utcnow().replace(day=1, hour=0, minute=0, second=0))
    day_reset_at: datetime = field(default_factory=lambda: datetime.utcnow().replace(hour=0, minute=0, second=0))
    minute_reset_at: datetime = field(default_factory=datetime.utcnow)

    @property
    def key_hash(self) -> str:
        """Get hash of API key (for logging without exposing key)."""
        return hashlib.sha256(self.api_key.encode()).hexdigest()[:16]

    @property
    def budget_remaining(self) -> Optional[float]:
        """Get remaining monthly budget."""
        if self.monthly_budget is None:
            return None
        return max(0, self.monthly_budget - self.current_month_spend)

    @property
    def daily_remaining(self) -> Optional[float]:
        """Get remaining daily limit."""
        if self.daily_limit is None:
            return None
        return max(0, self.daily_limit - self.current_day_spend)

    @property
    def is_budget_exhausted(self) -> bool:
        """Check if budget is exhausted."""
        if self.monthly_budget and self.current_month_spend >= self.monthly_budget:
            return True
        if self.daily_limit and self.current_day_spend >= self.daily_limit:
            return True
        return False

    @property
    def is_available(self) -> bool:
        """Check if key is available for use."""
        if not self.is_active or not self.is_healthy:
            return False
        if self.is_budget_exhausted:
            return False
        if self.is_rate_limited and self.rate_limited_until:
            if datetime.utcnow() < self.rate_limited_until:
                return False
            # Rate limit expired
            self.is_rate_limited = False
            self.rate_limited_until = None
        return True

    def check_rate_limit(self) -> bool:
        """Check if rate limit would be exceeded."""
        now = datetime.utcnow()

        # Reset minute counter if needed
        if (now - self.minute_reset_at).total_seconds() >= 60:
            self.current_minute_requests = 0
            self.minute_reset_at = now

        return self.current_minute_requests < self.rate_limit_rpm

    def record_usage(
        self,
        tokens: int = 0,
        cost: float = 0.0,
        success: bool = True,
    ) -> None:
        """Record usage for this key."""
        now = datetime.utcnow()
        self.last_used = now

        # Reset counters if needed
        if now.month != self.month_reset_at.month or now.year != self.month_reset_at.year:
            self.current_month_spend = 0.0
            self.current_month_tokens = 0
            self.month_reset_at = now.replace(day=1, hour=0, minute=0, second=0)

        if now.date() != self.day_reset_at.date():
            self.current_day_spend = 0.0
            self.current_day_tokens = 0
            self.day_reset_at = now.replace(hour=0, minute=0, second=0)

        if (now - self.minute_reset_at).total_seconds() >= 60:
            self.current_minute_requests = 0
            self.minute_reset_at = now

        # Update counters
        self.current_minute_requests += 1
        self.current_month_tokens += tokens
        self.current_day_tokens += tokens
        self.current_month_spend += cost
        self.current_day_spend += cost

        if success:
            self.success_count += 1
            self.error_count = max(0, self.error_count - 1)  # Decay error count
            self.is_healthy = True
        else:
            self.error_count += 1
            if self.error_count >= 5:
                self.is_healthy = False

    def mark_rate_limited(self, duration_seconds: int = 60) -> None:
        """Mark key as rate limited."""
        self.is_rate_limited = True
        self.rate_limited_until = datetime.utcnow() + timedelta(seconds=duration_seconds)
        logger.warning(f"Key {self.key_hash} rate limited until {self.rate_limited_until}")

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary (without exposing actual key)."""
        return {
            "key_id": self.key_id,
            "key_hash": self.key_hash,
            "provider": self.provider,
            "name": self.name,
            "is_active": self.is_active,
            "is_healthy": self.is_healthy,
            "is_available": self.is_available,
            "is_rate_limited": self.is_rate_limited,
            "monthly_budget": self.monthly_budget,
            "current_month_spend": round(self.current_month_spend, 4),
            "budget_remaining": round(self.budget_remaining, 4) if self.budget_remaining else None,
            "daily_limit": self.daily_limit,
            "current_day_spend": round(self.current_day_spend, 4),
            "daily_remaining": round(self.daily_remaining, 4) if self.daily_remaining else None,
            "current_month_tokens": self.current_month_tokens,
            "success_count": self.success_count,
            "error_count": self.error_count,
            "last_used": self.last_used.isoformat() if self.last_used else None,
        }


class APIKeyPool:
    """
    Manages a pool of API keys for one or more providers.

    Features:
    - Multiple selection strategies
    - Budget awareness
    - Rate limit tracking
    - Automatic key rotation
    - Health monitoring
    """

    def __init__(
        self,
        strategy: KeySelectionStrategy = KeySelectionStrategy.BUDGET_AWARE,
        fallback_strategy: KeySelectionStrategy = KeySelectionStrategy.ROUND_ROBIN,
    ):
        """
        Initialize API key pool.

        Args:
            strategy: Primary key selection strategy
            fallback_strategy: Strategy to use if primary fails
        """
        self.strategy = strategy
        self.fallback_strategy = fallback_strategy

        # Keys organized by provider
        self._keys: Dict[str, List[PooledKey]] = defaultdict(list)
        self._key_index: Dict[str, PooledKey] = {}  # key_id -> PooledKey

        # Round robin tracking
        self._rr_index: Dict[str, int] = defaultdict(int)

        # Lock for thread safety
        self._lock = asyncio.Lock()

    def add_key(self, key: PooledKey) -> None:
        """Add a key to the pool."""
        self._keys[key.provider].append(key)
        self._key_index[key.key_id] = key
        logger.info(f"Added key {key.key_hash} for provider {key.provider}")

    def add_keys(self, keys: List[PooledKey]) -> None:
        """Add multiple keys to the pool."""
        for key in keys:
            self.add_key(key)

    def remove_key(self, key_id: str) -> bool:
        """Remove a key from the pool."""
        if key_id not in self._key_index:
            return False

        key = self._key_index.pop(key_id)
        self._keys[key.provider].remove(key)
        logger.info(f"Removed key {key.key_hash} from provider {key.provider}")
        return True

    def get_key(self, key_id: str) -> Optional[PooledKey]:
        """Get a key by ID."""
        return self._key_index.get(key_id)

    async def select_key(
        self,
        provider: str,
        estimated_tokens: int = 0,
        estimated_cost: float = 0.0,
    ) -> Optional[PooledKey]:
        """
        Select the best available key for a provider.

        Args:
            provider: Provider name
            estimated_tokens: Estimated tokens for request
            estimated_cost: Estimated cost for request

        Returns:
            PooledKey or None if no keys available
        """
        async with self._lock:
            keys = self._keys.get(provider, [])

            if not keys:
                logger.warning(f"No keys configured for provider {provider}")
                return None

            # Filter to available keys
            available = [k for k in keys if k.is_available and k.check_rate_limit()]

            if not available:
                logger.warning(f"No available keys for provider {provider}")
                # Try to find any key that's not permanently disabled
                available = [k for k in keys if k.is_active]
                if not available:
                    return None

            # Apply selection strategy
            selected = self._apply_strategy(available, provider, estimated_cost)

            if selected:
                logger.debug(f"Selected key {selected.key_hash} for {provider}")

            return selected

    def _apply_strategy(
        self,
        keys: List[PooledKey],
        provider: str,
        estimated_cost: float = 0.0,
    ) -> Optional[PooledKey]:
        """Apply selection strategy to choose a key."""
        if not keys:
            return None

        if len(keys) == 1:
            return keys[0]

        strategy = self.strategy

        if strategy == KeySelectionStrategy.ROUND_ROBIN:
            idx = self._rr_index[provider] % len(keys)
            self._rr_index[provider] += 1
            return keys[idx]

        elif strategy == KeySelectionStrategy.RANDOM:
            return random.choice(keys)

        elif strategy == KeySelectionStrategy.LEAST_USED:
            return min(keys, key=lambda k: k.success_count + k.error_count)

        elif strategy == KeySelectionStrategy.LEAST_SPEND:
            return min(keys, key=lambda k: k.current_month_spend)

        elif strategy == KeySelectionStrategy.BUDGET_AWARE:
            # Prefer keys with most remaining budget
            keys_with_budget = [k for k in keys if k.budget_remaining is not None]
            if keys_with_budget:
                # Check if any key can handle the estimated cost
                affordable = [
                    k for k in keys_with_budget
                    if k.budget_remaining >= estimated_cost
                ]
                if affordable:
                    return max(affordable, key=lambda k: k.budget_remaining)
                # Fall back to key with most budget
                return max(keys_with_budget, key=lambda k: k.budget_remaining)
            # No budget tracking, use least spend
            return min(keys, key=lambda k: k.current_month_spend)

        elif strategy == KeySelectionStrategy.RATE_LIMIT_AWARE:
            # Prefer keys with most remaining rate capacity
            return min(keys, key=lambda k: k.current_minute_requests)

        elif strategy == KeySelectionStrategy.WEIGHTED:
            # Weight by remaining capacity (budget + rate limit headroom)
            def weight(k: PooledKey) -> float:
                budget_weight = k.budget_remaining if k.budget_remaining else 1000.0
                rate_weight = k.rate_limit_rpm - k.current_minute_requests
                return budget_weight * (rate_weight / k.rate_limit_rpm)

            return max(keys, key=weight)

        # Default to round robin
        idx = self._rr_index[provider] % len(keys)
        self._rr_index[provider] += 1
        return keys[idx]

    async def record_usage(
        self,
        key_id: str,
        tokens: int = 0,
        cost: float = 0.0,
        success: bool = True,
    ) -> None:
        """Record usage for a key."""
        async with self._lock:
            key = self._key_index.get(key_id)
            if key:
                key.record_usage(tokens, cost, success)

    async def mark_rate_limited(
        self,
        key_id: str,
        duration_seconds: int = 60,
    ) -> None:
        """Mark a key as rate limited."""
        async with self._lock:
            key = self._key_index.get(key_id)
            if key:
                key.mark_rate_limited(duration_seconds)

    def get_provider_keys(self, provider: str) -> List[PooledKey]:
        """Get all keys for a provider."""
        return self._keys.get(provider, [])

    def get_all_keys(self) -> List[PooledKey]:
        """Get all keys in the pool."""
        return list(self._key_index.values())

    def get_available_providers(self) -> List[str]:
        """Get list of providers with available keys."""
        return [
            provider for provider, keys in self._keys.items()
            if any(k.is_available for k in keys)
        ]

    def get_stats(self) -> Dict[str, Any]:
        """Get pool statistics."""
        stats = {
            "total_keys": len(self._key_index),
            "providers": {},
            "strategy": self.strategy.value,
        }

        for provider, keys in self._keys.items():
            available = sum(1 for k in keys if k.is_available)
            total_spend = sum(k.current_month_spend for k in keys)
            total_tokens = sum(k.current_month_tokens for k in keys)

            stats["providers"][provider] = {
                "total_keys": len(keys),
                "available_keys": available,
                "total_month_spend": round(total_spend, 4),
                "total_month_tokens": total_tokens,
                "keys": [k.to_dict() for k in keys],
            }

        return stats

    def reset_daily_counters(self) -> None:
        """Reset daily counters for all keys."""
        for key in self._key_index.values():
            key.current_day_spend = 0.0
            key.current_day_tokens = 0
            key.day_reset_at = datetime.utcnow().replace(hour=0, minute=0, second=0)

    def reset_monthly_counters(self) -> None:
        """Reset monthly counters for all keys."""
        for key in self._key_index.values():
            key.current_month_spend = 0.0
            key.current_month_tokens = 0
            key.month_reset_at = datetime.utcnow().replace(day=1, hour=0, minute=0, second=0)


def create_key_pool_from_config(config: Dict[str, Any]) -> APIKeyPool:
    """
    Create an API key pool from configuration.

    Expected config format:
    {
        "strategy": "budget_aware",
        "providers": {
            "openai": {
                "keys": [
                    {
                        "key": "sk-...",
                        "name": "Primary",
                        "monthly_budget": 100.0,
                        "daily_limit": 10.0,
                        "rate_limit_rpm": 500
                    }
                ]
            }
        }
    }
    """
    strategy = KeySelectionStrategy(config.get("strategy", "budget_aware"))
    pool = APIKeyPool(strategy=strategy)

    providers = config.get("providers", {})

    for provider_name, provider_config in providers.items():
        keys_config = provider_config.get("keys", [])

        for i, key_config in enumerate(keys_config):
            key = PooledKey(
                key_id=key_config.get("id", f"{provider_name}-key-{i}"),
                api_key=key_config["key"],
                provider=provider_name,
                name=key_config.get("name", f"Key {i+1}"),
                monthly_budget=key_config.get("monthly_budget"),
                daily_limit=key_config.get("daily_limit"),
                rate_limit_rpm=key_config.get("rate_limit_rpm", 500),
                rate_limit_tpm=key_config.get("rate_limit_tpm", 100000),
            )
            pool.add_key(key)

    return pool
