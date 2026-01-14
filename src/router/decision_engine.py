"""
Routing Decision Engine for model tier selection.

This module implements the core routing logic that maps classification
results to model tiers, handles failover, and applies business rules.
"""

import asyncio
import logging
from enum import Enum
from typing import Optional, Dict, Any, List
from dataclasses import dataclass, field
from datetime import datetime, timedelta

from .classifier import ComplexityLevel, ClassificationResult

logger = logging.getLogger(__name__)


class ModelTier(str, Enum):
    """Available model tiers for routing."""
    SMALL = "small"    # Llama 4 Scout 8B
    MEDIUM = "medium"  # Llama 4 Scout 17B
    LARGE = "large"    # Llama 4 Maverick 70B

    @property
    def model_name(self) -> str:
        """Get the actual model identifier."""
        return {
            ModelTier.SMALL: "meta-llama/Llama-4-Scout-8B-Instruct",
            ModelTier.MEDIUM: "meta-llama/Llama-4-Scout-17B-Instruct",
            ModelTier.LARGE: "meta-llama/Llama-4-Maverick-70B-Instruct",
        }[self]

    @property
    def cost_per_1k_input(self) -> float:
        """Cost per 1K input tokens in EUR."""
        return {
            ModelTier.SMALL: 0.0015,
            ModelTier.MEDIUM: 0.006,
            ModelTier.LARGE: 0.020,
        }[self]

    @property
    def cost_per_1k_output(self) -> float:
        """Cost per 1K output tokens in EUR."""
        return {
            ModelTier.SMALL: 0.002,
            ModelTier.MEDIUM: 0.008,
            ModelTier.LARGE: 0.025,
        }[self]

    @property
    def max_context_length(self) -> int:
        """Maximum context length in tokens."""
        return {
            ModelTier.SMALL: 32768,
            ModelTier.MEDIUM: 65536,
            ModelTier.LARGE: 131072,
        }[self]


