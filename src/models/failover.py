"""
Failover management with circuit breaker pattern.

This module provides resilient failover handling for model tiers,
implementing circuit breaker and retry logic for high availability.
"""

import asyncio
import logging
from typing import Optional, Dict, Any, Callable, TypeVar, List
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from enum import Enum
import functools

logger = logging.getLogger(__name__)

T = TypeVar("T")


class CircuitState(str, Enum):
    """Circuit breaker states."""
    CLOSED = "closed"      # Normal operation
    OPEN = "open"          # Failing, reject requests
    HALF_OPEN = "half_open"  # Testing recovery


@dataclass
class CircuitBreakerConfig:
    """Configuration for circuit breaker."""
    failure_threshold: int = 5          # Failures before opening
    success_threshold: int = 3          # Successes to close from half-open
    timeout_seconds: float = 30.0       # Time before trying half-open
    half_open_max_calls: int = 3        # Max calls in half-open state


@dataclass
class CircuitBreakerState:
    """State tracking for a circuit breaker."""
    state: CircuitState = CircuitState.CLOSED
    failure_count: int = 0
    success_count: int = 0
    last_failure_time: Optional[datetime] = None
    last_state_change: datetime = field(default_factory=datetime.now)
    half_open_calls: int = 0


class CircuitBreaker:
    """
    Circuit breaker for protecting against cascading failures.

    States:
    - CLOSED: Normal operation, requests pass through
    - OPEN: Service failing, requests are rejected
    - HALF_OPEN: Testing if service recovered
    """

    def __init__(
        self,
        name: str,
        config: Optional[CircuitBreakerConfig] = None,
    ):
        """
        Initialize circuit breaker.

        Args:
            name: Identifier for this circuit breaker
            config: Circuit breaker configuration
        """
        self.name = name
        self.config = config or CircuitBreakerConfig()
        self._state = CircuitBreakerState()
        self._lock = asyncio.Lock()

    @property
    def state(self) -> CircuitState:
        """Get current circuit state."""
        return self._state.state

    @property
    def is_available(self) -> bool:
        """Check if circuit allows requests."""
        if self._state.state == CircuitState.CLOSED:
            return True
        elif self._state.state == CircuitState.OPEN:
            # Check if timeout elapsed for half-open transition
            if self._state.last_failure_time:
                elapsed = datetime.now() - self._state.last_failure_time
                if elapsed.total_seconds() >= self.config.timeout_seconds:
                    return True  # Will transition to half-open
            return False
        else:  # HALF_OPEN
            return self._state.half_open_calls < self.config.half_open_max_calls

    async def call(
        self,
        func: Callable[..., T],
        *args,
        **kwargs,
    ) -> T:
        """
        Execute a function through the circuit breaker.

        Args:
            func: Async function to execute
            *args: Function arguments
            **kwargs: Function keyword arguments

        Returns:
            Function result

        Raises:
            CircuitOpenError: If circuit is open
        """
        async with self._lock:
            if not self.is_available:
                raise CircuitOpenError(
                    f"Circuit '{self.name}' is open. "
                    f"Retry after {self.config.timeout_seconds}s"
                )

            # Transition to half-open if needed
            if self._state.state == CircuitState.OPEN:
                self._transition_to(CircuitState.HALF_OPEN)

            if self._state.state == CircuitState.HALF_OPEN:
                self._state.half_open_calls += 1

        try:
            if asyncio.iscoroutinefunction(func):
                result = await func(*args, **kwargs)
            else:
                result = func(*args, **kwargs)

            await self._record_success()
            return result

        except Exception as e:
            await self._record_failure()
            raise

    async def _record_success(self) -> None:
        """Record a successful call."""
        async with self._lock:
            if self._state.state == CircuitState.HALF_OPEN:
                self._state.success_count += 1
                if self._state.success_count >= self.config.success_threshold:
                    self._transition_to(CircuitState.CLOSED)
            else:
                # Reset failure count on success
                self._state.failure_count = 0

    async def _record_failure(self) -> None:
        """Record a failed call."""
        async with self._lock:
            self._state.failure_count += 1
            self._state.last_failure_time = datetime.now()

            if self._state.state == CircuitState.HALF_OPEN:
                # Any failure in half-open returns to open
                self._transition_to(CircuitState.OPEN)
            elif self._state.failure_count >= self.config.failure_threshold:
                self._transition_to(CircuitState.OPEN)

    def _transition_to(self, new_state: CircuitState) -> None:
        """Transition to a new state."""
        old_state = self._state.state
        self._state.state = new_state
        self._state.last_state_change = datetime.now()

        if new_state == CircuitState.CLOSED:
            self._state.failure_count = 0
            self._state.success_count = 0
        elif new_state == CircuitState.HALF_OPEN:
            self._state.success_count = 0
            self._state.half_open_calls = 0
        elif new_state == CircuitState.OPEN:
            self._state.success_count = 0

        logger.info(f"Circuit '{self.name}' transitioned: {old_state.value} -> {new_state.value}")

    def get_status(self) -> Dict[str, Any]:
        """Get circuit breaker status."""
        return {
            "name": self.name,
            "state": self._state.state.value,
            "failure_count": self._state.failure_count,
            "success_count": self._state.success_count,
            "last_failure": (
                self._state.last_failure_time.isoformat()
                if self._state.last_failure_time else None
            ),
            "is_available": self.is_available,
        }

    async def reset(self) -> None:
        """Manually reset the circuit breaker."""
        async with self._lock:
            self._transition_to(CircuitState.CLOSED)
            logger.info(f"Circuit '{self.name}' manually reset")


