"""
10,000 Prompt Benchmark for Router Evaluation.

This benchmark evaluates:
- Routing accuracy
- Cost savings
- Classification latency
- Quality metrics
"""

import asyncio
import json
import time
import random
from datetime import datetime
from dataclasses import dataclass, field
from typing import List, Dict, Any, Optional
from pathlib import Path

# Sample prompts for benchmarking
SIMPLE_PROMPTS = [
    "Hello!",
    "Hi there",
    "Good morning",
    "Thank you",
    "Yes",
    "No",
    "What time is it?",
    "How are you?",
    "Goodbye",
    "OK",
    "Sure",
    "Got it",
    "Guten Tag",
    "Danke",
    "Ja",
    "Nein",
    "Wie geht es dir?",
    "Auf Wiedersehen",
]

MODERATE_PROMPTS = [
    "Can you summarize the key points of this article?",
    "Translate this paragraph into German",
    "What are the main causes of climate change?",
    "Explain how photosynthesis works",
    "What are the benefits of regular exercise?",
    "Describe the water cycle",
    "What is the difference between DNA and RNA?",
    "Explain the concept of supply and demand",
    "What were the causes of World War I?",
    "How does the immune system work?",
    "Kannst du diesen Text zusammenfassen?",
    "Erkläre mir die Grundlagen der Physik",
    "Was sind die Vorteile von erneuerbaren Energien?",
    "Beschreibe den Wasserkreislauf",
    "Was ist der Unterschied zwischen Mitose und Meiose?",
]

COMPLEX_PROMPTS = [
    "Write a Python function that implements a binary search tree with insert, delete, and search operations. Include proper error handling and documentation.",
    "Analyze the economic implications of quantitative easing policies on inflation and employment, considering both short-term and long-term effects.",
    "Compare and contrast the architectural patterns of microservices versus monolithic applications, discussing scalability, maintainability, and deployment considerations.",
    "Implement a rate limiter using the token bucket algorithm that supports multiple rate limiting tiers and can handle distributed systems.",
    "Design a database schema for a social media platform that needs to handle millions of users, posts, comments, and real-time notifications.",
    "Write a comprehensive guide on implementing OAuth 2.0 authentication flow with refresh tokens, including security best practices.",
    "Develop a machine learning pipeline for sentiment analysis that includes data preprocessing, model training, and deployment strategies.",
    "Create a REST API design document for an e-commerce platform, including endpoints, authentication, pagination, and error handling.",
    "Implementiere einen Sortieralgorithmus in Python und erkläre die Zeitkomplexität",
    "Analysiere die wirtschaftlichen Auswirkungen der Globalisierung auf entwickelte und entwickelnde Länder",
    "Entwerfe eine Datenbankstruktur für eine E-Commerce-Plattform mit Millionen von Produkten",
]


@dataclass
class BenchmarkResult:
    """Result of a single benchmark request."""
    prompt: str
    expected_complexity: str
    actual_complexity: str
    confidence: float
    tier_assigned: str
    classification_time_ms: float
    is_correct: bool
    estimated_cost: float
    baseline_cost: float  # Cost if using large model
    savings: float


@dataclass
class BenchmarkSummary:
    """Summary of benchmark results."""
    total_requests: int
    correct_classifications: int
    accuracy: float
    total_cost: float
    baseline_cost: float
    total_savings: float
    savings_percentage: float
    avg_classification_time_ms: float
    p50_classification_time_ms: float
    p95_classification_time_ms: float
    p99_classification_time_ms: float
    tier_distribution: Dict[str, int]
    complexity_accuracy: Dict[str, float]
    timestamp: str = field(default_factory=lambda: datetime.now().isoformat())


