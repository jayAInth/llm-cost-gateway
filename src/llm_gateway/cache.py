"""Answer cache. Exact by default, semantic only when operator and caller both ask for it.

The exact key is a hash over the caller's key id, the configured models and the complete request
body. Nothing is left out, so a new or unknown parameter can never cause a wrong hit.
"""

from __future__ import annotations

import hashlib
import json
import math
import re
from array import array
from collections import Counter
from collections.abc import Callable, Sequence
from typing import Any

from .config import ConfigError, Settings
from .request import ChatRequest
from .router import TIERS, Tier
from .store import CachedAnswer, Store

Embed = Callable[[str], Sequence[float]]

NEGATIONS = frozenset(
    re.findall(
        r"\w+",
        "not no never none without except unless neither nor cannot "
        "nicht kein keine keinen keiner keinem nie niemals ohne außer weder",
    )
)
# Small words that turn a question around while the sentence keeps looking the same.
DIRECTIONS = frozenset(
    re.findall(
        r"\w+",
        "before after from to into over under above below up down in out on off with per since "
        "until more less most least first last vor nach von zu zum zur bis über unter aus ein mit "
        "seit mehr weniger",
    )
)
WORD = re.compile(r"\w+(?:['\u2019]\w+)?")
NUMBER = re.compile(r"\d+(?:[.,:]\d+)*")
QUOTED = re.compile(r"[\"'\u201e\u201c\u2018]([^\"'\u201c\u201d\u2019]+)[\"'\u201c\u201d\u2019]")
NAME = re.compile(r"(?<=\w[ ,])[A-ZÄÖÜ]\w*")


def _digest(*parts: Any) -> str:
    text = json.dumps(parts, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hashlib.sha256(text.encode()).hexdigest()


def differs_in_detail(a: str, b: str) -> bool:
    """True if similar prompts differ in a number, negation, direction, quotation, name or order.

    Embeddings barely notice such differences although they change the correct answer.
    """

    def negations(text: str) -> int:
        words = [w.lower() for w in WORD.findall(text)]
        return sum(w in NEGATIONS or w.endswith(("n't", "n\u2019t")) for w in words)

    def directions(text: str) -> list[str]:
        return [w for w in WORD.findall(text.lower()) if w in DIRECTIONS]

    def shared_words(text: str, other: str) -> list[str]:
        words = set(WORD.findall(other.lower()))
        return [w for w in WORD.findall(text.lower()) if w in words and len(w) > 3]

    return (
        Counter(NUMBER.findall(a)) != Counter(NUMBER.findall(b))
        or negations(a) != negations(b)
        or directions(a) != directions(b)
        or shared_words(a, b) != shared_words(b, a)
        or Counter(QUOTED.findall(a)) != Counter(QUOTED.findall(b))
        or {n.lower() for n in NAME.findall(a)} != {n.lower() for n in NAME.findall(b)}
    )


def cosine(a: Sequence[float], b: Sequence[float]) -> float:
    dot = sum(x * y for x, y in zip(a, b, strict=True))
    return dot / (math.hypot(*a) * math.hypot(*b) or 1.0)


class AnswerCache:
    def __init__(self, store: Store, settings: Settings, embed: Embed | None = None) -> None:
        self._store = store
        self._settings = settings.cache
        self._models = {name: tier.model for name, tier in settings.tiers.items()}
        self._hosts = {name: end.base_url for name, end in settings.endpoints.items()}
        self._embed = embed
        if settings.cache.semantic and embed is None:
            self._embed = load_embedder(settings.cache.embedding_model)

    def usable(self, request: ChatRequest) -> bool:
        """Streams are passed through live. A caller who sets a temperature wants variety."""
        return (
            self._settings.exact
            and request.options.cache != "off"
            and not request.stream
            and not request.body.get("temperature")
        )

    def _semantic(self, request: ChatRequest) -> bool:
        last = request.body["messages"][-1]
        return (
            self._embed is not None
            and self._settings.semantic
            and request.options.cache == "semantic"
            and last["role"] == "user"
            and isinstance(last.get("content"), str)
            and not request.body.get("tools")
        )

    def _keys(self, key_id: str, request: ChatRequest) -> tuple[str, str]:
        """Return (exact key, scope). The scope covers everything except the last message text."""
        options = request.options.model_dump()
        common = [key_id, self._models, self._hosts, options]
        body = request.body
        scope_body = {**body, "messages": body["messages"][:-1]}
        return _digest("exact", *common, body), _digest("scope", *common, scope_body)

    def find(
        self, key_id: str, request: ChatRequest, tier: Tier
    ) -> tuple[str, CachedAnswer] | None:
        """Return ("exact" or "semantic", answer) or None."""
        if not self.usable(request):
            return None
        exact_key, scope = self._keys(key_id, request)
        exact = self._store.cache_get(exact_key)
        if exact:
            return "exact", exact
        if not self._semantic(request) or self._embed is None:
            return None
        text = request.shape.text
        vector = self._embed(text)
        best: tuple[float, CachedAnswer] | None = None
        for candidate in self._store.cache_scope(scope):
            # An answer from a weaker tier than this prompt deserves is not good enough.
            if TIERS.index(candidate.tier) < TIERS.index(tier):
                continue
            if differs_in_detail(text, candidate.prompt or ""):
                continue
            similarity = cosine(vector, array("f", candidate.embedding or b""))
            if similarity >= self._settings.semantic_threshold and (
                best is None or similarity > best[0]
            ):
                best = (similarity, candidate)
        return ("semantic", best[1]) if best else None

    def save(self, key_id: str, request: ChatRequest, tier: Tier, answer: dict[str, Any]) -> None:
        if not self.usable(request):
            return
        exact_key, scope = self._keys(key_id, request)
        prompt, vector = None, None
        if self._semantic(request) and self._embed is not None:
            prompt = request.shape.text
            vector = array("f", self._embed(prompt)).tobytes()
        self._store.cache_put(
            exact_key,
            scope,
            CachedAnswer(answer, tier, prompt, vector),
            self._settings.ttl_seconds,
        )


def load_embedder(model: str) -> Embed:
    try:
        from fastembed import TextEmbedding
    except ImportError as error:
        raise ConfigError(
            "The semantic cache needs an extra package: uv sync --extra semantic"
        ) from error
    embedder = TextEmbedding(model)

    def embed(text: str) -> Sequence[float]:
        return [float(x) for x in next(iter(embedder.embed([text])))]

    return embed
