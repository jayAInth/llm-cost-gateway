from __future__ import annotations

import time
from collections.abc import Callable, Iterator
from contextlib import ExitStack
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import httpx
import pytest
from openai import OpenAI
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import SimpleSpanProcessor
from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

from llm_gateway.app import create_app
from llm_gateway.cache import AnswerCache
from llm_gateway.config import Settings
from llm_gateway.demo import DemoUpstream, serve_app
from llm_gateway.gateway import NANO, Gateway
from llm_gateway.store import Store, Usage

SMALL, MEDIUM, LARGE = "claude-haiku-5-5", "claude-sonnet-5-6", "claude-opus-5-6"


def ask(text: str = "What is the capital of Peru?", **extra: Any) -> dict[str, Any]:
    return {"model": "auto", "messages": [{"role": "user", "content": text}], **extra}


@dataclass
class Running:
    """A real gateway talking over HTTP to a stand-in model endpoint."""

    url: str
    upstream: DemoUpstream
    store: Store
    settings: Settings
    spans: InMemorySpanExporter
    key_id: str
    secret: str

    def post(self, body: Any, secret: str | None = None) -> httpx.Response:
        return httpx.post(
            f"{self.url}/v1/chat/completions",
            json=body,
            headers={"Authorization": f"Bearer {secret or self.secret}"},
            timeout=20,
        )

    def get(self, path: str, secret: str | None = None) -> Any:
        response = httpx.get(
            f"{self.url}{path}", headers={"Authorization": f"Bearer {secret or self.secret}"}
        )
        response.raise_for_status()
        return response.json()

    def last_decision(self) -> dict[str, Any]:
        """A stream is logged just after its last byte, so give it a moment."""
        for _ in range(100):
            data = self.store.decisions(self.key_id, 1)
            if data:
                return data[0]
            time.sleep(0.02)
        raise AssertionError("nothing was logged")

    def settled_usage(self) -> Usage:
        """The budget is settled just after the last byte, so wait until nothing is reserved."""
        for _ in range(100):
            if self.store.usage(self.key_id).reserved == 0:
                break
            time.sleep(0.02)
        return self.store.usage(self.key_id)

    def openai(self) -> OpenAI:
        return OpenAI(base_url=f"{self.url}/v1", api_key=self.secret, max_retries=0)

    def models_called(self) -> list[str]:
        return [r["model"] for r in self.upstream.requests]


Start = Callable[..., Running]


@pytest.fixture
def start(tmp_path: Path) -> Iterator[Start]:
    """Start a gateway, optionally with changed tier, gateway or cache settings."""
    with ExitStack() as stack:

        def run(
            budget_usd: float = 5.0,
            tiers: dict[str, dict[str, Any]] | None = None,
            embed: Any = None,
            **sections: dict[str, Any],
        ) -> Running:
            upstream = DemoUpstream()
            demo_url = stack.enter_context(upstream.serve())
            data = Settings.load(demo_url=demo_url).model_dump()
            for name, change in (tiers or {}).items():
                data["tiers"][name].update(change)
            for name, change in sections.items():
                data[name].update(change)
            settings = Settings.model_validate(data)
            store = Store(str(tmp_path / f"test-{time.monotonic_ns()}.db"))
            stack.callback(store.close)
            key_id, secret = store.create_key("tests", round(budget_usd * NANO))
            spans = InMemorySpanExporter()
            provider = TracerProvider()
            provider.add_span_processor(SimpleSpanProcessor(spans))
            gateway = Gateway(
                settings,
                store,
                cache=AnswerCache(store, settings, embed),
                tracer=provider.get_tracer("tests"),
            )
            url = stack.enter_context(serve_app(create_app(settings, store, gateway)))
            return Running(url, upstream, store, settings, spans, key_id, secret)

        yield run


@pytest.fixture
def gw(start: Start) -> Running:
    return start()
