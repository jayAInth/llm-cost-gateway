"""
Azure OpenAI Provider Adapter.

Provides integration with Azure's OpenAI Service.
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


class AzureOpenAIProvider(BaseProvider):
    """
    Azure OpenAI Service provider.

    Supports Azure-hosted OpenAI models with deployment-based routing.
    """

    DEFAULT_API_VERSION = "2024-02-15-preview"

    def __init__(self, config: ProviderConfig):
        """
        Initialize Azure OpenAI provider.

        Args:
            config: Provider configuration. Must include:
                - api_key: Azure API key
                - base_url: Azure endpoint (e.g., https://myresource.openai.azure.com)
                - model: Deployment name (not model name)
                - extra.api_version: Optional API version
        """
        # Ensure correct provider type
        config.provider_type = ProviderType.AZURE_OPENAI
        super().__init__(config)

        if not config.base_url:
            raise ValueError("Azure OpenAI requires base_url (Azure endpoint)")

        self.base_url = config.base_url.rstrip("/")
        self.deployment_name = config.model  # In Azure, we use deployment name
        self.api_version = config.extra.get("api_version", self.DEFAULT_API_VERSION)

    async def _get_session(self) -> aiohttp.ClientSession:
        """Get or create aiohttp session."""
        if self._session is None or self._session.closed:
            timeout = aiohttp.ClientTimeout(total=self.config.timeout)
            self._session = aiohttp.ClientSession(
                timeout=timeout,
                headers={
                    "Content-Type": "application/json",
                    "api-key": self.config.api_key,
                },
            )
        return self._session

    def _get_completions_url(self) -> str:
        """Get the chat completions URL for Azure."""
        return (
            f"{self.base_url}/openai/deployments/{self.deployment_name}"
            f"/chat/completions?api-version={self.api_version}"
        )

    def _parse_error(self, status: int, response_text: str) -> ProviderError:
        """Parse error response from Azure OpenAI."""
        try:
            data = json.loads(response_text)
            error = data.get("error", {})
            message = error.get("message", response_text)
            error_code = error.get("code", "")
        except json.JSONDecodeError:
            message = response_text
            error_code = ""

        if status == 401 or error_code == "401":
            return AuthenticationError(
                f"Azure OpenAI authentication failed: {message}",
                ProviderType.AZURE_OPENAI,
            )
        elif status == 403:
            return AuthenticationError(
                f"Azure OpenAI access denied: {message}",
                ProviderType.AZURE_OPENAI,
            )
        elif status == 429:
            retry_after = None
            import re
            match = re.search(r"(\d+(?:\.\d+)?)\s*s", message)
            if match:
                retry_after = float(match.group(1))
            return RateLimitError(
                f"Azure OpenAI rate limit exceeded: {message}",
                ProviderType.AZURE_OPENAI,
                retry_after,
            )
        elif status == 404:
            return ProviderError(
                f"Azure OpenAI deployment not found: {message}",
                ProviderType.AZURE_OPENAI,
                status,
                retryable=False,
            )
        elif "quota" in message.lower() or "capacity" in message.lower():
            return QuotaExceededError(
                f"Azure OpenAI quota exceeded: {message}",
                ProviderType.AZURE_OPENAI,
            )
        elif status >= 500:
            return ProviderError(
                f"Azure OpenAI server error: {message}",
                ProviderType.AZURE_OPENAI,
                status,
                retryable=True,
            )
        else:
            return ProviderError(
                f"Azure OpenAI error ({status}): {message}",
                ProviderType.AZURE_OPENAI,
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
        Generate chat completion using Azure OpenAI.

        Args:
            messages: Chat messages
            temperature: Sampling temperature (0-2)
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

        payload = {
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
            self._get_completions_url(),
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
                model=data.get("model", self.deployment_name),
                provider=ProviderType.AZURE_OPENAI,
                prompt_tokens=usage.get("prompt_tokens", 0),
                completion_tokens=usage.get("completion_tokens", 0),
                total_tokens=usage.get("total_tokens", 0),
                finish_reason=choice.get("finish_reason", "stop"),
                latency_ms=latency_ms,
                metadata={
                    "deployment": self.deployment_name,
                    "id": data.get("id"),
                    "system_fingerprint": data.get("system_fingerprint"),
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
            self._get_completions_url(),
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
                        logger.warning(f"Failed to parse Azure stream: {data_str}")

        self.record_request(success=True)

    async def health_check(self) -> bool:
        """
        Check if Azure OpenAI deployment is accessible.

        Makes a minimal request to verify connectivity.
        """
        try:
            session = await self._get_session()

            # Try to get deployment info
            url = (
                f"{self.base_url}/openai/deployments/{self.deployment_name}"
                f"?api-version={self.api_version}"
            )

            async with session.get(
                url,
                timeout=aiohttp.ClientTimeout(total=10),
            ) as response:
                is_healthy = response.status == 200
                if is_healthy:
                    self.mark_healthy()
                else:
                    self.mark_unhealthy()
                return is_healthy

        except Exception as e:
            logger.warning(f"Azure OpenAI health check failed: {e}")
            self.mark_unhealthy(e)
            return False

    async def list_deployments(self) -> List[Dict[str, Any]]:
        """List available deployments in the Azure resource."""
        try:
            session = await self._get_session()

            url = f"{self.base_url}/openai/deployments?api-version={self.api_version}"

            async with session.get(url) as response:
                if response.status == 200:
                    data = await response.json()
                    return data.get("data", [])
                return []
        except Exception as e:
            logger.error(f"Failed to list Azure deployments: {e}")
            return []
