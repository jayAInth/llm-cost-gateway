"""
Unit tests for the prompt classifier.
"""

import pytest
from src.router.classifier import (
    PromptClassifier,
    ComplexityLevel,
    ClassificationResult,
)


class TestPromptClassifier:
    """Tests for PromptClassifier."""

    @pytest.mark.asyncio
    async def test_classify_simple_greeting(self, classifier: PromptClassifier):
        """Test classification of simple greetings."""
        result = await classifier.classify("Hello!")

        assert result.complexity == ComplexityLevel.SIMPLE
        assert result.confidence >= 0.7
        assert result.method == "rule"

    @pytest.mark.asyncio
    async def test_classify_simple_yes_no(self, classifier: PromptClassifier):
        """Test classification of yes/no responses."""
        for prompt in ["yes", "no", "Yes", "No", "YES"]:
            result = await classifier.classify(prompt)
            assert result.complexity == ComplexityLevel.SIMPLE

    @pytest.mark.asyncio
    async def test_classify_complex_code(self, classifier: PromptClassifier):
        """Test classification of code-related prompts."""
        prompt = "Write a Python function to implement quicksort algorithm"
        result = await classifier.classify(prompt)

        assert result.complexity == ComplexityLevel.COMPLEX
        assert result.confidence >= 0.7

    @pytest.mark.asyncio
    async def test_classify_complex_with_code_block(self, classifier: PromptClassifier):
        """Test classification of prompts with code blocks."""
        prompt = "```python\ndef sort(arr):\n    pass\n```\nImplement this"
        result = await classifier.classify(prompt)

        assert result.complexity == ComplexityLevel.COMPLEX
        assert result.features.get("has_code_markers") == True

    @pytest.mark.asyncio
    async def test_classify_moderate(self, classifier: PromptClassifier):
        """Test classification of moderate complexity prompts."""
        prompt = "Summarize the main points of this article about renewable energy"
        result = await classifier.classify(prompt)

        # Should be moderate (not simple, not complex)
        assert result.complexity in [ComplexityLevel.MODERATE, ComplexityLevel.COMPLEX]

    @pytest.mark.asyncio
    async def test_feature_extraction(self, classifier: PromptClassifier):
        """Test feature extraction from prompts."""
        prompt = "This is a test prompt with multiple words and a question mark?"
        result = await classifier.classify(prompt)

        assert "word_count" in result.features
        assert "char_count" in result.features
        assert result.features["word_count"] > 0
        assert result.features["has_question_marks"] >= 1

    @pytest.mark.asyncio
    async def test_german_detection(self, classifier: PromptClassifier):
        """Test German language detection in features."""
        prompt = "Kannst du mir bei der Programmierung helfen?"
        result = await classifier.classify(prompt, language="de")

        assert result.features.get("contains_german") == True

    @pytest.mark.asyncio
    async def test_caching(self, classifier: PromptClassifier):
        """Test that classification results are cached."""
        prompt = "Test caching behavior"

        # First call
        result1 = await classifier.classify(prompt)
        # Second call should be cached
        result2 = await classifier.classify(prompt)

        assert result1.prompt_hash == result2.prompt_hash

    @pytest.mark.asyncio
    async def test_batch_classify(self, classifier: PromptClassifier, sample_prompts: dict):
        """Test batch classification."""
        prompts = sample_prompts["simple"][:3]
        results = await classifier.batch_classify(prompts)

        assert len(results) == 3
        for result in results:
            assert isinstance(result, ClassificationResult)

    @pytest.mark.asyncio
    async def test_classification_time_tracking(self, classifier: PromptClassifier):
        """Test that classification time is tracked."""
        result = await classifier.classify("Hello world")

        assert result.classification_time_ms >= 0
        assert result.classification_time_ms < 1000  # Should be fast

    @pytest.mark.asyncio
    async def test_prompt_hash_consistency(self, classifier: PromptClassifier):
        """Test that prompt hashes are consistent."""
        prompt = "Test prompt"

        result1 = await classifier.classify(prompt)
        result2 = await classifier.classify(prompt)

        assert result1.prompt_hash == result2.prompt_hash

    @pytest.mark.asyncio
    async def test_prompt_hash_case_insensitive(self, classifier: PromptClassifier):
        """Test that prompt hashes are case-insensitive."""
        result1 = await classifier.classify("Hello World")
        result2 = await classifier.classify("hello world")

        # Hashes should be the same due to normalization
        assert result1.prompt_hash == result2.prompt_hash


class TestComplexityLevel:
    """Tests for ComplexityLevel enum."""

    def test_tier_mapping(self):
        """Test complexity to tier mapping."""
        assert ComplexityLevel.SIMPLE.tier == "small"
        assert ComplexityLevel.MODERATE.tier == "medium"
        assert ComplexityLevel.COMPLEX.tier == "large"

    def test_cost_mapping(self):
        """Test complexity to cost mapping."""
        assert ComplexityLevel.SIMPLE.cost_per_1k_tokens < ComplexityLevel.MODERATE.cost_per_1k_tokens
        assert ComplexityLevel.MODERATE.cost_per_1k_tokens < ComplexityLevel.COMPLEX.cost_per_1k_tokens
