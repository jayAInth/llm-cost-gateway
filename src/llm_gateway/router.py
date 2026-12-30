"""Decides which model tier a request goes to, and says why.

The rules are data (`router_rules.json`) and this module only evaluates them. The website runs
the same file through a TypeScript copy of this evaluator, and `tests/fixtures/router_cases.json`
holds both copies to the same results. To keep that possible, patterns are matched on lower-cased
text with ASCII character classes, and all points are whole numbers.
"""

from __future__ import annotations

import json
import re
from dataclasses import asdict, dataclass, field
from importlib import resources
from typing import Any, Literal, cast

Tier = Literal["small", "medium", "large"]
TIERS: tuple[Tier, ...] = ("small", "medium", "large")


@dataclass(frozen=True)
class RequestShape:
    """Everything the router looks at. `text` is the last user message."""

    text: str
    input_tokens: int = 0  # estimate for the whole request, including history and tools
    has_tools: bool = False
    has_images: bool = False


@dataclass(frozen=True)
class Reason:
    id: str
    points: int
    text: str


@dataclass(frozen=True)
class RouteDecision:
    tier: Tier
    score: int
    margin: int  # points that would have to change for another tier, 0 when points do not decide
    reasons: list[Reason] = field(default_factory=list)

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def estimate_tokens(text: str, chars_per_token: int = 4) -> int:
    return -(-len(text) // chars_per_token)


class Router:
    def __init__(self, rules: dict[str, Any] | None = None, small_first: bool = True) -> None:
        self.rules = rules or load_rules()
        self._small_first = small_first
        self._patterns = {
            f["id"]: re.compile(f["pattern"], re.ASCII) for f in self.rules["features"]
        }

    def route(self, shape: RequestShape) -> RouteDecision:
        reasons = self._score(shape.text)
        score = sum(r.points for r in reasons)
        limits = self.rules["thresholds"]
        tier: Tier = "small"
        if self._small_first:
            reasons.append(Reason("small_first", 0, "policy starts every prompt at the small tier"))
        elif score >= limits["large"]:
            tier = "large"
        elif score >= limits["medium"]:
            tier = "medium"
        margin = min(
            score - limit + 1 if score >= limit else limit - score for limit in limits.values()
        )

        if self._small_first:
            margin = 0  # no number of points would change the decision

        for rule_id, minimum, text in self._guards(shape):
            if TIERS.index(minimum) > TIERS.index(tier):
                tier = minimum
                reasons.append(Reason(rule_id, 0, text))
        return RouteDecision(tier, score, margin, reasons)

    def _score(self, text: str) -> list[Reason]:
        lowered = text.lower()
        reasons = []
        for feature in self.rules["features"]:
            hits = sum(1 for _ in self._patterns[feature["id"]].finditer(lowered))
            units = min(hits // feature.get("min_hits", 1), feature["max_hits"])
            if units:
                reasons.append(Reason(feature["id"], feature["points"] * units, feature["reason"]))
        tokens = estimate_tokens(text, self.rules["chars_per_token"])
        for bucket in reversed(self.rules["length"]):
            if tokens > bucket["min_tokens"]:
                reasons.append(Reason("length", bucket["points"], bucket["reason"]))
                break
        return reasons

    def _guards(self, shape: RequestShape) -> list[tuple[str, Tier, str]]:
        guards = self.rules["guards"]
        found: list[tuple[str, Tier, str]] = []
        if shape.has_tools:
            found.append(
                ("tools", cast(Tier, guards["tools_min_tier"]), "request offers tools to the model")
            )
        if shape.has_images:
            found.append(
                ("images", cast(Tier, guards["images_min_tier"]), "request contains non-text input")
            )
        if shape.input_tokens > guards["medium_max_input_tokens"]:
            found.append(("context", "large", "input is too long for the medium tier"))
        elif shape.input_tokens > guards["small_max_input_tokens"]:
            found.append(("context", "medium", "input is too long for the small tier"))
        return found


def load_rules() -> dict[str, Any]:
    source = resources.files("llm_gateway").joinpath("router_rules.json")
    return cast(dict[str, Any], json.loads(source.read_text(encoding="utf-8")))