class PromptBenchmark:
    """
    Benchmark runner for evaluating router performance.

    Metrics:
    - Routing accuracy (target: 94%)
    - Cost savings (target: 82%)
    - Classification latency (target: <15ms P99)
    """

    # Cost per 1K tokens by tier (EUR)
    TIER_COSTS = {
        "small": 0.002,
        "medium": 0.008,
        "large": 0.025,
    }

    # Baseline cost (always using large)
    BASELINE_COST_PER_1K = 0.025

    # Average tokens per request
    AVG_TOKENS = 500

    def __init__(
        self,
        classifier=None,
        routing_engine=None,
        num_requests: int = 10000,
    ):
        self.classifier = classifier
        self.routing_engine = routing_engine
        self.num_requests = num_requests
        self.results: List[BenchmarkResult] = []

    def generate_prompts(self) -> List[tuple]:
        """Generate benchmark prompts with expected complexity."""
        prompts = []

        # Distribution: 62% simple, 28% moderate, 10% complex
        simple_count = int(self.num_requests * 0.62)
        moderate_count = int(self.num_requests * 0.28)
        complex_count = self.num_requests - simple_count - moderate_count

        for _ in range(simple_count):
            prompts.append((random.choice(SIMPLE_PROMPTS), "simple"))

        for _ in range(moderate_count):
            prompts.append((random.choice(MODERATE_PROMPTS), "moderate"))

        for _ in range(complex_count):
            prompts.append((random.choice(COMPLEX_PROMPTS), "complex"))

        random.shuffle(prompts)
        return prompts

    async def run_single(self, prompt: str, expected: str) -> BenchmarkResult:
        """Run benchmark for a single prompt."""
        start = time.perf_counter()

        # Classify
        classification = await self.classifier.classify(prompt)
        classification_time = (time.perf_counter() - start) * 1000

        # Route
        decision = self.routing_engine.route(classification)

        # Map complexity to expected tier
        expected_tier = {"simple": "small", "moderate": "medium", "complex": "large"}[expected]
        actual_tier = decision.tier.value
        actual_complexity = classification.complexity.value.lower()

        # Calculate costs
        estimated_cost = (self.AVG_TOKENS / 1000) * self.TIER_COSTS[actual_tier]
        baseline_cost = (self.AVG_TOKENS / 1000) * self.BASELINE_COST_PER_1K
        savings = baseline_cost - estimated_cost

        # Check correctness
        is_correct = actual_complexity == expected

        return BenchmarkResult(
            prompt=prompt[:100],  # Truncate for storage
            expected_complexity=expected,
            actual_complexity=actual_complexity,
            confidence=classification.confidence,
            tier_assigned=actual_tier,
            classification_time_ms=classification_time,
            is_correct=is_correct,
            estimated_cost=estimated_cost,
            baseline_cost=baseline_cost,
            savings=savings,
        )

    async def run(self, batch_size: int = 100) -> BenchmarkSummary:
        """Run the full benchmark."""
        prompts = self.generate_prompts()
        self.results = []

        print(f"Running benchmark with {len(prompts)} prompts...")
        start_time = time.perf_counter()

        # Process in batches
        for i in range(0, len(prompts), batch_size):
            batch = prompts[i:i + batch_size]
            tasks = [self.run_single(p, e) for p, e in batch]
            batch_results = await asyncio.gather(*tasks)
            self.results.extend(batch_results)

            # Progress update
            progress = (i + len(batch)) / len(prompts) * 100
            print(f"Progress: {progress:.1f}%")

        total_time = time.perf_counter() - start_time
        print(f"Benchmark completed in {total_time:.2f}s")

        return self.calculate_summary()

    def calculate_summary(self) -> BenchmarkSummary:
        """Calculate summary statistics."""
        if not self.results:
            raise ValueError("No results to summarize")

        # Accuracy
        correct = sum(1 for r in self.results if r.is_correct)
        accuracy = correct / len(self.results)

        # Costs
        total_cost = sum(r.estimated_cost for r in self.results)
        baseline_cost = sum(r.baseline_cost for r in self.results)
        total_savings = baseline_cost - total_cost
        savings_pct = (total_savings / baseline_cost) * 100 if baseline_cost > 0 else 0

        # Latencies
        latencies = sorted(r.classification_time_ms for r in self.results)
        p50_idx = int(len(latencies) * 0.50)
        p95_idx = int(len(latencies) * 0.95)
        p99_idx = int(len(latencies) * 0.99)

        # Tier distribution
        tier_dist = {"small": 0, "medium": 0, "large": 0}
        for r in self.results:
            tier_dist[r.tier_assigned] += 1

        # Per-complexity accuracy
        complexity_accuracy = {}
        for complexity in ["simple", "moderate", "complex"]:
            relevant = [r for r in self.results if r.expected_complexity == complexity]
            if relevant:
                correct_count = sum(1 for r in relevant if r.is_correct)
                complexity_accuracy[complexity] = correct_count / len(relevant)

        return BenchmarkSummary(
            total_requests=len(self.results),
            correct_classifications=correct,
            accuracy=accuracy,
            total_cost=total_cost,
            baseline_cost=baseline_cost,
            total_savings=total_savings,
            savings_percentage=savings_pct,
            avg_classification_time_ms=sum(r.classification_time_ms for r in self.results) / len(self.results),
            p50_classification_time_ms=latencies[p50_idx],
            p95_classification_time_ms=latencies[p95_idx],
            p99_classification_time_ms=latencies[p99_idx],
            tier_distribution=tier_dist,
            complexity_accuracy=complexity_accuracy,
        )

    def print_report(self, summary: BenchmarkSummary) -> str:
        """Generate a formatted benchmark report."""
        report = f"""
================================================================================
                    COST-CONTROL ROUTER BENCHMARK REPORT
================================================================================

Benchmark Configuration
-----------------------
Total Requests: {summary.total_requests:,}
Timestamp: {summary.timestamp}

Routing Accuracy
----------------
Overall Accuracy: {summary.accuracy * 100:.1f}%
Target: 94.0%
Status: {'PASS' if summary.accuracy >= 0.94 else 'BELOW TARGET'}

Per-Complexity Accuracy:
  Simple:   {summary.complexity_accuracy.get('simple', 0) * 100:.1f}%
  Moderate: {summary.complexity_accuracy.get('moderate', 0) * 100:.1f}%
  Complex:  {summary.complexity_accuracy.get('complex', 0) * 100:.1f}%

Cost Analysis
-------------
Baseline Cost (all-large): €{summary.baseline_cost:.2f}
Actual Cost:               €{summary.total_cost:.2f}
Total Savings:             €{summary.total_savings:.2f}
Savings Percentage:        {summary.savings_percentage:.1f}%
Target: 82.0%
Status: {'PASS' if summary.savings_percentage >= 82.0 else 'BELOW TARGET'}

Tier Distribution
-----------------
Small (8B):   {summary.tier_distribution['small']:,} ({summary.tier_distribution['small']/summary.total_requests*100:.1f}%)
Medium (17B): {summary.tier_distribution['medium']:,} ({summary.tier_distribution['medium']/summary.total_requests*100:.1f}%)
Large (70B):  {summary.tier_distribution['large']:,} ({summary.tier_distribution['large']/summary.total_requests*100:.1f}%)

Classification Latency
----------------------
Average: {summary.avg_classification_time_ms:.2f}ms
P50:     {summary.p50_classification_time_ms:.2f}ms
P95:     {summary.p95_classification_time_ms:.2f}ms
P99:     {summary.p99_classification_time_ms:.2f}ms
Target P99: <15ms
Status: {'PASS' if summary.p99_classification_time_ms < 15 else 'ABOVE TARGET'}

================================================================================
                              OVERALL STATUS
================================================================================
Accuracy:    {'PASS' if summary.accuracy >= 0.94 else 'FAIL'}
Savings:     {'PASS' if summary.savings_percentage >= 82.0 else 'FAIL'}
Latency:     {'PASS' if summary.p99_classification_time_ms < 15 else 'FAIL'}
================================================================================
"""
        return report

    def save_results(self, output_path: str) -> None:
        """Save detailed results to JSON file."""
        data = {
            "results": [
                {
                    "prompt": r.prompt,
                    "expected": r.expected_complexity,
                    "actual": r.actual_complexity,
                    "confidence": r.confidence,
                    "tier": r.tier_assigned,
                    "latency_ms": r.classification_time_ms,
                    "correct": r.is_correct,
                    "cost": r.estimated_cost,
                    "savings": r.savings,
                }
                for r in self.results
            ],
        }

        with open(output_path, "w") as f:
            json.dump(data, f, indent=2)


async def run_benchmark_demo():
    """Run a demo benchmark with mock components."""
    from unittest.mock import MagicMock, AsyncMock
    from src.router.classifier import PromptClassifier, ClassificationResult, ComplexityLevel
    from src.router.decision_engine import RoutingEngine

    # Create mock classifier
    mock_client = MagicMock()

    async def mock_generate(prompt, **kwargs):
        # Simple heuristic for mock
        if len(prompt) < 50:
            return "SIMPLE"
        elif "implement" in prompt.lower() or "write" in prompt.lower():
            return "COMPLEX"
        return "MODERATE"

    mock_client.generate = AsyncMock(side_effect=mock_generate)

    classifier = PromptClassifier(mock_client)
    routing_engine = RoutingEngine()

    # Run benchmark with smaller sample for demo
    benchmark = PromptBenchmark(
        classifier=classifier,
        routing_engine=routing_engine,
        num_requests=1000,  # Smaller for demo
    )

    summary = await benchmark.run(batch_size=50)
    report = benchmark.print_report(summary)
    print(report)

    # Save results
    benchmark.save_results("benchmark_results.json")

    return summary


if __name__ == "__main__":
    asyncio.run(run_benchmark_demo())