class CircuitOpenError(Exception):
    """Raised when circuit breaker is open."""
    pass


@dataclass
class FailoverConfig:
    """Configuration for failover manager."""
    max_retries: int = 3
    base_delay_ms: float = 100.0
    max_delay_ms: float = 5000.0
    exponential_base: float = 2.0
    jitter: bool = True


class FailoverManager:
    """
    Manages failover across model tiers with retries and circuit breakers.

    Features:
    - Tier-level circuit breakers
    - Exponential backoff with jitter
    - Configurable failover chains
    - Health-aware routing
    """

    def __init__(
        self,
        failover_chain: Dict[str, List[str]],
        config: Optional[FailoverConfig] = None,
        circuit_config: Optional[CircuitBreakerConfig] = None,
    ):
        """
        Initialize failover manager.

        Args:
            failover_chain: Mapping of tier -> fallback tiers
            config: Failover configuration
            circuit_config: Circuit breaker configuration
        """
        self.failover_chain = failover_chain
        self.config = config or FailoverConfig()
        self.circuit_config = circuit_config or CircuitBreakerConfig()

        # Create circuit breakers for each tier
        all_tiers = set(failover_chain.keys())
        for fallbacks in failover_chain.values():
            all_tiers.update(fallbacks)

        self._circuits: Dict[str, CircuitBreaker] = {
            tier: CircuitBreaker(tier, self.circuit_config)
            for tier in all_tiers
        }

    def get_circuit(self, tier: str) -> CircuitBreaker:
        """Get circuit breaker for a tier."""
        if tier not in self._circuits:
            self._circuits[tier] = CircuitBreaker(tier, self.circuit_config)
        return self._circuits[tier]

    def _calculate_delay(self, attempt: int) -> float:
        """Calculate delay for retry with exponential backoff."""
        delay = self.config.base_delay_ms * (self.config.exponential_base ** attempt)
        delay = min(delay, self.config.max_delay_ms)

        if self.config.jitter:
            import random
            delay *= (0.5 + random.random())

        return delay / 1000.0  # Convert to seconds

    async def execute_with_failover(
        self,
        primary_tier: str,
        func: Callable[..., T],
        *args,
        **kwargs,
    ) -> tuple[str, T]:
        """
        Execute with failover across tiers.

        Args:
            primary_tier: Primary tier to try first
            func: Async function to execute (takes tier as first arg)
            *args: Additional arguments
            **kwargs: Keyword arguments

        Returns:
            Tuple of (tier_used, result)
        """
        tiers_to_try = [primary_tier] + self.failover_chain.get(primary_tier, [])
        last_error = None

        for tier in tiers_to_try:
            circuit = self.get_circuit(tier)

            if not circuit.is_available:
                logger.debug(f"Skipping tier '{tier}' - circuit open")
                continue

            for attempt in range(self.config.max_retries):
                try:
                    result = await circuit.call(func, tier, *args, **kwargs)
                    return (tier, result)

                except CircuitOpenError:
                    logger.warning(f"Circuit open for tier '{tier}'")
                    break  # Try next tier

                except Exception as e:
                    last_error = e
                    logger.warning(
                        f"Attempt {attempt + 1} failed for tier '{tier}': {e}"
                    )

                    if attempt < self.config.max_retries - 1:
                        delay = self._calculate_delay(attempt)
                        await asyncio.sleep(delay)

        raise FailoverExhaustedError(
            f"All tiers exhausted. Last error: {last_error}"
        )

    def get_available_tiers(self, primary_tier: str) -> List[str]:
        """Get list of available tiers starting from primary."""
        tiers = [primary_tier] + self.failover_chain.get(primary_tier, [])
        return [
            tier for tier in tiers
            if self._circuits.get(tier, CircuitBreaker(tier)).is_available
        ]

    def get_all_circuit_status(self) -> Dict[str, Any]:
        """Get status of all circuit breakers."""
        return {
            tier: circuit.get_status()
            for tier, circuit in self._circuits.items()
        }

    async def reset_circuit(self, tier: str) -> None:
        """Reset a specific circuit breaker."""
        if tier in self._circuits:
            await self._circuits[tier].reset()

    async def reset_all_circuits(self) -> None:
        """Reset all circuit breakers."""
        for circuit in self._circuits.values():
            await circuit.reset()


class FailoverExhaustedError(Exception):
    """Raised when all failover options are exhausted."""
    pass


def with_retry(
    max_retries: int = 3,
    base_delay: float = 0.1,
    exceptions: tuple = (Exception,),
):
    """
    Decorator for retrying async functions with exponential backoff.

    Args:
        max_retries: Maximum retry attempts
        base_delay: Base delay in seconds
        exceptions: Tuple of exceptions to catch
    """
    def decorator(func):
        @functools.wraps(func)
        async def wrapper(*args, **kwargs):
            last_error = None
            for attempt in range(max_retries):
                try:
                    return await func(*args, **kwargs)
                except exceptions as e:
                    last_error = e
                    if attempt < max_retries - 1:
                        delay = base_delay * (2 ** attempt)
                        await asyncio.sleep(delay)
            raise last_error
        return wrapper
    return decorator
