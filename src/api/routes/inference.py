"""
Inference endpoints for chat completions.

OpenAI-compatible API with smart routing.
"""

import logging
import time
import uuid
import hashlib
from datetime import datetime
from typing import Optional

from fastapi import APIRouter, HTTPException, Depends, Request
from fastapi.responses import StreamingResponse
from sqlalchemy.ext.asyncio import AsyncSession

from ...schemas.requests import ChatCompletionRequest, ClassifyRequest
from ...schemas.responses import (
    ChatCompletionResponse,
    Choice,
    Usage,
    RoutingInfo,
    ClassificationResponse,
    ChatCompletionChunk,
    StreamChoice,
    StreamDelta,
)
from ...db.session import get_session
from ...db.models import RequestLog, RequestStatus, ComplexityLevel, ModelTier
from ...db.repositories import RequestLogRepository
from ...utils.config import get_settings
from ...utils.metrics import metrics
from ...utils.gdpr import anonymize_user_id, detect_pii
from ...models.vllm_client import GenerationConfig

logger = logging.getLogger(__name__)

# Lazy imports to avoid circular dependencies
def get_classifier():
    from ..main import classifier
    return classifier

def get_routing_engine():
    from ..main import routing_engine
    return routing_engine

def get_model_pool():
    from ..main import model_pool
    return model_pool

def get_cache():
    from ..main import cache
    return cache
router = APIRouter()


