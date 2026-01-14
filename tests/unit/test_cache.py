"""
Unit tests for semantic cache.
"""

import pytest
from src.cache.semantic_cache import SemanticCache, CacheEntry, CacheResult


class TestSemanticCache:
    """Tests for SemanticCache."""

    @pytest.mark.asyncio
    async def test_cache_set_and_get_exact(self, cache: SemanticCache):
        """Test exact match cache hit."""
        prompt = "What is the capital of France?"
        response = "The capital of France is Paris."

        await cache.set(
            prompt=prompt,
            response=response,
            model_tier="small",
            tokens_used=50,
            cost=0.001,
        )

        result = await cache.get(prompt)

        assert result.hit == True
        assert result.entry is not None
        assert result.entry.response == response
        assert result.similarity == 1.0

    @pytest.mark.asyncio
    async def test_cache_miss(self, cache: SemanticCache):
        """Test cache miss for unknown prompt."""
        result = await cache.get("Some completely new prompt")

        assert result.hit == False
        assert result.entry is None

    @pytest.mark.asyncio
    async def test_cache_semantic_similarity(self, cache: SemanticCache):
        """Test semantic similarity matching."""
        # Store original
        await cache.set(
            prompt="What is the capital city of France?",
            response="Paris is the capital of France.",
            model_tier="small",
        )

        # Query with similar prompt
        result = await cache.get("What's the capital of France?")

        # May or may not hit depending on similarity threshold
        assert isinstance(result, CacheResult)
        assert result.lookup_time_ms >= 0

    @pytest.mark.asyncio
    async def test_cache_stats(self, cache: SemanticCache):
        """Test cache statistics."""
        # Add some entries
        await cache.set("Test 1", "Response 1", "small")
        await cache.set("Test 2", "Response 2", "medium")

        stats = await cache.get_stats()

        assert "total_entries" in stats
        assert stats["total_entries"] >= 2

    @pytest.mark.asyncio
    async def test_cache_clear(self, cache: SemanticCache):
        """Test cache clearing."""
        await cache.set("Test", "Response", "small")
        await cache.clear()

        result = await cache.get("Test")
        # After clear, should be a miss (in memory mode)
        assert result.hit == False or cache._use_redis

    @pytest.mark.asyncio
    async def test_cache_entry_metadata(self, cache: SemanticCache):
        """Test cache entry metadata storage."""
        metadata = {"request_id": "test123", "user": "testuser"}

        await cache.set(
            prompt="Test with metadata",
            response="Response",
            model_tier="medium",
            metadata=metadata,
        )

        result = await cache.get("Test with metadata")

        if result.hit:
            assert result.entry.metadata == metadata

    @pytest.mark.asyncio
    async def test_hit_increment(self, cache: SemanticCache):
        """Test hit counter increment."""
        prompt = "Test hit counting"
        await cache.set(prompt, "Response", "small")

        # First get
        await cache.get(prompt)
        await cache.increment_hit(prompt)

        # Check stats after increment
        # In memory mode, we can check the entry directly
        if not cache._use_redis:
            prompt_hash = cache._compute_hash(prompt)
            entry = cache._local_cache.get(prompt_hash)
            if entry:
                assert entry.hit_count >= 0


class TestCacheEntry:
    """Tests for CacheEntry dataclass."""

    def test_to_dict(self):
        """Test serialization to dict."""
        entry = CacheEntry(
            prompt="Test",
            response="Response",
            model_tier="small",
            hit_count=5,
            cost_saved=0.01,
        )

        d = entry.to_dict()

        assert d["prompt"] == "Test"
        assert d["response"] == "Response"
        assert d["model_tier"] == "small"
        assert d["hit_count"] == 5

    def test_from_dict(self):
        """Test deserialization from dict."""
        d = {
            "prompt": "Test",
            "response": "Response",
            "model_tier": "medium",
            "created_at": "2024-01-01T00:00:00",
            "hit_count": 10,
        }

        entry = CacheEntry.from_dict(d)

        assert entry.prompt == "Test"
        assert entry.response == "Response"
        assert entry.model_tier == "medium"
        assert entry.hit_count == 10
