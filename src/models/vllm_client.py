"""
vLLM Client for high-performance LLM inference.

This module provides an async client for communicating with vLLM servers,
supporting both completion and chat endpoints with streaming capabilities.
"""

import asyncio
import aiohttp
import logging
from typing import Optional, Dict, Any, List, AsyncIterator
from dataclasses import dataclass, field
from datetime import datetime

logger = logging.getLogger(__name__)


@dataclass
class GenerationConfig:
    """Configuration for text generation."""
    max_tokens: int = 2048
    temperature: float = 0.7
    top_p: float = 0.95
    top_k: int = 50
    frequency_penalty: float = 0.0
    presence_penalty: float = 0.0
    stop_sequences: List[str] = field(default_factory=list)
    stream: bool = False

    def to_dict(self) -> Dict[str, Any]:
        """Convert to vLLM API format."""
        return {
            "max_tokens": self.max_tokens,
            "temperature": self.temperature,
            "top_p": self.top_p,
            "top_k": self.top_k,
            "frequency_penalty": self.frequency_penalty,
            "presence_penalty": self.presence_penalty,
            "stop": self.stop_sequences if self.stop_sequences else None,
            "stream": self.stream,
        }


@dataclass
class GenerationResult:
    """Result from text generation."""
    text: str
    model: str
    prompt_tokens: int
    completion_tokens: int
    total_tokens: int
    finish_reason: str
    latency_ms: float
    metadata: Dict[str, Any] = field(default_factory=dict)

    @property
    def cost_estimate(self) -> Dict[str, float]:
        """Estimate cost based on token counts."""
        # Default pricing (should be overridden with actual tier costs)
        input_cost = (self.prompt_tokens / 1000) * 0.01
        output_cost = (self.completion_tokens / 1000) * 0.02
        return {
            "input_cost": input_cost,
            "output_cost": output_cost,
            "total_cost": input_cost + output_cost,
        }