@router.post("/chat/completions", response_model=ChatCompletionResponse)
async def create_chat_completion(
    request: ChatCompletionRequest,
    http_request: Request,
    session: AsyncSession = Depends(get_session),
):
    """
    Create a chat completion with intelligent model routing.

    Compatible with OpenAI's chat completion API format.
    """
    start_time = time.perf_counter()
    request_id = getattr(http_request.state, "request_id", str(uuid.uuid4()))
    settings = get_settings()

    # Get prompt for classification
    prompt_text = request.get_prompt_text()
    prompt_hash = hashlib.sha256(prompt_text.encode()).hexdigest()[:32]

    # Initialize log entry
    log_repo = RequestLogRepository(session)
    log_entry = RequestLog(
        request_id=request_id,
        prompt_hash=prompt_hash,
        prompt_length=len(prompt_text),
        user_id_hash=anonymize_user_id(request.user or "", settings.anonymization_salt if hasattr(settings, 'anonymization_salt') else ""),
        status=RequestStatus.PROCESSING,
    )

    try:
        # Check cache first (unless skip_cache is set)
        cache = get_cache()
        cached_response = None

        if not request.skip_cache and cache:
            cache_result = await cache.get(prompt_text)
            if cache_result.hit:
                cached_response = cache_result.entry
                log_entry.cache_hit = True
                log_entry.cache_similarity = cache_result.similarity
                metrics.record_cache_hit(cache_result.similarity)
                logger.debug(f"Cache hit with similarity {cache_result.similarity:.3f}")

        if cached_response:
            # Return cached response
            log_entry.status = RequestStatus.CACHED
            log_entry.complexity = ComplexityLevel(cached_response.model_tier.upper()) if cached_response.model_tier else ComplexityLevel.MODERATE
            log_entry.assigned_tier = ModelTier(cached_response.model_tier) if cached_response.model_tier else ModelTier.MEDIUM
            log_entry.actual_tier = log_entry.assigned_tier
            log_entry.completed_at = datetime.utcnow()
            log_entry.total_latency_ms = (time.perf_counter() - start_time) * 1000

            await log_repo.create(log_entry)
            await session.commit()

            return ChatCompletionResponse(
                id=f"chatcmpl-{request_id}",
                created=int(datetime.utcnow().timestamp()),
                model=f"cached-{cached_response.model_tier}",
                choices=[
                    Choice(
                        index=0,
                        message={"role": "assistant", "content": cached_response.response},
                        finish_reason="stop",
                    )
                ],
                usage=Usage(
                    prompt_tokens=0,
                    completion_tokens=0,
                    total_tokens=0,
                ),
                routing_info=RoutingInfo(
                    assigned_tier=cached_response.model_tier,
                    model_name="cache",
                    complexity="cached",
                    confidence=1.0,
                    classification_method="cache",
                    classification_time_ms=cache_result.lookup_time_ms,
                    routing_reason="Semantic cache hit",
                    cache_hit=True,
                    cache_similarity=cache_result.similarity,
                    failover_occurred=False,
                    estimated_cost_eur=0.0,
                    estimated_savings_eur=cached_response.cost_saved,
                ) if request.include_routing_info else None,
            )
        else:
            metrics.record_cache_miss()

        # Classify the prompt
        classifier = get_classifier()
        classification = await classifier.classify(
            prompt_text,
            language=request.language_hint,
        )

        log_entry.complexity = ComplexityLevel(classification.complexity.value.lower())
        log_entry.classification_confidence = classification.confidence
        log_entry.classification_method = classification.method
        log_entry.classification_time_ms = classification.classification_time_ms

        metrics.record_classification(
            method=classification.method,
            latency_seconds=classification.classification_time_ms / 1000,
            confidence=classification.confidence,
        )

        # Make routing decision
        routing_engine = get_routing_engine()
        routing_decision = routing_engine.route(
            classification=classification,
            user_id=request.user,
            force_tier=request.force_tier,
            estimated_tokens=request.max_tokens or 500,
        )

        log_entry.assigned_tier = ModelTier(routing_decision.tier.value)
        log_entry.routing_reason = routing_decision.routing_reason

        # Generate response
        model_pool = get_model_pool()
        tier = routing_decision.tier.value

        # Prepare messages for the model
        messages = [{"role": m.role, "content": m.content} for m in request.messages]

        gen_config = GenerationConfig(
            max_tokens=request.max_tokens or 2048,
            temperature=request.temperature,
            top_p=request.top_p,
            frequency_penalty=request.frequency_penalty,
            presence_penalty=request.presence_penalty,
            stop_sequences=request.stop or [],
            stream=request.stream,
        )

        # Handle streaming
        if request.stream:
            return StreamingResponse(
                _stream_response(
                    model_pool=model_pool,
                    tier=tier,
                    messages=messages,
                    config=gen_config,
                    request_id=request_id,
                    log_entry=log_entry,
                    session=session,
                ),
                media_type="text/event-stream",
            )

        # Non-streaming generation
        model_start = time.perf_counter()
        result = await model_pool.chat(tier, messages, gen_config)
        model_latency = (time.perf_counter() - model_start) * 1000

        log_entry.actual_tier = ModelTier(tier)
        log_entry.model_name = result.model
        log_entry.prompt_tokens = result.prompt_tokens
        log_entry.completion_tokens = result.completion_tokens
        log_entry.total_tokens = result.total_tokens
        log_entry.model_latency_ms = model_latency
        log_entry.finish_reason = result.finish_reason
        log_entry.response_length = len(result.text)
        log_entry.status = RequestStatus.COMPLETED
        log_entry.completed_at = datetime.utcnow()

        # Calculate cost
        tier_config = settings.get_tier_config(tier)
        cost = (
            (result.prompt_tokens / 1000) * tier_config.get("cost_per_1k_input", 0.01) +
            (result.completion_tokens / 1000) * tier_config.get("cost_per_1k_output", 0.02)
        )
        log_entry.cost_eur = cost

        # Calculate savings vs large
        large_cost = (
            (result.total_tokens / 1000) * 0.025
        )
        savings = large_cost - cost
        log_entry.estimated_savings_eur = savings

        total_latency = (time.perf_counter() - start_time) * 1000
        log_entry.total_latency_ms = total_latency

        # Store in cache
        if cache and not request.skip_cache:
            await cache.set(
                prompt=prompt_text,
                response=result.text,
                model_tier=tier,
                tokens_used=result.total_tokens,
                cost=cost,
            )

        # Record metrics
        metrics.record_request(
            tier=tier,
            status="completed",
            complexity=classification.complexity.value.lower(),
            latency_seconds=total_latency / 1000,
            cached=False,
        )
        metrics.record_cost(tier, cost, savings)
        metrics.record_tokens(result.prompt_tokens, result.completion_tokens)

        await log_repo.create(log_entry)
        await session.commit()

        return ChatCompletionResponse(
            id=f"chatcmpl-{request_id}",
            created=int(datetime.utcnow().timestamp()),
            model=result.model,
            choices=[
                Choice(
                    index=0,
                    message={"role": "assistant", "content": result.text},
                    finish_reason=result.finish_reason,
                )
            ],
            usage=Usage(
                prompt_tokens=result.prompt_tokens,
                completion_tokens=result.completion_tokens,
                total_tokens=result.total_tokens,
            ),
            routing_info=RoutingInfo(
                assigned_tier=routing_decision.tier.value,
                model_name=result.model,
                complexity=classification.complexity.value,
                confidence=classification.confidence,
                classification_method=classification.method,
                classification_time_ms=classification.classification_time_ms,
                routing_reason=routing_decision.routing_reason,
                cache_hit=False,
                failover_occurred=routing_decision.tier.value != tier,
                estimated_cost_eur=cost,
                estimated_savings_eur=savings,
            ) if request.include_routing_info else None,
        )

    except Exception as e:
        logger.exception(f"Request {request_id} failed: {e}")
        log_entry.status = RequestStatus.FAILED
        log_entry.error_message = str(e)
        log_entry.error_type = type(e).__name__
        log_entry.completed_at = datetime.utcnow()
        log_entry.total_latency_ms = (time.perf_counter() - start_time) * 1000

        metrics.record_error(
            tier=log_entry.assigned_tier.value if log_entry.assigned_tier else "unknown",
            error_type=type(e).__name__,
        )

        try:
            await log_repo.create(log_entry)
            await session.commit()
        except Exception:
            pass

        raise HTTPException(status_code=500, detail=str(e))


