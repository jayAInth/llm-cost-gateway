"""
Embedding generation for semantic similarity.

This module provides embedding generation using sentence-transformers
for semantic caching and similarity matching.
"""

import asyncio
import logging
from typing import List, Optional, Union
from dataclasses import dataclass
import numpy as np
from concurrent.futures import ThreadPoolExecutor

logger = logging.getLogger(__name__)


@dataclass
class EmbeddingConfig:
    """Configuration for embedding generation."""
    model_name: str = "all-MiniLM-L6-v2"
    dimension: int = 384
    max_seq_length: int = 256
    batch_size: int = 32
    normalize: bool = True
    device: str = "cpu"  # cpu, cuda, mps


class EmbeddingGenerator:
    """
    Async embedding generator using sentence-transformers.

    Features:
    - Batched embedding generation
    - Async-friendly with thread pool
    - Normalized embeddings for cosine similarity
    - Caching of model loading
    """

    _instance: Optional["EmbeddingGenerator"] = None
    _model = None

    def __init__(self, config: Optional[EmbeddingConfig] = None):
        """
        Initialize embedding generator.

        Args:
            config: Embedding configuration
        """
        self.config = config or EmbeddingConfig()
        self._executor = ThreadPoolExecutor(max_workers=4)
        self._lock = asyncio.Lock()

    @classmethod
    def get_instance(cls, config: Optional[EmbeddingConfig] = None) -> "EmbeddingGenerator":
        """Get singleton instance."""
        if cls._instance is None:
            cls._instance = cls(config)
        return cls._instance

    def _load_model(self):
        """Load the sentence transformer model."""
        if EmbeddingGenerator._model is None:
            try:
                from sentence_transformers import SentenceTransformer
                EmbeddingGenerator._model = SentenceTransformer(
                    self.config.model_name,
                    device=self.config.device,
                )
                EmbeddingGenerator._model.max_seq_length = self.config.max_seq_length
                logger.info(f"Loaded embedding model: {self.config.model_name}")
            except ImportError:
                logger.warning(
                    "sentence-transformers not installed. "
                    "Using fallback hash-based embeddings."
                )
                EmbeddingGenerator._model = "fallback"
        return EmbeddingGenerator._model

    def _generate_sync(self, texts: List[str]) -> np.ndarray:
        """Synchronous embedding generation."""
        model = self._load_model()

        if model == "fallback":
            # Fallback: hash-based pseudo-embeddings
            return self._fallback_embeddings(texts)

        embeddings = model.encode(
            texts,
            batch_size=self.config.batch_size,
            normalize_embeddings=self.config.normalize,
            show_progress_bar=False,
        )

        return np.array(embeddings)

    def _fallback_embeddings(self, texts: List[str]) -> np.ndarray:
        """Generate fallback hash-based embeddings."""
        import hashlib

        embeddings = []
        for text in texts:
            # Create deterministic pseudo-random embedding from hash
            hash_bytes = hashlib.sha256(text.encode()).digest()
            # Repeat hash to fill dimension
            full_bytes = (hash_bytes * (self.config.dimension // 32 + 1))[:self.config.dimension * 4]
            # Convert to floats
            embedding = np.frombuffer(full_bytes, dtype=np.float32)[:self.config.dimension]
            # Normalize
            if self.config.normalize:
                norm = np.linalg.norm(embedding)
                if norm > 0:
                    embedding = embedding / norm
            embeddings.append(embedding)

        return np.array(embeddings)

    async def generate(self, text: Union[str, List[str]]) -> np.ndarray:
        """
        Generate embeddings asynchronously.

        Args:
            text: Single text or list of texts

        Returns:
            Numpy array of embeddings (n_texts, dimension)
        """
        if isinstance(text, str):
            texts = [text]
        else:
            texts = text

        loop = asyncio.get_event_loop()
        embeddings = await loop.run_in_executor(
            self._executor,
            self._generate_sync,
            texts,
        )

        return embeddings

    async def generate_single(self, text: str) -> np.ndarray:
        """
        Generate embedding for a single text.

        Args:
            text: Input text

        Returns:
            1D numpy array of embedding
        """
        embeddings = await self.generate(text)
        return embeddings[0]

    def cosine_similarity(
        self,
        embedding1: np.ndarray,
        embedding2: np.ndarray,
    ) -> float:
        """
        Compute cosine similarity between two embeddings.

        Args:
            embedding1: First embedding
            embedding2: Second embedding

        Returns:
            Cosine similarity score (0-1 for normalized embeddings)
        """
        if self.config.normalize:
            # For normalized vectors, dot product = cosine similarity
            return float(np.dot(embedding1, embedding2))
        else:
            norm1 = np.linalg.norm(embedding1)
            norm2 = np.linalg.norm(embedding2)
            if norm1 == 0 or norm2 == 0:
                return 0.0
            return float(np.dot(embedding1, embedding2) / (norm1 * norm2))

    def batch_cosine_similarity(
        self,
        query_embedding: np.ndarray,
        embeddings: np.ndarray,
    ) -> np.ndarray:
        """
        Compute cosine similarity between query and multiple embeddings.

        Args:
            query_embedding: Query embedding (1D)
            embeddings: Matrix of embeddings (n, dimension)

        Returns:
            Array of similarity scores
        """
        if self.config.normalize:
            return np.dot(embeddings, query_embedding)
        else:
            query_norm = np.linalg.norm(query_embedding)
            if query_norm == 0:
                return np.zeros(len(embeddings))

            embedding_norms = np.linalg.norm(embeddings, axis=1)
            embedding_norms[embedding_norms == 0] = 1  # Avoid division by zero

            dots = np.dot(embeddings, query_embedding)
            return dots / (embedding_norms * query_norm)

    async def find_most_similar(
        self,
        query: str,
        candidates: List[str],
        top_k: int = 5,
    ) -> List[tuple]:
        """
        Find most similar candidates to a query.

        Args:
            query: Query text
            candidates: List of candidate texts
            top_k: Number of results to return

        Returns:
            List of (index, score, text) tuples
        """
        if not candidates:
            return []

        all_texts = [query] + candidates
        embeddings = await self.generate(all_texts)

        query_emb = embeddings[0]
        candidate_embs = embeddings[1:]

        similarities = self.batch_cosine_similarity(query_emb, candidate_embs)

        # Get top-k indices
        top_indices = np.argsort(similarities)[-top_k:][::-1]

        return [
            (int(idx), float(similarities[idx]), candidates[idx])
            for idx in top_indices
        ]

    def get_dimension(self) -> int:
        """Get embedding dimension."""
        return self.config.dimension

    async def close(self) -> None:
        """Clean up resources."""
        self._executor.shutdown(wait=False)
