"""Settings: a TOML file for tiers and limits, environment variables for the endpoint and keys."""

from __future__ import annotations

import os
import tomllib
from collections.abc import Mapping
from importlib import resources
from pathlib import Path
from typing import Any, Literal, Self
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from .router import TIERS, Tier


class ConfigError(Exception):
    """Something the operator has to fix. The message is shown without a traceback."""


class Section(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)


class TierConfig(Section):
    model: str
    input_usd_per_million: float = Field(ge=0)
    output_usd_per_million: float = Field(ge=0)
    max_output_tokens: int = Field(gt=0)
    timeout_seconds: float = Field(gt=0)
    base_url: str | None = None
    api_key_env: str | None = None

    def cost_nanousd(self, input_tokens: int, output_tokens: int) -> int:
        """Cost in billionths of a dollar. One token at $1 per million costs 1,000 of them."""
        return round(
            input_tokens * self.input_usd_per_million * 1000
            + output_tokens * self.output_usd_per_million * 1000
        )


class GatewaySection(Section):
    database: str = "gateway.db"
    max_attempts: int = Field(default=3, ge=1, le=3)
    max_request_bytes: int = Field(default=4_000_000, gt=0)
    max_tokens_field: str = "max_tokens"


class CacheSection(Section):
    exact: bool = True
    ttl_seconds: int = Field(default=3600, gt=0)
    semantic: bool = False
    semantic_threshold: float = Field(default=0.97, gt=0, le=1)
    embedding_model: str = "sentence-transformers/paraphrase-multilingual-MiniLM-L12-v2"


class RouterSection(Section):
    # small_first: start at the small tier, rely on escalation. rules: the prompt text decides.
    policy: Literal["small_first", "rules"] = "small_first"


class Endpoint(Section):
    base_url: str
    api_key: str = Field(repr=False)

    @property
    def host(self) -> str:
        return urlsplit(self.base_url).hostname or "unknown"


class Settings(Section):
    tiers: dict[Tier, TierConfig]
    gateway: GatewaySection = GatewaySection()
    cache: CacheSection = CacheSection()
    router: RouterSection = RouterSection()
    endpoints: dict[Tier, Endpoint]
    demo: bool = False

    @classmethod
    def load(
        cls,
        path: Path | None = None,
        env: Mapping[str, str] = os.environ,
        demo_url: str | None = None,
    ) -> Self:
        """Read the config file, then let LLM_* variables fill in the endpoint and model names."""
        try:
            raw = (
                path.read_text(encoding="utf-8")
                if path
                else resources.files("llm_gateway").joinpath("default_config.toml").read_text()
            )
            data: dict[str, Any] = tomllib.loads(raw)
        except (OSError, tomllib.TOMLDecodeError) as error:
            raise ConfigError(f"Cannot read the config file: {error}") from error

        tiers = data.get("tiers", {})
        if set(tiers) != set(TIERS):
            raise ConfigError("The config needs exactly these tiers: small, medium, large.")
        for name in TIERS:
            if not demo_url:
                override = env.get(f"LLM_MODEL_{name.upper()}") or env.get("LLM_MODEL")
                if override:
                    tiers[name]["model"] = override
        data["endpoints"] = {n: _endpoint(n, tiers[n], env, demo_url) for n in TIERS}
        data["demo"] = demo_url is not None
        try:
            return cls.model_validate(data)
        except ValidationError as error:
            first = error.errors()[0]
            where = ".".join(map(str, first["loc"]))
            raise ConfigError(f"Config problem at {where}: {first['msg']}") from error


def _endpoint(
    name: str, tier: dict[str, Any], env: Mapping[str, str], demo_url: str | None
) -> dict[str, str]:
    if demo_url:
        return {"base_url": demo_url, "api_key": "demo"}
    base_url = tier.get("base_url") or env.get("LLM_BASE_URL")
    if not base_url:
        raise ConfigError(
            "No model endpoint configured. Set LLM_BASE_URL and LLM_API_KEY to an "
            "OpenAI-compatible API, or start with --demo to try the gateway without one."
        )
    key_name = tier.get("api_key_env") or "LLM_API_KEY"
    api_key = env.get(key_name)
    if not api_key:
        raise ConfigError(
            f"No API key for the {name} tier. Set {key_name} "
            "(any text works for local servers that ignore it)."
        )
    return {"base_url": base_url.rstrip("/"), "api_key": api_key}
