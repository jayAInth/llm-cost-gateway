"""
Unit tests for the routing decision engine.
"""

import pytest
from src.router.classifier import ComplexityLevel, ClassificationResult
from src.router.decision_engine import RoutingEngine, RoutingDecision, ModelTier


class TestRoutingEngine:
    """Tests for RoutingEngine."""

    def test_route_simple_to_small(self, routing_engine: RoutingEngine):
        """Test that simple prompts route to small tier."""
        classification = ClassificationResult(
            complexity=ComplexityLevel.SIMPLE,
            confidence=0.95,
            method="rule",
            prompt_hash="test123",
            features={"word_count": 5},
        )

        decision = routing_engine.route(classification)

        assert decision.tier == ModelTier.SMALL
        assert decision.classification == classification

    def test_route_moderate_to_medium(self, routing_engine: RoutingEngine):
        """Test that moderate prompts route to medium tier."""
        classification = ClassificationResult(
            complexity=ComplexityLevel.MODERATE,
            confidence=0.85,
            method="llm",
            prompt_hash="test456",
            features={"word_count": 50},
        )

        decision = routing_engine.route(classification)

        assert decision.tier == ModelTier.MEDIUM

    def test_route_complex_to_large(self, routing_engine: RoutingEngine):
        """Test that complex prompts route to large tier."""
        classification = ClassificationResult(
            complexity=ComplexityLevel.COMPLEX,
            confidence=0.90,
            method="llm",
            prompt_hash="test789",
            features={"word_count": 100, "has_code_markers": True},
        )

        decision = routing_engine.route(classification)

        assert decision.tier == ModelTier.LARGE

    def test_force_tier_override(self, routing_engine: RoutingEngine):
        """Test that force_tier overrides classification."""
        classification = ClassificationResult(
            complexity=ComplexityLevel.SIMPLE,
            confidence=0.95,
            method="rule",
            prompt_hash="test",
            features={},
        )

        decision = routing_engine.route(classification, force_tier="large")

        assert decision.tier == ModelTier.LARGE
        assert decision.override_applied == True

    def test_low_confidence_upgrade(self, routing_engine: RoutingEngine):
        """Test that low confidence upgrades tier."""
        classification = ClassificationResult(
            complexity=ComplexityLevel.SIMPLE,
            confidence=0.50,  # Very low confidence
            method="llm",
            prompt_hash="test",
            features={},
        )

        decision = routing_engine.route(classification)

        # Should upgrade due to low confidence
        assert decision.tier in [ModelTier.MEDIUM, ModelTier.LARGE]

    def test_quality_guardrail_code(self, routing_engine: RoutingEngine):
        """Test quality guardrail for code content."""
        classification = ClassificationResult(
            complexity=ComplexityLevel.SIMPLE,
            confidence=0.85,
            method="llm",
            prompt_hash="test",
            features={"has_code_markers": True},
        )

        decision = routing_engine.route(classification)

        # Should upgrade due to code markers
        assert decision.tier != ModelTier.SMALL

    def test_quality_guardrail_long_prompt(self, routing_engine: RoutingEngine):
        """Test quality guardrail for long prompts."""
        classification = ClassificationResult(
            complexity=ComplexityLevel.SIMPLE,
            confidence=0.85,
            method="llm",
            prompt_hash="test",
            features={"word_count": 250},
        )

        decision = routing_engine.route(classification)

        # Should upgrade due to length
        assert decision.tier != ModelTier.SMALL

    def test_user_override(self, routing_engine: RoutingEngine):
        """Test user-specific tier override."""
        # Set override
        routing_engine.set_user_override("user123", ModelTier.LARGE)

        classification = ClassificationResult(
            complexity=ComplexityLevel.SIMPLE,
            confidence=0.95,
            method="rule",
            prompt_hash="test",
            features={},
        )

        decision = routing_engine.route(classification, user_id="user123")

        assert decision.tier == ModelTier.LARGE
        assert decision.override_applied == True

        # Remove override
        routing_engine.remove_user_override("user123")

        decision2 = routing_engine.route(classification, user_id="user123")
        assert decision2.tier == ModelTier.SMALL

    def test_tier_health_tracking(self, routing_engine: RoutingEngine):
        """Test tier health status tracking."""
        # Mark tier unhealthy
        routing_engine.mark_tier_unhealthy(ModelTier.SMALL, "Test error")

        stats = routing_engine.get_tier_stats()
        assert stats["small"]["healthy"] == False
        assert stats["small"]["error_count"] == 1

        # Mark healthy again
        routing_engine.mark_tier_healthy(ModelTier.SMALL)

        stats = routing_engine.get_tier_stats()
        assert stats["small"]["healthy"] == True

    def test_routing_time_tracked(self, routing_engine: RoutingEngine):
        """Test that routing time is tracked in decision."""
        classification = ClassificationResult(
            complexity=ComplexityLevel.SIMPLE,
            confidence=0.95,
            method="rule",
            prompt_hash="test",
            features={},
        )

        decision = routing_engine.route(classification)

        assert decision.routing_time_ms >= 0

    def test_estimated_cost_calculation(self, routing_engine: RoutingEngine):
        """Test cost estimation in routing decision."""
        classification = ClassificationResult(
            complexity=ComplexityLevel.MODERATE,
            confidence=0.85,
            method="llm",
            prompt_hash="test",
            features={"word_count": 100},
        )

        decision = routing_engine.route(classification, estimated_tokens=500)

        assert decision.estimated_cost >= 0

    def test_fallback_tier_assignment(self, routing_engine: RoutingEngine):
        """Test that fallback tier is assigned."""
        classification = ClassificationResult(
            complexity=ComplexityLevel.SMALL,
            confidence=0.85,
            method="llm",
            prompt_hash="test",
            features={},
        )

        decision = routing_engine.route(classification)

        # Small tier should have medium as fallback
        assert decision.fallback_tier is not None


class TestModelTier:
    """Tests for ModelTier enum."""

    def test_model_names(self):
        """Test model name mapping."""
        assert "8B" in ModelTier.SMALL.model_name or "scout" in ModelTier.SMALL.model_name.lower()
        assert "70B" in ModelTier.LARGE.model_name or "maverick" in ModelTier.LARGE.model_name.lower()

    def test_cost_ordering(self):
        """Test that costs are ordered correctly."""
        assert ModelTier.SMALL.cost_per_1k_input < ModelTier.MEDIUM.cost_per_1k_input
        assert ModelTier.MEDIUM.cost_per_1k_input < ModelTier.LARGE.cost_per_1k_input

    def test_context_length(self):
        """Test context length values."""
        assert ModelTier.SMALL.max_context_length > 0
        assert ModelTier.LARGE.max_context_length >= ModelTier.SMALL.max_context_length
