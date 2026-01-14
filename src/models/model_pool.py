"""
Model Pool for managing tiered LLM instances.

This module provides a pool manager for multiple model tiers,
handling load balancing, health monitoring, and instance management.
"""

import asyncio
import logging
from typing import Optional, Dict, Any, List
from dataclasses import dataclass, field
from datetime import datetime
from enum import Enum

from .vllm_client import VLLMClient, GenerationConfig, GenerationResult

logger = logging.getLogger(__name__)


@dataclass
class ModelConfig:
    """Configuration for a model tier."""
    tier: str
    model_name: str
    endpoints: List[str]  # Multiple endpoints for load balancing
    api_key: Optional[str] = None
    timeout: float = 60.0
    max_retries: int = 3
    cost_per_1k_input: float = 0.01
    cost_per_1k_output: float = 0.02
    max_concurrent: int = 100
    priority: int = 1  # Higher = preferred for failover

    def to_dict(self) -> Dict[str, Any]:
        return {
            "tier": self.tier,
            "model_name": self.model_name,
            "endpoints": self.endpoints,
            "cost_per_1k_input": self.cost_per_1k_input,
            "cost_per_1k_output": self.cost_per_1k_output,
            "max_concurrent": self.max_concurrent,
            "priority": self.priority,
        }


class LoadBalanceStrategy(str, Enum):
    """Load balancing strategies for model endpoints."""
    ROUND_ROBIN = "round_robin"
    LEAST_CONNECTIONS = "least_connections"
    WEIGHTED = "weighted"
    RANDOM = "random"


@dataclass
class EndpointState:
    """State tracking for a single endpoint."""
    url: str
    client: VLLMClient
    active_connections: int = 0
    total_requests: int = 0
    total_errors: int = 0
    is_healthy: bool = True
    last_used: Optional[datetime] = None
    avg_latency_ms: float = 0.0


