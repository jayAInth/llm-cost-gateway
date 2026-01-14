"""
Semantic Cache using Redis for intelligent response caching.

This module provides semantic similarity-based caching to avoid
redundant LLM calls for similar prompts, significantly reducing costs.
"""

import asyncio
import json
import logging
import hashlib
from typing import Optional, Dict, Any, List
from dataclasses import dataclass, field
from datetime import datetime, timedelta
import numpy as np

from .embeddings import EmbeddingGenerator, EmbeddingConfig

logger = logging.getLogger(__name__)


@dataclass
class CacheConfig:
    """Configuration for semantic cache."""
    redis_url: str = "redis://localhost:6379"
    similarity_threshold: float = 0.92  # Minimum similarity for cache hit
    ttl_seconds: int = 3600  # 1 hour default TTL
    max_entries: int = 100000
    embedding_config: Optional[EmbeddingConfig] = None
    index_name: str = "prompt_cache"
    key_prefix: str = "cache:"


@dataclass
class CacheEntry:
    """A cached prompt-response pair."""
    prompt: str
    response: str
    model_tier: str
    embedding: Optional[List[float]] = None
    created_at: datetime = field(default_factory=datetime.now)
    hit_count: int = 0
    tokens_saved: int = 0
    cost_saved: float = 0.0
    metadata: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Serialize to dictionary."""
        return {
            "prompt": self.prompt,
            "response": self.response,
            "model_tier": self.model_tier,
            "embedding": self.embedding,
            "created_at": self.created_at.isoformat(),
            "hit_count": self.hit_count,
            "tokens_saved": self.tokens_saved,
            "cost_saved": self.cost_saved,
            "metadata": self.metadata,
        }

    @classmethod
    def from_dict(cls, data: Dict[str, Any]) -> "CacheEntry":
        """Deserialize from dictionary."""
        created_at = data.get("created_at")
        if isinstance(created_at, str):
            created_at = datetime.fromisoformat(created_at)
        elif created_at is None:
            created_at = datetime.now()

        return cls(
            prompt=data["prompt"],
            response=data["response"],
            model_tier=data.get("model_tier", "unknown"),
            embedding=data.get("embedding"),
            created_at=created_at,
            hit_count=data.get("hit_count", 0),
            tokens_saved=data.get("tokens_saved", 0),
            cost_saved=data.get("cost_saved", 0.0),
            metadata=data.get("metadata", {}),
        )


@dataclass
class CacheResult:
    """Result of a cache lookup."""
    hit: bool
    entry: Optional[CacheEntry] = None
    similarity: float = 0.0
    lookup_time_ms: float = 0.0


class SemanticCache:
    """
    Redis-based semantic cache with embedding similarity matching.

    Features:
    - Semantic similarity matching using embeddings
    - Configurable similarity threshold
    - TTL-based expiration
    - Hit tracking and statistics
    - Cost savings calculation
    """

    def __init__(self, config: Optional[CacheConfig] = None):
        """
        Initialize semantic cache.

        Args:
            config: Cache configuration
        """
        self.config = config or CacheConfig()
        self._redis = None
        self._embedding_gen = EmbeddingGenerator.get_instance(
            self.config.embedding_config
        )
        self._local_cache: Dict[str, CacheEntry] = {}  # In-memory fallback
        self._use_redis = True

    async def connect(self) -> None:
        """Connect to Redis."""
        try:
            import redis.asyncio as redis
            self._redis = redis.from_url(
                self.config.redis_url,
                encoding="utf-8",
                decode_responses=True,
            )
            await self._redis.ping()
            logger.info(f"Connected to Redis at {self.config.redis_url}")

            # Try to create search index for vector similarity
            await self._ensure_index()

        except ImportError:
            logger.warning("redis package not installed, using in-memory cache")
            self._use_redis = False
        except Exception as e:
            logger.warning(f"Redis connection failed: {e}, using in-memory cache")
            self._use_redis = False

    async def _ensure_index(self) -> None:
        """Ensure Redis vector search index exists."""
        try:
            # Check if RediSearch is available
            info = await self._redis.execute_command("MODULE", "LIST")
            has_search = any("search" in str(m).lower() for m in info)

            if not has_search:
                logger.info("RediSearch not available, using hash-based lookup")
                return

            # Create vector index
            dimension = self._embedding_gen.get_dimension()
            try:
                await self._redis.execute_command(
                    "FT.CREATE", self.config.index_name,
                    "ON", "HASH",
                    "PREFIX", "1", self.config.key_prefix,
                    "SCHEMA",
                    "embedding", "VECTOR", "FLAT", "6",
                    "TYPE", "FLOAT32",
                    "DIM", str(dimension),
                    "DISTANCE_METRIC", "COSINE",
                    "prompt", "TEXT",
                    "model_tier", "TAG",
                )
                logger.info(f"Created search index: {self.config.index_name}")
            except Exception as e:
                if "Index already exists" in str(e):
                    logger.debug("Search index already exists")
                else:
                    logger.warning(f"Failed to create search index: {e}")

        except Exception as e:
            logger.debug(f"Index check failed: {e}")

    async def close(self) -> None:
        """Close Redis connection."""
        if self._redis:
            await self._redis.close()
        await self._embedding_gen.close()

    def _compute_hash(self, prompt: str) -> str:
        """Compute hash key for a prompt."""
        normalized = prompt.strip().lower()
        return hashlib.sha256(normalized.encode()).hexdigest()[:32]

    async def get(self, prompt: str) -> CacheResult:
        """
        Look up a prompt in the cache.

        Args:
            prompt: The prompt to look up

        Returns:
            CacheResult with hit status and entry if found
        """
        start_time = datetime.now()

        # Generate embedding for query
        query_embedding = await self._embedding_gen.generate_single(prompt)

        if self._use_redis and self._redis:
            result = await self._redis_lookup(prompt, query_embedding)
        else:
            result = await self._memory_lookup(prompt, query_embedding)

        result.lookup_time_ms = (datetime.now() - start_time).total_seconds() * 1000
        return result

    async def _redis_lookup(
        self,
        prompt: str,
        query_embedding: np.ndarray,
    ) -> CacheResult:
        """Look up in Redis cache."""
        try:
            # First try exact hash match
            prompt_hash = self._compute_hash(prompt)
            key = f"{self.config.key_prefix}{prompt_hash}"

            data = await self._redis.hgetall(key)
            if data:
                entry = CacheEntry.from_dict(json.loads(data.get("data", "{}")))
                return CacheResult(hit=True, entry=entry, similarity=1.0)

            # Try vector similarity search if RediSearch is available
            try:
                query_bytes = query_embedding.astype(np.float32).tobytes()
                results = await self._redis.execute_command(
                    "FT.SEARCH", self.config.index_name,
                    f"*=>[KNN 5 @embedding $vec AS score]",
                    "PARAMS", "2", "vec", query_bytes,
                    "SORTBY", "score",
                    "LIMIT", "0", "5",
                    "RETURN", "2", "data", "score",
                    "DIALECT", "2",
                )

                if results and len(results) > 1:
                    # Parse results
                    for i in range(1, len(results), 2):
                        if i + 1 < len(results):
                            doc = results[i + 1]
                            if isinstance(doc, list):
                                doc_dict = dict(zip(doc[::2], doc[1::2]))
                                score = 1 - float(doc_dict.get("score", 1))
                                if score >= self.config.similarity_threshold:
                                    entry = CacheEntry.from_dict(
                                        json.loads(doc_dict.get("data", "{}"))
                                    )
                                    return CacheResult(
                                        hit=True,
                                        entry=entry,
                                        similarity=score,
                                    )

            except Exception as e:
                logger.debug(f"Vector search failed: {e}")

            return CacheResult(hit=False)

        except Exception as e:
            logger.error(f"Redis lookup error: {e}")
            return CacheResult(hit=False)

    async def _memory_lookup(
        self,
        prompt: str,
        query_embedding: np.ndarray,
    ) -> CacheResult:
        """Look up in in-memory cache."""
        # Exact match first
        prompt_hash = self._compute_hash(prompt)
        if prompt_hash in self._local_cache:
            entry = self._local_cache[prompt_hash]
            return CacheResult(hit=True, entry=entry, similarity=1.0)

        # Semantic similarity search
        best_match = None
        best_similarity = 0.0

        for entry in self._local_cache.values():
            if entry.embedding:
                entry_emb = np.array(entry.embedding)
                similarity = self._embedding_gen.cosine_similarity(
                    query_embedding, entry_emb
                )
                if similarity > best_similarity:
                    best_similarity = similarity
                    best_match = entry

        if best_match and best_similarity >= self.config.similarity_threshold:
            return CacheResult(
                hit=True,
                entry=best_match,
                similarity=best_similarity,
            )

        return CacheResult(hit=False)

    async def set(
        self,
        prompt: str,
        response: str,
        model_tier: str,
        tokens_used: int = 0,
        cost: float = 0.0,
        metadata: Optional[Dict[str, Any]] = None,
    ) -> None:
        """
        Store a prompt-response pair in the cache.

        Args:
            prompt: The input prompt
            response: The model response
            model_tier: Which model tier generated this
            tokens_used: Tokens used for this response
            cost: Cost of this response
            metadata: Additional metadata
        """
        # Generate embedding
        embedding = await self._embedding_gen.generate_single(prompt)

        entry = CacheEntry(
            prompt=prompt,
            response=response,
            model_tier=model_tier,
            embedding=embedding.tolist(),
            tokens_saved=tokens_used,
            cost_saved=cost,
            metadata=metadata or {},
        )

        if self._use_redis and self._redis:
            await self._redis_set(entry)
        else:
            await self._memory_set(entry)

    async def _redis_set(self, entry: CacheEntry) -> None:
        """Store in Redis."""
        try:
            prompt_hash = self._compute_hash(entry.prompt)
            key = f"{self.config.key_prefix}{prompt_hash}"

            # Prepare data
            embedding_bytes = np.array(entry.embedding, dtype=np.float32).tobytes()

            await self._redis.hset(
                key,
                mapping={
                    "data": json.dumps(entry.to_dict()),
                    "embedding": embedding_bytes,
                    "prompt": entry.prompt[:500],
                    "model_tier": entry.model_tier,
                },
            )

            await self._redis.expire(key, self.config.ttl_seconds)
            logger.debug(f"Cached response for prompt hash: {prompt_hash}")

        except Exception as e:
            logger.error(f"Redis set error: {e}")

    async def _memory_set(self, entry: CacheEntry) -> None:
        """Store in memory."""
        prompt_hash = self._compute_hash(entry.prompt)

        # Enforce max entries
        if len(self._local_cache) >= self.config.max_entries:
            # Remove oldest entries
            sorted_entries = sorted(
                self._local_cache.items(),
                key=lambda x: x[1].created_at,
            )
            for key, _ in sorted_entries[:len(self._local_cache) // 10]:
                del self._local_cache[key]

        self._local_cache[prompt_hash] = entry

    async def increment_hit(self, prompt: str) -> None:
        """Increment hit counter for a cached entry."""
        prompt_hash = self._compute_hash(prompt)

        if self._use_redis and self._redis:
            key = f"{self.config.key_prefix}{prompt_hash}"
            try:
                data = await self._redis.hget(key, "data")
                if data:
                    entry_dict = json.loads(data)
                    entry_dict["hit_count"] = entry_dict.get("hit_count", 0) + 1
                    await self._redis.hset(key, "data", json.dumps(entry_dict))
            except Exception as e:
                logger.debug(f"Failed to increment hit: {e}")
        else:
            if prompt_hash in self._local_cache:
                self._local_cache[prompt_hash].hit_count += 1

    async def get_stats(self) -> Dict[str, Any]:
        """Get cache statistics."""
        if self._use_redis and self._redis:
            try:
                keys = await self._redis.keys(f"{self.config.key_prefix}*")
                total_entries = len(keys)

                # Sample some entries for stats
                sample_size = min(100, total_entries)
                total_hits = 0
                total_savings = 0.0

                if keys:
                    import random
                    sample_keys = random.sample(keys, sample_size) if len(keys) > sample_size else keys
                    for key in sample_keys:
                        data = await self._redis.hget(key, "data")
                        if data:
                            entry = json.loads(data)
                            total_hits += entry.get("hit_count", 0)
                            total_savings += entry.get("cost_saved", 0) * entry.get("hit_count", 0)

                # Extrapolate
                if sample_size > 0:
                    multiplier = total_entries / sample_size
                    total_hits = int(total_hits * multiplier)
                    total_savings *= multiplier

                return {
                    "backend": "redis",
                    "total_entries": total_entries,
                    "estimated_hits": total_hits,
                    "estimated_cost_saved": round(total_savings, 2),
                    "similarity_threshold": self.config.similarity_threshold,
                }

            except Exception as e:
                logger.error(f"Failed to get Redis stats: {e}")
                return {"error": str(e)}
        else:
            total_hits = sum(e.hit_count for e in self._local_cache.values())
            total_savings = sum(
                e.cost_saved * e.hit_count
                for e in self._local_cache.values()
            )
            return {
                "backend": "memory",
                "total_entries": len(self._local_cache),
                "total_hits": total_hits,
                "total_cost_saved": round(total_savings, 2),
                "similarity_threshold": self.config.similarity_threshold,
            }

    async def clear(self) -> None:
        """Clear all cache entries."""
        if self._use_redis and self._redis:
            keys = await self._redis.keys(f"{self.config.key_prefix}*")
            if keys:
                await self._redis.delete(*keys)
        else:
            self._local_cache.clear()

        logger.info("Cache cleared")
