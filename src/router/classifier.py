"""
Prompt Classifier using Phi-4 Mini for fast complexity analysis.

This module provides the core classification logic that analyzes incoming
prompts and determines their complexity level for optimal model routing.
"""

import re
import asyncio
import hashlib
from enum import Enum
from typing import Optional, Tuple, Dict, Any
from dataclasses import dataclass, field
from datetime import datetime
import logging

from .prompts import (
    ClassificationPrompts,
    SIMPLE_PATTERNS,
    COMPLEX_PATTERNS,
    TASK_COMPLEXITY_MAP,
    CONFIDENCE_THRESHOLDS,
)

logger = logging.getLogger(__name__)


class ComplexityLevel(str, Enum):
    """Prompt complexity levels for routing decisions."""
    SIMPLE = "SIMPLE"
    MODERATE = "MODERATE"
    COMPLEX = "COMPLEX"

    @property
    def tier(self) -> str:
        """Map complexity to model tier name."""
        return {
            ComplexityLevel.SIMPLE: "small",
            ComplexityLevel.MODERATE: "medium",
            ComplexityLevel.COMPLEX: "large",
        }[self]

    @property
    def cost_per_1k_tokens(self) -> float:
        """Cost in EUR per 1K tokens for this tier."""
        return {
            ComplexityLevel.SIMPLE: 0.002,
            ComplexityLevel.MODERATE: 0.008,
            ComplexityLevel.COMPLEX: 0.025,
        }[self]


@dataclass
class ClassificationResult:
    """Result of prompt classification."""
    complexity: ComplexityLevel
    confidence: float
    task_type: Optional[str] = None
    domain: Optional[str] = None
    classification_time_ms: float = 0.0
    method: str = "llm"  # "rule", "llm", or "hybrid"
    prompt_hash: str = ""
    features: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        """Convert to dictionary for logging."""
        return {
            "complexity": self.complexity.value,
            "confidence": self.confidence,
            "task_type": self.task_type,
            "domain": self.domain,
            "classification_time_ms": self.classification_time_ms,
            "method": self.method,
            "prompt_hash": self.prompt_hash,
            "features": self.features,
        }