async def _stream_response(
    model_pool,
    tier: str,
    messages: list,
    config: GenerationConfig,
    request_id: str,
    log_entry: RequestLog,
    session: AsyncSession,
):
    """Generate streaming response chunks."""
    import json

    # Get endpoint for streaming
    endpoint = model_pool._select_endpoint(tier)
    if not endpoint:
        yield f"data: {json.dumps({'error': 'No available endpoints'})}\n\n"
        return

    try:
        async for chunk in endpoint.client.stream_chat(messages, config):
            chunk_data = ChatCompletionChunk(
                id=f"chatcmpl-{request_id}",
                created=int(datetime.utcnow().timestamp()),
                model=endpoint.client.model_name,
                choices=[
                    StreamChoice(
                        index=0,
                        delta=StreamDelta(content=chunk),
                        finish_reason=None,
                    )
                ],
            )
            yield f"data: {chunk_data.model_dump_json()}\n\n"

        # Send final chunk
        final_chunk = ChatCompletionChunk(
            id=f"chatcmpl-{request_id}",
            created=int(datetime.utcnow().timestamp()),
            model=endpoint.client.model_name,
            choices=[
                StreamChoice(
                    index=0,
                    delta=StreamDelta(),
                    finish_reason="stop",
                )
            ],
        )
        yield f"data: {final_chunk.model_dump_json()}\n\n"
        yield "data: [DONE]\n\n"

    except Exception as e:
        logger.error(f"Streaming error: {e}")
        yield f"data: {json.dumps({'error': str(e)})}\n\n"


@router.post("/classify", response_model=ClassificationResponse)
async def classify_prompt(request: ClassifyRequest):
    """
    Classify a prompt without generating a response.

    Useful for testing and debugging the classification system.
    """
    classifier = get_classifier()
    routing_engine = get_routing_engine()

    classification = await classifier.classify(
        request.prompt,
        language=request.language,
        include_task_type=request.include_task_type,
    )

    routing_decision = routing_engine.route(classification)

    return ClassificationResponse(
        complexity=classification.complexity.value,
        confidence=classification.confidence,
        recommended_tier=routing_decision.tier.value,
        task_type=classification.task_type,
        classification_time_ms=classification.classification_time_ms,
        method=classification.method,
        features=classification.features if request.include_features else None,
    )
