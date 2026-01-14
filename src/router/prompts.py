"""
Classification prompts for the Phi-4 Mini classifier.

These prompts are optimized for fast, accurate complexity classification
with minimal token usage while maintaining high routing accuracy.
"""

from dataclasses import dataclass
from typing import Dict, List


@dataclass
class ClassificationPrompts:
    """Collection of prompts used for classification tasks."""

    # Primary classification prompt - optimized for Phi-4 Mini
    COMPLEXITY_CLASSIFIER: str = """<|system|>
You are a prompt complexity classifier. Analyze the user prompt and classify it into exactly one category.

Categories:
- SIMPLE: Basic greetings, yes/no questions, simple facts, single-step tasks
- MODERATE: Summaries, translations, explanations, multi-step but straightforward tasks
- COMPLEX: Code generation, detailed analysis, creative writing, reasoning chains, technical problems

Output ONLY the category name (SIMPLE, MODERATE, or COMPLEX) with no explanation.
<|end|>
<|user|>
Classify this prompt: {prompt}
<|end|>
<|assistant|>"""

    # German-optimized variant for DE market
    COMPLEXITY_CLASSIFIER_DE: str = """<|system|>
Du bist ein Prompt-Komplexitäts-Klassifizierer. Analysiere die Benutzeranfrage und klassifiziere sie in genau eine Kategorie.

Kategorien:
- SIMPLE: Einfache Begrüßungen, Ja/Nein-Fragen, einfache Fakten, Einzelschritt-Aufgaben
- MODERATE: Zusammenfassungen, Übersetzungen, Erklärungen, mehrstufige aber unkomplizierte Aufgaben
- COMPLEX: Code-Generierung, detaillierte Analysen, kreatives Schreiben, Argumentationsketten, technische Probleme

Gib NUR den Kategorienamen aus (SIMPLE, MODERATE oder COMPLEX) ohne Erklärung.
<|end|>
<|user|>
Klassifiziere diese Anfrage: {prompt}
<|end|>
<|assistant|>"""

    # Task type detection prompt
    TASK_TYPE_CLASSIFIER: str = """<|system|>
Identify the primary task type. Output exactly one of:
GREETING, QA, SUMMARY, TRANSLATION, CODE, ANALYSIS, CREATIVE, MATH, OTHER
<|end|>
<|user|>
{prompt}
<|end|>
<|assistant|>"""

    # Domain detection prompt
    DOMAIN_CLASSIFIER: str = """<|system|>
Identify the domain. Output exactly one of:
GENERAL, TECHNICAL, LEGAL, MEDICAL, FINANCIAL, SCIENTIFIC, OTHER
<|end|>
<|user|>
{prompt}
<|end|>
<|assistant|>"""

    @classmethod
    def get_classifier_prompt(cls, prompt: str, language: str = "en") -> str:
        """Get the appropriate classification prompt based on language."""
        template = (
            cls.COMPLEXITY_CLASSIFIER_DE
            if language.lower() in ("de", "german", "deutsch")
            else cls.COMPLEXITY_CLASSIFIER
        )
        return template.format(prompt=prompt[:500])  # Truncate for efficiency

    @classmethod
    def get_task_type_prompt(cls, prompt: str) -> str:
        """Get the task type classification prompt."""
        return cls.TASK_TYPE_CLASSIFIER.format(prompt=prompt[:500])

    @classmethod
    def get_domain_prompt(cls, prompt: str) -> str:
        """Get the domain classification prompt."""
        return cls.DOMAIN_CLASSIFIER.format(prompt=prompt[:300])


# Keyword-based fast classification rules (bypass LLM for obvious cases)
SIMPLE_PATTERNS: List[str] = [
    r"^(hi|hello|hey|hallo|guten tag|servus)\b",
    r"^(yes|no|ja|nein)\??$",
    r"^what time",
    r"^wie spät",
    r"^thank",
    r"^danke",
    r"^(ok|okay|sure|klar|alles klar)\.?$",
]

COMPLEX_PATTERNS: List[str] = [
    r"\b(implement|code|program|debug|function|class|api)\b",
    r"\b(implementiere|programmiere|funktion|klasse)\b",
    r"\b(analyze|analyse|analysiere|evaluate|bewerte)\b",
    r"\b(step[- ]by[- ]step|schritt für schritt)\b",
    r"\b(compare and contrast|vergleiche)\b",
    r"\b(write a (script|program|code)|schreibe (ein programm|code))\b",
    r"```",  # Code blocks indicate complexity
    r"\b(algorithm|algorithmus)\b",
]

# Task type to complexity mapping
TASK_COMPLEXITY_MAP: Dict[str, str] = {
    "GREETING": "SIMPLE",
    "QA": "MODERATE",
    "SUMMARY": "MODERATE",
    "TRANSLATION": "MODERATE",
    "CODE": "COMPLEX",
    "ANALYSIS": "COMPLEX",
    "CREATIVE": "COMPLEX",
    "MATH": "MODERATE",
    "OTHER": "MODERATE",
}

# Confidence thresholds for routing decisions
CONFIDENCE_THRESHOLDS: Dict[str, float] = {
    "high": 0.85,    # Use classification directly
    "medium": 0.70,  # May need secondary check
    "low": 0.50,     # Default to higher tier
}