class VLLMClient:
    """
    Async client for vLLM inference servers.

    Supports:
    - OpenAI-compatible API format
    - Streaming responses
    - Connection pooling
    - Automatic retries
    - Health checking
    """

    def __init__(
        self,
        base_url: str,
        model_name: str,
        api_key: Optional[str] = None,
        timeout: float = 60.0,
        max_retries: int = 3,
        pool_size: int = 100,
    ):
        """
        Initialize the vLLM client.

        Args:
            base_url: Base URL of the vLLM server
            model_name: Name of the model to use
            api_key: Optional API key for authentication
            timeout: Request timeout in seconds
            max_retries: Maximum retry attempts
            pool_size: Connection pool size
        """
        self.base_url = base_url.rstrip("/")
        self.model_name = model_name
        self.api_key = api_key
        self.timeout = timeout
        self.max_retries = max_retries
        self.pool_size = pool_size

        self._session: Optional[aiohttp.ClientSession] = None
        self._is_healthy = True
        self._last_health_check: Optional[datetime] = None

    async def _get_session(self) -> aiohttp.ClientSession:
        """Get or create the aiohttp session."""
        if self._session is None or self._session.closed:
            connector = aiohttp.TCPConnector(
                limit=self.pool_size,
                enable_cleanup_closed=True,
            )
            timeout = aiohttp.ClientTimeout(total=self.timeout)
            headers = {"Content-Type": "application/json"}
            if self.api_key:
                headers["Authorization"] = f"Bearer {self.api_key}"

            self._session = aiohttp.ClientSession(
                connector=connector,
                timeout=timeout,
                headers=headers,
            )
        return self._session

    async def close(self) -> None:
        """Close the client session."""
        if self._session and not self._session.closed:
            await self._session.close()

    async def generate(
        self,
        prompt: str,
        config: Optional[GenerationConfig] = None,
        **kwargs,
    ) -> str:
        """
        Generate text completion.

        Args:
            prompt: Input prompt text
            config: Generation configuration
            **kwargs: Override config parameters

        Returns:
            Generated text string
        """
        result = await self.generate_full(prompt, config, **kwargs)
        return result.text

    async def generate_full(
        self,
        prompt: str,
        config: Optional[GenerationConfig] = None,
        **kwargs,
    ) -> GenerationResult:
        """
        Generate text completion with full metadata.

        Args:
            prompt: Input prompt text
            config: Generation configuration
            **kwargs: Override config parameters

        Returns:
            GenerationResult with text and metadata
        """
        config = config or GenerationConfig()
        start_time = datetime.now()

        # Build request payload
        payload = {
            "model": self.model_name,
            "prompt": prompt,
            **config.to_dict(),
        }

        # Apply any kwargs overrides
        for key, value in kwargs.items():
            if key in payload:
                payload[key] = value

        # Make request with retries
        last_error = None
        for attempt in range(self.max_retries):
            try:
                session = await self._get_session()
                async with session.post(
                    f"{self.base_url}/v1/completions",
                    json=payload,
                ) as response:
                    if response.status == 200:
                        data = await response.json()
                        latency = (datetime.now() - start_time).total_seconds() * 1000

                        choice = data["choices"][0]
                        usage = data.get("usage", {})

                        self._is_healthy = True
                        return GenerationResult(
                            text=choice["text"],
                            model=data.get("model", self.model_name),
                            prompt_tokens=usage.get("prompt_tokens", 0),
                            completion_tokens=usage.get("completion_tokens", 0),
                            total_tokens=usage.get("total_tokens", 0),
                            finish_reason=choice.get("finish_reason", "stop"),
                            latency_ms=latency,
                        )
                    else:
                        error_text = await response.text()
                        raise Exception(f"API error {response.status}: {error_text}")

            except asyncio.TimeoutError:
                last_error = "Request timed out"
                logger.warning(f"vLLM request timeout (attempt {attempt + 1})")
            except aiohttp.ClientError as e:
                last_error = str(e)
                logger.warning(f"vLLM client error (attempt {attempt + 1}): {e}")
            except Exception as e:
                last_error = str(e)
                logger.error(f"vLLM error (attempt {attempt + 1}): {e}")

            # Exponential backoff
            if attempt < self.max_retries - 1:
                await asyncio.sleep(2 ** attempt)

        self._is_healthy = False
        raise Exception(f"vLLM generation failed after {self.max_retries} attempts: {last_error}")

    async def chat(
        self,
        messages: List[Dict[str, str]],
        config: Optional[GenerationConfig] = None,
        **kwargs,
    ) -> GenerationResult:
        """
        Generate chat completion.

        Args:
            messages: List of message dicts with 'role' and 'content'
            config: Generation configuration
            **kwargs: Override config parameters

        Returns:
            GenerationResult with response and metadata
        """
        config = config or GenerationConfig()
        start_time = datetime.now()

        payload = {
            "model": self.model_name,
            "messages": messages,
            **config.to_dict(),
        }

        for key, value in kwargs.items():
            if key in payload:
                payload[key] = value

        last_error = None
        for attempt in range(self.max_retries):
            try:
                session = await self._get_session()
                async with session.post(
                    f"{self.base_url}/v1/chat/completions",
                    json=payload,
                ) as response:
                    if response.status == 200:
                        data = await response.json()
                        latency = (datetime.now() - start_time).total_seconds() * 1000

                        choice = data["choices"][0]
                        message = choice["message"]
                        usage = data.get("usage", {})

                        self._is_healthy = True
                        return GenerationResult(
                            text=message["content"],
                            model=data.get("model", self.model_name),
                            prompt_tokens=usage.get("prompt_tokens", 0),
                            completion_tokens=usage.get("completion_tokens", 0),
                            total_tokens=usage.get("total_tokens", 0),
                            finish_reason=choice.get("finish_reason", "stop"),
                            latency_ms=latency,
                        )
                    else:
                        error_text = await response.text()
                        raise Exception(f"API error {response.status}: {error_text}")

            except asyncio.TimeoutError:
                last_error = "Request timed out"
                logger.warning(f"vLLM chat timeout (attempt {attempt + 1})")
            except aiohttp.ClientError as e:
                last_error = str(e)
                logger.warning(f"vLLM chat client error (attempt {attempt + 1}): {e}")
            except Exception as e:
                last_error = str(e)
                logger.error(f"vLLM chat error (attempt {attempt + 1}): {e}")

            if attempt < self.max_retries - 1:
                await asyncio.sleep(2 ** attempt)

        self._is_healthy = False
        raise Exception(f"vLLM chat failed after {self.max_retries} attempts: {last_error}")

    async def stream_chat(
        self,
        messages: List[Dict[str, str]],
        config: Optional[GenerationConfig] = None,
        **kwargs,
    ) -> AsyncIterator[str]:
        """
        Stream chat completion tokens.

        Args:
            messages: List of message dicts
            config: Generation configuration
            **kwargs: Override config parameters

        Yields:
            Generated text chunks
        """
        config = config or GenerationConfig()
        config.stream = True

        payload = {
            "model": self.model_name,
            "messages": messages,
            **config.to_dict(),
        }

        session = await self._get_session()
        async with session.post(
            f"{self.base_url}/v1/chat/completions",
            json=payload,
        ) as response:
            if response.status != 200:
                error_text = await response.text()
                raise Exception(f"Streaming error {response.status}: {error_text}")

            async for line in response.content:
                line = line.decode("utf-8").strip()
                if line.startswith("data: "):
                    data_str = line[6:]
                    if data_str == "[DONE]":
                        break
                    try:
                        import json
                        data = json.loads(data_str)
                        delta = data["choices"][0].get("delta", {})
                        content = delta.get("content", "")
                        if content:
                            yield content
                    except Exception as e:
                        logger.warning(f"Failed to parse stream chunk: {e}")

    async def health_check(self) -> bool:
        """
        Check if the vLLM server is healthy.

        Returns:
            True if server is responding, False otherwise
        """
        try:
            session = await self._get_session()
            async with session.get(
                f"{self.base_url}/health",
                timeout=aiohttp.ClientTimeout(total=5),
            ) as response:
                self._is_healthy = response.status == 200
                self._last_health_check = datetime.now()
                return self._is_healthy
        except Exception as e:
            logger.warning(f"Health check failed: {e}")
            self._is_healthy = False
            return False

    @property
    def is_healthy(self) -> bool:
        """Return current health status."""
        return self._is_healthy

    async def get_model_info(self) -> Dict[str, Any]:
        """Get information about the loaded model."""
        try:
            session = await self._get_session()
            async with session.get(f"{self.base_url}/v1/models") as response:
                if response.status == 200:
                    return await response.json()
                return {}
        except Exception as e:
            logger.error(f"Failed to get model info: {e}")
            return {}
