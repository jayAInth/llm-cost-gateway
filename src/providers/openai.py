"""
OpenAI Provider Adapter.

Provides integration with OpenAI's chat completion API.
"""

import asyncio
import json
import logging
import time
from typing import Optional, Dict, Any, List, AsyncIterator

import aiohttp

from .base import (
    BaseProvider,
    ProviderConfig,
    ProviderResponse,
    ProviderType,
    ProviderError,
    RateLimitError,
    AuthenticationError,
    QuotaExceededError,
)

logger = logging.getLogger(__name__)


class OpenAIProvider(BaseProvider):
    """
    OpenAI API provider.

    Supports all OpenAI chat models including GPT-4, GPT-4o, and GPT-3.5.
    """

    DEFAULT_BASE_URL = "https://api.openai.com/v1"

    def __init__(self, config: ProviderConfig):
        """
        Initialize OpenAI provider.

        Args:
            config: Provider configuration with API key and model
        """
        # Ensure correct provider type
        config.provider_type = ProviderType.OPENAI
        super().__init__(config)

        self.base_url = config.base_url or self.DEFAULT_BASE_URL

    async def _get_session(self) -> aiohttp.ClientSession:
        """Get or create aiohttp session."""
        if self._session is None or self._session.closed:
            timeout = aiohttp.ClientTimeout(total=self.config.timeout)
            self._session = aiohttp.ClientSession(
                timeout=timeout,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {self.config.api_key}",
                },
            )
        return self._session

    def _parse_error(self, status: int, response_text: str) -> ProviderError:
        """Parse error response from OpenAI."""
        try:
            data = json.loads(response_text)
            error = data.get("error", {})
            message = error.get("message", response_text)
            error_type = error.get("type", "")
            error_code = error.get("code", "")
        except json.JSONDecodeError:
            message = response_text
            error_type = ""
            error_code = ""

        if status == 401:
            return AuthenticationError(
                f"OpenAI authentication failed: {message}",
                ProviderType.OPENAI,
            )
        elif status == 429:
            # Try to extract retry-after
            retry_after = None
            if "retry" in message.lower():
                # Parse retry time from message if available
                import re
                match = re.search(r"(\d+(?:\.\d+)?)\s*s", message)
                if match:
                    retry_after = float(match.group(1))
            return RateLimitError(
                f"OpenAI rate limit exceeded: {message}",
                ProviderType.OPENAI,
                retry_after,
            )
        elif status == 402 or "quota" in message.lower() or "billing" in message.lower():
            return QuotaExceededError(
                f"OpenAI quota exceeded: {message}",
                ProviderType.OPENAI,
            )
        elif status >= 500:
            return ProviderError(
                f"OpenAI server error: {message}",
                ProviderType.OPENAI,
                status,
                retryable=True,
            )
        else:
            return ProviderError(
                f"OpenAI error ({status}): {message}",
                ProviderType.OPENAI,
                status,
                retryable=False,
            )

    async def chat(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 2048,
        top_p: float = 1.0,
        stop: Optional[List[str]] = None,
        **kwargs,
    ) -> ProviderResponse:
        """
        Generate chat completion using OpenAI API.

        Args:
            messages: Chat messages
            temperature: Sampling temperature (0-2)
            max_tokens: Maximum tokens to generate
            top_p: Top-p sampling
            stop: Stop sequences
            **kwargs: Additional OpenAI parameters

        Returns:
            ProviderResponse with completion
        """
        return await self._retry_with_backoff(
            self._chat_impl,
            messages,
            temperature,
            max_tokens,
            top_p,
            stop,
            **kwargs,
        )

    async def _chat_impl(
        self,
        messages: List[Dict[str, str]],
        temperature: float,
        max_tokens: int,
        top_p: float,
        stop: Optional[List[str]],
        **kwargs,
    ) -> ProviderResponse:
        """Implementation of chat completion."""
        start_time = time.perf_counter()

        payload = {
            "model": self.config.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "top_p": top_p,
        }

        if stop:
            payload["stop"] = stop

        # Add any extra parameters
        for key in ["frequency_penalty", "presence_penalty", "user", "seed"]:
            if key in kwargs:
                payload[key] = kwargs[key]

        session = await self._get_session()

        async with session.post(
            f"{self.base_url}/chat/completions",
            json=payload,
        ) as response:
            response_text = await response.text()

            if response.status != 200:
                raise self._parse_error(response.status, response_text)

            data = json.loads(response_text)
            latency_ms = (time.perf_counter() - start_time) * 1000

            choice = data["choices"][0]
            usage = data.get("usage", {})

            self.record_request(success=True)
            self.mark_healthy()

            result = ProviderResponse(
                text=choice["message"]["content"],
                model=data.get("model", self.config.model),
                provider=ProviderType.OPENAI,
                prompt_tokens=usage.get("prompt_tokens", 0),
                completion_tokens=usage.get("completion_tokens", 0),
                total_tokens=usage.get("total_tokens", 0),
                finish_reason=choice.get("finish_reason", "stop"),
                latency_ms=latency_ms,
                metadata={
                    "system_fingerprint": data.get("system_fingerprint"),
                    "id": data.get("id"),
                },
            )

            result.calculate_cost(self.config)
            return result

    async def stream_chat(
        self,
        messages: List[Dict[str, str]],
        temperature: float = 0.7,
        max_tokens: int = 2048,
        top_p: float = 1.0,
        stop: Optional[List[str]] = None,
        **kwargs,
    ) -> AsyncIterator[str]:
        """
        Stream chat completion.

        Args:
            messages: Chat messages
            temperature: Sampling temperature
            max_tokens: Maximum tokens
            top_p: Top-p sampling
            stop: Stop sequences
            **kwargs: Additional parameters

        Yields:
            Generated text chunks
        """
        payload = {
            "model": self.config.model,
            "messages": messages,
            "temperature": temperature,
            "max_tokens": max_tokens,
            "top_p": top_p,
            "stream": True,
        }

        if stop:
            payload["stop"] = stop

        for key in ["frequency_penalty", "presence_penalty", "user"]:
            if key in kwargs:
                payload[key] = kwargs[key]

        session = await self._get_session()

        async with session.post(
            f"{self.base_url}/chat/completions",
            json=payload,
        ) as response:
            if response.status != 200:
                response_text = await response.text()
                raise self._parse_error(response.status, response_text)

            async for line in response.content:
                line = line.decode("utf-8").strip()

                if not line or line.startswith(":"):
                    continue

                if line.startswith("data: "):
                    data_str = line[6:]

                    if data_str == "[DONE]":
                        break

                    try:
                        data = json.loads(data_str)
                        delta = data["choices"][0].get("delta", {})
                        content = delta.get("content", "")
                        if content:
                            yield content
                    except json.JSONDecodeError:
                        logger.warning(f"Failed to parse stream chunk: {data_str}")

        self.record_request(success=True)

    async def health_check(self) -> bool:
        """
        Check if OpenAI API is accessible.

        Makes a minimal models list request to verify connectivity.
        """
        try:
            session = await self._get_session()

            async with session.get(
                f"{self.base_url}/models",
                timeout=aiohttp.ClientTimeout(total=10),
            ) as response:
                is_healthy = response.status == 200
                if is_healthy:
                    self.mark_healthy()
                else:
                    self.mark_unhealthy()
                return is_healthy

        except Exception as e:
            logger.warning(f"OpenAI health check failed: {e}")
            self.mark_unhealthy(e)
            return False

    async def list_models(self) -> List[str]:
        """List available models."""
        try:
            session = await self._get_session()

            async with session.get(f"{self.base_url}/models") as response:
                if response.status == 200:
                    data = await response.json()
                    return [m["id"] for m in data.get("data", [])]
                return []
        except Exception as e:
            logger.error(f"Failed to list OpenAI models: {e}")
            return []