@dataclass
class RoutingDecision:
    """Result of the routing decision process."""
    tier: ModelTier
    model_name: str
    classification: ClassificationResult
    routing_reason: str
    fallback_tier: Optional[ModelTier] = None
    override_applied: bool = False
    override_reason: Optional[str] = None
    estimated_cost: float = 0.0
    routing_time_ms: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for logging."""
        return {
            "tier": self.tier.value,
            "model_name": self.model_name,
            "classification": self.classification.to_dict(),
            "routing_reason": self.routing_reason,
            "fallback_tier": self.fallback_tier.value if self.fallback_tier else None,
            "override_applied": self.override_applied,
            "override_reason": self.override_reason,
            "estimated_cost": self.estimated_cost,
            "routing_time_ms": self.routing_time_ms,
            "metadata": self.metadata,
        }


@dataclass
class TierHealth:
    """Health status for a model tier."""
    tier: ModelTier
    is_healthy: bool = True
    last_error: Optional[datetime] = None
    error_count: int = 0
    latency_p99_ms: float = 0.0
    queue_depth: int = 0


class RoutingEngine:
    """
    Intelligent routing engine with failover and load balancing.

    Features:
    - Complexity-based tier mapping
    - User/request overrides
    - Health-aware failover
    - Cost optimization rules
    - Quality guardrails
    """

    # Complexity to tier mapping
    COMPLEXITY_TO_TIER: Dict[ComplexityLevel, ModelTier] = {
        ComplexityLevel.SIMPLE: ModelTier.SMALL,
        ComplexityLevel.MODERATE: ModelTier.MEDIUM,
        ComplexityLevel.COMPLEX: ModelTier.LARGE,
    }

    # Failover chain
    FAILOVER_CHAIN: Dict[ModelTier, List[ModelTier]] = {
        ModelTier.SMALL: [ModelTier.MEDIUM, ModelTier.LARGE],
        ModelTier.MEDIUM: [ModelTier.LARGE, ModelTier.SMALL],
        ModelTier.LARGE: [ModelTier.MEDIUM],  # No downgrade for complex
    }

    def __init__(
        self,
        confidence_threshold: float = 0.70,
        enable_quality_guardrails: bool = True,
        cost_optimization_mode: str = "balanced",  # aggressive, balanced, quality
        max_retries: int = 2,
    ):
        """
        Initialize the routing engine.

        Args:
            confidence_threshold: Minimum confidence for direct routing
            enable_quality_guardrails: Prevent inappropriate downgrades
            cost_optimization_mode: Cost vs quality tradeoff
            max_retries: Maximum failover attempts
        """
        self.confidence_threshold = confidence_threshold
        self.enable_quality_guardrails = enable_quality_guardrails
        self.cost_optimization_mode = cost_optimization_mode
        self.max_retries = max_retries

        # Track tier health
        self._tier_health: Dict[ModelTier, TierHealth] = {
            tier: TierHealth(tier=tier) for tier in ModelTier
        }

        # Override rules (can be loaded from config)
        self._user_overrides: Dict[str, ModelTier] = {}
        self._pattern_overrides: List[tuple] = []

    def route(
        self,
        classification: ClassificationResult,
        user_id: Optional[str] = None,
        force_tier: Optional[str] = None,
        estimated_tokens: int = 500,
    ) -> RoutingDecision:
        """
        Make a routing decision based on classification.

        Args:
            classification: Result from the classifier
            user_id: Optional user ID for user-specific routing
            force_tier: Force a specific tier (override)
            estimated_tokens: Estimated output tokens for cost calculation

        Returns:
            RoutingDecision with selected tier and metadata
        """
        start_time = datetime.now()

        # Check for forced tier override
        if force_tier:
            try:
                tier = ModelTier(force_tier.lower())
                return self._create_decision(
                    tier=tier,
                    classification=classification,
                    reason="Forced tier override",
                    override_applied=True,
                    override_reason=f"User requested tier: {force_tier}",
                    estimated_tokens=estimated_tokens,
                    start_time=start_time,
                )
            except ValueError:
                logger.warning(f"Invalid force_tier value: {force_tier}")

        # Check user-specific overrides
        if user_id and user_id in self._user_overrides:
            tier = self._user_overrides[user_id]
            return self._create_decision(
                tier=tier,
                classification=classification,
                reason="User-specific tier assignment",
                override_applied=True,
                override_reason=f"User {user_id} assigned to {tier.value}",
                estimated_tokens=estimated_tokens,
                start_time=start_time,
            )

        # Apply standard routing logic
        base_tier = self.COMPLEXITY_TO_TIER[classification.complexity]

        # Apply confidence-based adjustment
        if classification.confidence < self.confidence_threshold:
            adjusted_tier = self._adjust_for_low_confidence(base_tier, classification)
            if adjusted_tier != base_tier:
                return self._create_decision(
                    tier=adjusted_tier,
                    classification=classification,
                    reason=f"Upgraded due to low confidence ({classification.confidence:.2f})",
                    fallback_tier=base_tier,
                    estimated_tokens=estimated_tokens,
                    start_time=start_time,
                )

        # Apply quality guardrails
        if self.enable_quality_guardrails:
            guardrail_tier = self._apply_quality_guardrails(base_tier, classification)
            if guardrail_tier != base_tier:
                return self._create_decision(
                    tier=guardrail_tier,
                    classification=classification,
                    reason="Quality guardrail applied",
                    override_applied=True,
                    override_reason=f"Guardrail upgraded {base_tier.value} -> {guardrail_tier.value}",
                    estimated_tokens=estimated_tokens,
                    start_time=start_time,
                )

        # Apply cost optimization rules
        optimized_tier = self._apply_cost_optimization(base_tier, classification)

        # Check tier health and apply failover if needed
        final_tier = self._apply_health_check(optimized_tier)

        return self._create_decision(
            tier=final_tier,
            classification=classification,
            reason=f"Standard routing for {classification.complexity.value} task",
            fallback_tier=self._get_fallback(final_tier),
            estimated_tokens=estimated_tokens,
            start_time=start_time,
        )

    def _create_decision(
        self,
        tier: ModelTier,
        classification: ClassificationResult,
        reason: str,
        estimated_tokens: int,
        start_time: datetime,
        override_applied: bool = False,
        override_reason: Optional[str] = None,
        fallback_tier: Optional[ModelTier] = None,
    ) -> RoutingDecision:
        """Create a RoutingDecision with cost estimation."""
        # Estimate cost based on tier and tokens
        input_tokens = len(classification.features.get("word_count", 100)) * 1.3
        output_tokens = estimated_tokens

        estimated_cost = (
            (input_tokens / 1000) * tier.cost_per_1k_input +
            (output_tokens / 1000) * tier.cost_per_1k_output
        )

        routing_time = (datetime.now() - start_time).total_seconds() * 1000

        return RoutingDecision(
            tier=tier,
            model_name=tier.model_name,
            classification=classification,
            routing_reason=reason,
            fallback_tier=fallback_tier,
            override_applied=override_applied,
            override_reason=override_reason,
            estimated_cost=estimated_cost,
            routing_time_ms=routing_time,
            metadata={
                "input_tokens_estimate": input_tokens,
                "output_tokens_estimate": output_tokens,
                "optimization_mode": self.cost_optimization_mode,
            },
        )

    def _adjust_for_low_confidence(
        self,
        base_tier: ModelTier,
        classification: ClassificationResult,
    ) -> ModelTier:
        """Upgrade tier when classification confidence is low."""
        if classification.confidence < 0.5:
            # Very low confidence: go to large
            return ModelTier.LARGE
        elif classification.confidence < self.confidence_threshold:
            # Low confidence: upgrade one tier
            if base_tier == ModelTier.SMALL:
                return ModelTier.MEDIUM
            elif base_tier == ModelTier.MEDIUM:
                return ModelTier.LARGE
        return base_tier

    def _apply_quality_guardrails(
        self,
        base_tier: ModelTier,
        classification: ClassificationResult,
    ) -> ModelTier:
        """Apply quality guardrails to prevent inappropriate downgrades."""
        features = classification.features

        # Never use small tier for code-related tasks
        if features.get("has_code_markers") and base_tier == ModelTier.SMALL:
            return ModelTier.MEDIUM

        # Upgrade for long, complex prompts
        word_count = features.get("word_count", 0)
        if word_count > 200 and base_tier == ModelTier.SMALL:
            return ModelTier.MEDIUM

        # Upgrade for technical content
        if features.get("contains_technical") and base_tier == ModelTier.SMALL:
            return ModelTier.MEDIUM

        return base_tier

    def _apply_cost_optimization(
        self,
        base_tier: ModelTier,
        classification: ClassificationResult,
    ) -> ModelTier:
        """Apply cost optimization based on mode."""
        if self.cost_optimization_mode == "aggressive":
            # Try to downgrade when possible
            if (
                base_tier == ModelTier.MEDIUM and
                classification.confidence > 0.9 and
                classification.features.get("word_count", 0) < 30
            ):
                return ModelTier.SMALL

        elif self.cost_optimization_mode == "quality":
            # Prefer upgrades for borderline cases
            if (
                base_tier == ModelTier.SMALL and
                classification.confidence < 0.85
            ):
                return ModelTier.MEDIUM

        return base_tier

    def _apply_health_check(self, tier: ModelTier) -> ModelTier:
        """Check tier health and failover if unhealthy."""
        health = self._tier_health[tier]

        if not health.is_healthy:
            # Try failover chain
            for fallback in self.FAILOVER_CHAIN.get(tier, []):
                if self._tier_health[fallback].is_healthy:
                    logger.warning(f"Tier {tier.value} unhealthy, failing over to {fallback.value}")
                    return fallback

            # All tiers unhealthy, return original
            logger.error("All tiers unhealthy, proceeding with original")

        return tier

    def _get_fallback(self, tier: ModelTier) -> Optional[ModelTier]:
        """Get the first healthy fallback tier."""
        chain = self.FAILOVER_CHAIN.get(tier, [])
        for fallback in chain:
            if self._tier_health[fallback].is_healthy:
                return fallback
        return None

    def mark_tier_unhealthy(self, tier: ModelTier, error: Optional[str] = None) -> None:
        """Mark a tier as unhealthy after an error."""
        health = self._tier_health[tier]
        health.is_healthy = False
        health.last_error = datetime.now()
        health.error_count += 1
        logger.warning(f"Marked tier {tier.value} as unhealthy: {error}")

    def mark_tier_healthy(self, tier: ModelTier) -> None:
        """Mark a tier as healthy after recovery."""
        health = self._tier_health[tier]
        health.is_healthy = True
        health.error_count = 0
        logger.info(f"Marked tier {tier.value} as healthy")

    def update_tier_latency(self, tier: ModelTier, latency_ms: float) -> None:
        """Update P99 latency tracking for a tier."""
        self._tier_health[tier].latency_p99_ms = latency_ms

    def set_user_override(self, user_id: str, tier: ModelTier) -> None:
        """Set a user-specific tier override."""
        self._user_overrides[user_id] = tier

    def remove_user_override(self, user_id: str) -> None:
        """Remove a user-specific tier override."""
        self._user_overrides.pop(user_id, None)

    def get_tier_stats(self) -> Dict[str, Any]:
        """Get current tier health statistics."""
        return {
            tier.value: {
                "healthy": health.is_healthy,
                "error_count": health.error_count,
                "latency_p99_ms": health.latency_p99_ms,
                "queue_depth": health.queue_depth,
            }
            for tier, health in self._tier_health.items()
        }
