"""
Anthropic Provider Adapter.

Provides integration with Anthropic's Claude API.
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


class AnthropicProvider(BaseProvider):
    """
    Anthropic Claude API provider.

    Supports Claude 3 and Claude 4 models including Opus, Sonnet, and Haiku.
    """

    DEFAULT_BASE_URL = "https://api.anthropic.com"
    API_VERSION = "2023-06-01"

    def __init__(self, config: ProviderConfig):
        """
        Initialize Anthropic provider.

        Args:
            config: Provider configuration with API key and model
        """
        # Ensure correct provider type
        config.provider_type = ProviderType.ANTHROPIC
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
                    "x-api-key": self.config.api_key,
                    "anthropic-version": self.API_VERSION,
                },
            )
        return self._session

    def _parse_error(self, status: int, response_text: str) -> ProviderError:
        """Parse error response from Anthropic."""
        try:
            data = json.loads(response_text)
            error = data.get("error", {})
            message = error.get("message", response_text)
            error_type = error.get("type", "")
        except json.JSONDecodeError:
            message = response_text
            error_type = ""

        if status == 401:
            return AuthenticationError(
                f"Anthropic authentication failed: {message}",
                ProviderType.ANTHROPIC,
            )
        elif status == 429:
            retry_after = None
            # Anthropic may include retry-after header or in message
            import re
            match = re.search(r"(\d+(?:\.\d+)?)\s*s", message)
            if match:
                retry_after = float(match.group(1))

            return RateLimitError(
                f"Anthropic rate limit exceeded: {message}",
                ProviderType.ANTHROPIC,
                retry_after,
            )
        elif "billing" in message.lower() or "credit" in message.lower():
            return QuotaExceededError(
                f"Anthropic quota exceeded: {message}",
                ProviderType.ANTHROPIC,
            )
        elif status >= 500 or error_type == "overloaded_error":
            return ProviderError(
                f"Anthropic server error: {message}",
                ProviderType.ANTHROPIC,
                status,
                retryable=True,
            )
        else:
            return ProviderError(
                f"Anthropic error ({status}): {message}",
                ProviderType.ANTHROPIC,
                status,
                retryable=False,
            )

    def _convert_messages(
        self,
        messages: List[Dict[str, str]],
    ) -> tuple[Optional[str], List[Dict[str, str]]]:
        """
        Convert messages to Anthropic format.

        Anthropic requires system message to be separate from messages list.

        Returns:
            Tuple of (system_message, converted_messages)
        """
        system_message = None
        converted = []

        for msg in messages:
            role = msg.get("role", "user")
            content = msg.get("content", "")

            if role == "system":
                system_message = content
            elif role == "assistant":
                converted.append({"role": "assistant", "content": content})
            else:
                # User or any other role treated as user
                converted.append({"role": "user", "content": content})

        # Ensure messages alternate between user and assistant
        # Anthropic requires first message to be from user
        if converted and converted[0]["role"] != "user":
            converted.insert(0, {"role": "user", "content": "Continue"})

        return system_message, converted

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
        Generate chat completion using Anthropic API.

        Args:
            messages: Chat messages
            temperature: Sampling temperature (0-1)
            max_tokens: Maximum tokens to generate
            top_p: Top-p sampling
            stop: Stop sequences
            **kwargs: Additional parameters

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

        system_message, converted_messages = self._convert_messages(messages)

        payload = {
            "model": self.config.model,
            "messages": converted_messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "top_p": top_p,
        }

        if system_message:
            payload["system"] = system_message

        if stop:
            payload["stop_sequences"] = stop

        # Add any extra parameters
        if "top_k" in kwargs:
            payload["top_k"] = kwargs["top_k"]

        if "metadata" in kwargs:
            payload["metadata"] = kwargs["metadata"]

        session = await self._get_session()

        async with session.post(
            f"{self.base_url}/v1/messages",
            json=payload,
        ) as response:
            response_text = await response.text()

            if response.status != 200:
                raise self._parse_error(response.status, response_text)

            data = json.loads(response_text)
            latency_ms = (time.perf_counter() - start_time) * 1000

            # Extract text from content blocks
            content = data.get("content", [])
            text = ""
            for block in content:
                if block.get("type") == "text":
                    text += block.get("text", "")

            usage = data.get("usage", {})

            self.record_request(success=True)
            self.mark_healthy()

            result = ProviderResponse(
                text=text,
                model=data.get("model", self.config.model),
                provider=ProviderType.ANTHROPIC,
                prompt_tokens=usage.get("input_tokens", 0),
                completion_tokens=usage.get("output_tokens", 0),
                total_tokens=usage.get("input_tokens", 0) + usage.get("output_tokens", 0),
                finish_reason=data.get("stop_reason", "end_turn"),
                latency_ms=latency_ms,
                metadata={
                    "id": data.get("id"),
                    "type": data.get("type"),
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
        system_message, converted_messages = self._convert_messages(messages)

        payload = {
            "model": self.config.model,
            "messages": converted_messages,
            "max_tokens": max_tokens,
            "temperature": temperature,
            "top_p": top_p,
            "stream": True,
        }

        if system_message:
            payload["system"] = system_message

        if stop:
            payload["stop_sequences"] = stop

        session = await self._get_session()

        async with session.post(
            f"{self.base_url}/v1/messages",
            json=payload,
        ) as response:
            if response.status != 200:
                response_text = await response.text()
                raise self._parse_error(response.status, response_text)

            async for line in response.content:
                line = line.decode("utf-8").strip()

                if not line:
                    continue

                # Handle SSE format
                if line.startswith("event:"):
                    continue

                if line.startswith("data:"):
                    data_str = line[5:].strip()

                    if not data_str:
                        continue

                    try:
                        data = json.loads(data_str)
                        event_type = data.get("type")

                        if event_type == "content_block_delta":
                            delta = data.get("delta", {})
                            if delta.get("type") == "text_delta":
                                text = delta.get("text", "")
                                if text:
                                    yield text

                        elif event_type == "message_stop":
                            break

                    except json.JSONDecodeError:
                        logger.warning(f"Failed to parse Anthropic stream: {data_str}")

        self.record_request(success=True)

    async def health_check(self) -> bool:
        """
        Check if Anthropic API is accessible.

        Makes a minimal request to verify connectivity.
        """
        try:
            session = await self._get_session()

            # Anthropic doesn't have a dedicated health endpoint
            # We can try a minimal message request
            payload = {
                "model": self.config.model,
                "max_tokens": 1,
                "messages": [{"role": "user", "content": "Hi"}],
            }

            async with session.post(
                f"{self.base_url}/v1/messages",
                json=payload,
                timeout=aiohttp.ClientTimeout(total=10),
            ) as response:
                # 200 = success, 401 = bad key but API is up
                is_healthy = response.status in [200, 401]
                if is_healthy:
                    self.mark_healthy()
                else:
                    self.mark_unhealthy()
                return is_healthy

        except Exception as e:
            logger.warning(f"Anthropic health check failed: {e}")
            self.mark_unhealthy(e)
            return False

    async def count_tokens(self, text: str) -> int:
        """
        Estimate token count for text.

        Uses rough approximation since Anthropic doesn't expose tokenizer.
        """
        # Rough approximation: ~4 characters per token for English
        return len(text) // 4