class ModelPool:
    """
    Pool manager for tiered LLM models.

    Features:
    - Multiple model tiers (small, medium, large)
    - Load balancing across endpoints
    - Health monitoring
    - Automatic failover
    - Connection management
    """

    def __init__(
        self,
        configs: List[ModelConfig],
        lb_strategy: LoadBalanceStrategy = LoadBalanceStrategy.LEAST_CONNECTIONS,
        health_check_interval: float = 30.0,
    ):
        """
        Initialize the model pool.

        Args:
            configs: List of model configurations
            lb_strategy: Load balancing strategy
            health_check_interval: Seconds between health checks
        """
        self.configs = {c.tier: c for c in configs}
        self.lb_strategy = lb_strategy
        self.health_check_interval = health_check_interval

        # Initialize endpoint pools
        self._pools: Dict[str, List[EndpointState]] = {}
        self._round_robin_idx: Dict[str, int] = {}
        self._health_check_task: Optional[asyncio.Task] = None
        self._semaphores: Dict[str, asyncio.Semaphore] = {}

        self._initialize_pools()

    def _initialize_pools(self) -> None:
        """Initialize client pools for all tiers."""
        for tier, config in self.configs.items():
            endpoints = []
            for url in config.endpoints:
                client = VLLMClient(
                    base_url=url,
                    model_name=config.model_name,
                    api_key=config.api_key,
                    timeout=config.timeout,
                    max_retries=config.max_retries,
                )
                endpoints.append(EndpointState(url=url, client=client))

            self._pools[tier] = endpoints
            self._round_robin_idx[tier] = 0
            self._semaphores[tier] = asyncio.Semaphore(config.max_concurrent)

            logger.info(f"Initialized pool for tier '{tier}' with {len(endpoints)} endpoints")

    async def start(self) -> None:
        """Start the pool manager and health checking."""
        self._health_check_task = asyncio.create_task(self._health_check_loop())
        logger.info("Model pool started")

    async def stop(self) -> None:
        """Stop the pool manager and close all connections."""
        if self._health_check_task:
            self._health_check_task.cancel()
            try:
                await self._health_check_task
            except asyncio.CancelledError:
                pass

        for tier, endpoints in self._pools.items():
            for endpoint in endpoints:
                await endpoint.client.close()

        logger.info("Model pool stopped")

    async def _health_check_loop(self) -> None:
        """Periodic health check for all endpoints."""
        while True:
            try:
                await asyncio.sleep(self.health_check_interval)
                await self._check_all_health()
            except asyncio.CancelledError:
                break
            except Exception as e:
                logger.error(f"Health check error: {e}")

    async def _check_all_health(self) -> None:
        """Check health of all endpoints."""
        tasks = []
        for tier, endpoints in self._pools.items():
            for endpoint in endpoints:
                tasks.append(self._check_endpoint_health(endpoint))
        await asyncio.gather(*tasks, return_exceptions=True)

    async def _check_endpoint_health(self, endpoint: EndpointState) -> None:
        """Check health of a single endpoint."""
        try:
            is_healthy = await endpoint.client.health_check()
            if is_healthy and not endpoint.is_healthy:
                logger.info(f"Endpoint {endpoint.url} recovered")
            elif not is_healthy and endpoint.is_healthy:
                logger.warning(f"Endpoint {endpoint.url} is unhealthy")
            endpoint.is_healthy = is_healthy
        except Exception as e:
            logger.error(f"Health check failed for {endpoint.url}: {e}")
            endpoint.is_healthy = False

    def _select_endpoint(self, tier: str) -> Optional[EndpointState]:
        """Select an endpoint using the configured load balancing strategy."""
        endpoints = self._pools.get(tier, [])
        healthy = [e for e in endpoints if e.is_healthy]

        if not healthy:
            logger.warning(f"No healthy endpoints for tier '{tier}'")
            return None

        if self.lb_strategy == LoadBalanceStrategy.ROUND_ROBIN:
            idx = self._round_robin_idx[tier] % len(healthy)
            self._round_robin_idx[tier] += 1
            return healthy[idx]

        elif self.lb_strategy == LoadBalanceStrategy.LEAST_CONNECTIONS:
            return min(healthy, key=lambda e: e.active_connections)

        elif self.lb_strategy == LoadBalanceStrategy.RANDOM:
            import random
            return random.choice(healthy)

        else:  # WEIGHTED - use least connections as default
            return min(healthy, key=lambda e: e.active_connections)

    async def generate(
        self,
        tier: str,
        prompt: str,
        config: Optional[GenerationConfig] = None,
        **kwargs,
    ) -> GenerationResult:
        """
        Generate text using the specified tier.

        Args:
            tier: Model tier (small, medium, large)
            prompt: Input prompt
            config: Generation configuration
            **kwargs: Additional generation parameters

        Returns:
            GenerationResult with text and metadata
        """
        if tier not in self._pools:
            raise ValueError(f"Unknown tier: {tier}")

        semaphore = self._semaphores[tier]
        async with semaphore:
            endpoint = self._select_endpoint(tier)
            if not endpoint:
                raise Exception(f"No available endpoints for tier '{tier}'")

            endpoint.active_connections += 1
            endpoint.last_used = datetime.now()

            try:
                result = await endpoint.client.generate_full(prompt, config, **kwargs)
                endpoint.total_requests += 1

                # Update latency tracking (exponential moving average)
                alpha = 0.1
                endpoint.avg_latency_ms = (
                    alpha * result.latency_ms +
                    (1 - alpha) * endpoint.avg_latency_ms
                )

                return result

            except Exception as e:
                endpoint.total_errors += 1
                endpoint.is_healthy = False
                logger.error(f"Generation error on {endpoint.url}: {e}")
                raise

            finally:
                endpoint.active_connections -= 1

    async def chat(
        self,
        tier: str,
        messages: List[Dict[str, str]],
        config: Optional[GenerationConfig] = None,
        **kwargs,
    ) -> GenerationResult:
        """
        Generate chat completion using the specified tier.

        Args:
            tier: Model tier
            messages: Chat messages
            config: Generation configuration
            **kwargs: Additional parameters

        Returns:
            GenerationResult
        """
        if tier not in self._pools:
            raise ValueError(f"Unknown tier: {tier}")

        semaphore = self._semaphores[tier]
        async with semaphore:
            endpoint = self._select_endpoint(tier)
            if not endpoint:
                raise Exception(f"No available endpoints for tier '{tier}'")

            endpoint.active_connections += 1
            endpoint.last_used = datetime.now()

            try:
                result = await endpoint.client.chat(messages, config, **kwargs)
                endpoint.total_requests += 1

                alpha = 0.1
                endpoint.avg_latency_ms = (
                    alpha * result.latency_ms +
                    (1 - alpha) * endpoint.avg_latency_ms
                )

                return result

            except Exception as e:
                endpoint.total_errors += 1
                endpoint.is_healthy = False
                raise

            finally:
                endpoint.active_connections -= 1

    def get_tier_status(self, tier: str) -> Dict[str, Any]:
        """Get status for a specific tier."""
        if tier not in self._pools:
            return {"error": f"Unknown tier: {tier}"}

        endpoints = self._pools[tier]
        healthy_count = sum(1 for e in endpoints if e.is_healthy)

        return {
            "tier": tier,
            "total_endpoints": len(endpoints),
            "healthy_endpoints": healthy_count,
            "config": self.configs[tier].to_dict(),
            "endpoints": [
                {
                    "url": e.url,
                    "healthy": e.is_healthy,
                    "active_connections": e.active_connections,
                    "total_requests": e.total_requests,
                    "total_errors": e.total_errors,
                    "avg_latency_ms": round(e.avg_latency_ms, 2),
                }
                for e in endpoints
            ],
        }

    def get_all_status(self) -> Dict[str, Any]:
        """Get status for all tiers."""
        return {
            tier: self.get_tier_status(tier)
            for tier in self._pools.keys()
        }

    def is_tier_available(self, tier: str) -> bool:
        """Check if a tier has at least one healthy endpoint."""
        if tier not in self._pools:
            return False
        return any(e.is_healthy for e in self._pools[tier])

    def get_available_tiers(self) -> List[str]:
        """Get list of tiers with healthy endpoints."""
        return [
            tier for tier in self._pools.keys()
            if self.is_tier_available(tier)
        ]
