"""
Pytest configuration and fixtures.
"""

import asyncio
import pytest
from typing import AsyncGenerator, Generator
from unittest.mock import AsyncMock, MagicMock

import pytest_asyncio
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine, async_sessionmaker
from sqlalchemy.pool import NullPool

from src.db.models import Base
from src.router.classifier import PromptClassifier, ComplexityLevel
from src.router.decision_engine import RoutingEngine
from src.cache.semantic_cache import SemanticCache, CacheConfig
from src.models.vllm_client import VLLMClient, GenerationResult


# Test database URL
TEST_DATABASE_URL = "sqlite+aiosqlite:///:memory:"


@pytest.fixture(scope="session")
def event_loop() -> Generator:
    """Create event loop for async tests."""
    loop = asyncio.get_event_loop_policy().new_event_loop()
    yield loop
    loop.close()


@pytest_asyncio.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Create a test database session."""
    engine = create_async_engine(
        TEST_DATABASE_URL,
        poolclass=NullPool,
    )

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
    )

    async with session_factory() as session:
        yield session

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)

    await engine.dispose()


@pytest.fixture
def mock_vllm_client() -> MagicMock:
    """Create a mock vLLM client."""
    client = MagicMock(spec=VLLMClient)
    client.model_name = "test-model"
    client.is_healthy = True

    async def mock_generate(prompt: str, **kwargs) -> str:
        # Simulate classification response
        if "classify" in prompt.lower() or "SIMPLE" in prompt or "MODERATE" in prompt:
            if len(prompt) < 100:
                return "SIMPLE"
            elif "code" in prompt.lower() or "implement" in prompt.lower():
                return "COMPLEX"
            else:
                return "MODERATE"
        return "This is a test response."

    async def mock_generate_full(prompt: str, **kwargs) -> GenerationResult:
        text = await mock_generate(prompt, **kwargs)
        return GenerationResult(
            text=text,
            model="test-model",
            prompt_tokens=len(prompt.split()),
            completion_tokens=len(text.split()),
            total_tokens=len(prompt.split()) + len(text.split()),
            finish_reason="stop",
            latency_ms=50.0,
        )

    async def mock_chat(messages: list, **kwargs) -> GenerationResult:
        prompt = " ".join(m.get("content", "") for m in messages)
        return await mock_generate_full(prompt, **kwargs)

    client.generate = AsyncMock(side_effect=mock_generate)
    client.generate_full = AsyncMock(side_effect=mock_generate_full)
    client.chat = AsyncMock(side_effect=mock_chat)
    client.health_check = AsyncMock(return_value=True)

    return client


@pytest.fixture
def classifier(mock_vllm_client: MagicMock) -> PromptClassifier:
    """Create a classifier with mocked model client."""
    return PromptClassifier(
        model_client=mock_vllm_client,
        use_rules=True,
        use_features=True,
        default_language="en",
    )


@pytest.fixture
def routing_engine() -> RoutingEngine:
    """Create a routing engine for testing."""
    return RoutingEngine(
        confidence_threshold=0.70,
        enable_quality_guardrails=True,
        cost_optimization_mode="balanced",
    )


@pytest_asyncio.fixture
async def cache() -> AsyncGenerator[SemanticCache, None]:
    """Create a test cache (in-memory)."""
    cache = SemanticCache(CacheConfig(
        redis_url="redis://localhost:6379",  # Will fall back to memory
        similarity_threshold=0.90,
        ttl_seconds=300,
    ))
    # Don't connect to Redis, use in-memory fallback
    cache._use_redis = False
    yield cache
    await cache.close()


# Sample prompts for testing
@pytest.fixture
def sample_prompts() -> dict:
    """Sample prompts categorized by expected complexity."""
    return {
        "simple": [
            "Hello!",
            "Hi there",
            "What time is it?",
            "Thank you",
            "Yes",
            "No",
            "Guten Tag",
            "Danke",
        ],
        "moderate": [
            "Can you summarize this article about climate change?",
            "Translate this paragraph to German",
            "What are the main causes of inflation?",
            "Explain photosynthesis in simple terms",
            "What are the benefits of exercise?",
        ],
        "complex": [
            "Write a Python function to implement a binary search tree with insert, delete, and search operations",
            "Analyze the economic implications of quantitative easing policies",
            "Compare and contrast the architectural patterns of microservices vs monolithic applications",
            "Implement a rate limiter using the token bucket algorithm in Go",
            "```python\ndef complex_algorithm():\n    # implement merge sort\n```",
        ],
    }


@pytest.fixture
def german_prompts() -> dict:
    """German language prompts for testing."""
    return {
        "simple": [
            "Hallo!",
            "Guten Morgen",
            "Wie geht es dir?",
            "Ja",
            "Nein",
            "Danke schön",
        ],
        "moderate": [
            "Kannst du diesen Text zusammenfassen?",
            "Erkläre mir die Grundlagen der Quantenphysik",
            "Was sind die Vorteile von erneuerbaren Energien?",
        ],
        "complex": [
            "Implementiere einen Sortieralgorithmus in Python",
            "Analysiere die wirtschaftlichen Auswirkungen der Globalisierung",
            "Schreibe eine Funktion zur Berechnung von Fibonacci-Zahlen",
        ],
    }