class PromptClassifier:
    """
    Fast prompt classifier using Phi-4 Mini with rule-based fallbacks.

    Classification Pipeline:
    1. Quick rule-based check for obvious cases (~1ms)
    2. Feature extraction for lexical signals (~2ms)
    3. LLM classification via Phi-4 Mini (~10-15ms)
    4. Confidence calibration and final decision
    """

    def __init__(
        self,
        model_client: Any,
        use_rules: bool = True,
        use_features: bool = True,
        default_language: str = "en",
        cache_enabled: bool = True,
    ):
        """
        Initialize the classifier.

        Args:
            model_client: Client for Phi-4 Mini inference
            use_rules: Enable rule-based fast path
            use_features: Enable lexical feature extraction
            default_language: Default language for prompts
            cache_enabled: Enable in-memory classification cache
        """
        self.model_client = model_client
        self.use_rules = use_rules
        self.use_features = use_features
        self.default_language = default_language
        self.cache_enabled = cache_enabled
        self._cache: Dict[str, ClassificationResult] = {}
        self._cache_max_size = 10000

        # Compile regex patterns
        self._simple_patterns = [re.compile(p, re.IGNORECASE) for p in SIMPLE_PATTERNS]
        self._complex_patterns = [re.compile(p, re.IGNORECASE) for p in COMPLEX_PATTERNS]

    def _compute_hash(self, prompt: str) -> str:
        """Compute a hash for the prompt for caching."""
        normalized = prompt.strip().lower()[:500]
        return hashlib.md5(normalized.encode()).hexdigest()[:16]

    def _check_rules(self, prompt: str) -> Optional[Tuple[ComplexityLevel, float]]:
        """
        Quick rule-based classification for obvious cases.

        Returns (complexity, confidence) or None if rules don't match.
        """
        prompt_lower = prompt.strip().lower()

        # Check simple patterns
        for pattern in self._simple_patterns:
            if pattern.search(prompt_lower):
                return (ComplexityLevel.SIMPLE, 0.95)

        # Check complex patterns
        for pattern in self._complex_patterns:
            if pattern.search(prompt_lower):
                return (ComplexityLevel.COMPLEX, 0.90)

        # Length-based heuristics
        word_count = len(prompt.split())
        if word_count <= 5:
            return (ComplexityLevel.SIMPLE, 0.75)
        elif word_count >= 100:
            return (ComplexityLevel.COMPLEX, 0.70)

        return None

    def _extract_features(self, prompt: str) -> Dict[str, Any]:
        """
        Extract lexical features for classification signals.

        Features help calibrate confidence and provide explainability.
        """
        words = prompt.split()
        sentences = re.split(r'[.!?]+', prompt)

        features = {
            "char_count": len(prompt),
            "word_count": len(words),
            "sentence_count": len([s for s in sentences if s.strip()]),
            "avg_word_length": sum(len(w) for w in words) / max(len(words), 1),
            "has_code_markers": bool(re.search(r'```|def |function |class |import ', prompt)),
            "has_question_marks": prompt.count('?'),
            "has_list_markers": bool(re.search(r'^\s*[-*\d]+\.?\s', prompt, re.MULTILINE)),
            "vocabulary_diversity": len(set(words)) / max(len(words), 1),
            "contains_german": bool(re.search(r'\b(der|die|das|und|ist|ein|eine)\b', prompt.lower())),
            "contains_technical": bool(re.search(r'\b(api|json|http|sql|html|css|python|java)\b', prompt.lower())),
        }

        return features

    def _calibrate_confidence(
        self,
        base_confidence: float,
        features: Dict[str, Any],
        complexity: ComplexityLevel,
    ) -> float:
        """Calibrate confidence based on extracted features."""
        confidence = base_confidence

        # Adjust based on feature alignment with complexity
        if complexity == ComplexityLevel.SIMPLE:
            if features["word_count"] > 50:
                confidence -= 0.1
            if features["has_code_markers"]:
                confidence -= 0.2

        elif complexity == ComplexityLevel.COMPLEX:
            if features["has_code_markers"]:
                confidence += 0.05
            if features["word_count"] < 20:
                confidence -= 0.15

        return max(0.0, min(1.0, confidence))

    async def classify(
        self,
        prompt: str,
        language: Optional[str] = None,
        include_task_type: bool = False,
    ) -> ClassificationResult:
        """
        Classify a prompt's complexity level.

        Args:
            prompt: The user prompt to classify
            language: Language hint (en/de)
            include_task_type: Whether to also classify task type

        Returns:
            ClassificationResult with complexity and metadata
        """
        start_time = datetime.now()
        prompt_hash = self._compute_hash(prompt)
        lang = language or self.default_language

        # Check cache first
        if self.cache_enabled and prompt_hash in self._cache:
            cached = self._cache[prompt_hash]
            logger.debug(f"Cache hit for prompt {prompt_hash}")
            return cached

        # Extract features
        features = self._extract_features(prompt) if self.use_features else {}

        # Try rule-based classification first
        if self.use_rules:
            rule_result = self._check_rules(prompt)
            if rule_result:
                complexity, confidence = rule_result
                confidence = self._calibrate_confidence(confidence, features, complexity)

                if confidence >= CONFIDENCE_THRESHOLDS["high"]:
                    result = ClassificationResult(
                        complexity=complexity,
                        confidence=confidence,
                        method="rule",
                        prompt_hash=prompt_hash,
                        features=features,
                        classification_time_ms=(datetime.now() - start_time).total_seconds() * 1000,
                    )
                    self._cache_result(prompt_hash, result)
                    return result

        # Fall back to LLM classification
        try:
            classification_prompt = ClassificationPrompts.get_classifier_prompt(prompt, lang)

            response = await self.model_client.generate(
                prompt=classification_prompt,
                max_tokens=10,
                temperature=0.0,
            )

            # Parse response
            response_text = response.strip().upper()

            if "SIMPLE" in response_text:
                complexity = ComplexityLevel.SIMPLE
            elif "COMPLEX" in response_text:
                complexity = ComplexityLevel.COMPLEX
            else:
                complexity = ComplexityLevel.MODERATE

            # Base confidence from LLM (could be enhanced with logprobs)
            base_confidence = 0.85
            confidence = self._calibrate_confidence(base_confidence, features, complexity)

            # Optionally get task type
            task_type = None
            if include_task_type:
                task_prompt = ClassificationPrompts.get_task_type_prompt(prompt)
                task_response = await self.model_client.generate(
                    prompt=task_prompt,
                    max_tokens=10,
                    temperature=0.0,
                )
                task_type = task_response.strip().upper()

            result = ClassificationResult(
                complexity=complexity,
                confidence=confidence,
                task_type=task_type,
                method="llm",
                prompt_hash=prompt_hash,
                features=features,
                classification_time_ms=(datetime.now() - start_time).total_seconds() * 1000,
            )

        except Exception as e:
            logger.error(f"Classification error: {e}, defaulting to MODERATE")
            result = ClassificationResult(
                complexity=ComplexityLevel.MODERATE,
                confidence=0.5,
                method="fallback",
                prompt_hash=prompt_hash,
                features=features,
                classification_time_ms=(datetime.now() - start_time).total_seconds() * 1000,
            )

        self._cache_result(prompt_hash, result)
        return result

    def _cache_result(self, prompt_hash: str, result: ClassificationResult) -> None:
        """Cache a classification result with LRU eviction."""
        if not self.cache_enabled:
            return

        if len(self._cache) >= self._cache_max_size:
            # Simple eviction: remove oldest 10%
            keys_to_remove = list(self._cache.keys())[:self._cache_max_size // 10]
            for key in keys_to_remove:
                del self._cache[key]

        self._cache[prompt_hash] = result

    def clear_cache(self) -> None:
        """Clear the classification cache."""
        self._cache.clear()

    async def batch_classify(
        self,
        prompts: list[str],
        language: Optional[str] = None,
    ) -> list[ClassificationResult]:
        """
        Classify multiple prompts concurrently.

        Args:
            prompts: List of prompts to classify
            language: Language hint

        Returns:
            List of ClassificationResults
        """
        tasks = [self.classify(prompt, language) for prompt in prompts]
        return await asyncio.gather(*tasks)
