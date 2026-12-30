"""How often would the semantic cache return a wrong answer? Runs locally, no model endpoint.

uv run --extra semantic python bench/semantic.py
"""

from __future__ import annotations

import itertools
import json
from datetime import UTC, datetime
from pathlib import Path

from llm_gateway.cache import cosine, differs_in_detail, load_embedder
from llm_gateway.config import CacheSection

HERE = Path(__file__).parent
THRESHOLDS = (0.80, 0.85, 0.90, 0.95, 0.97)


def main() -> None:
    model = CacheSection().embedding_model
    embed = load_embedder(model)
    pairs = json.loads((HERE / "semantic_pairs.json").read_text(encoding="utf-8"))
    scored = [
        {
            "split": split,
            "a": a,
            "b": b,
            "same_answer": kind == "same",
            "similarity": round(cosine(embed(a), embed(b)), 4),
            "blocked_by_detail_check": differs_in_detail(a, b),
        }
        for split in ("dev", "test")
        for kind in ("same", "different")
        for a, b in pairs[split][kind]
    ]
    table = []
    for split, limit, check in itertools.product(("dev", "test"), THRESHOLDS, (False, True)):
        hits = [
            p
            for p in scored
            if p["split"] == split
            and p["similarity"] >= limit
            and not (check and p["blocked_by_detail_check"])
        ]
        table.append(
            {
                "split": split,
                "same_pairs": len(pairs[split]["same"]),
                "different_pairs": len(pairs[split]["different"]),
                "threshold": limit,
                "detail_check": check,
                "useful_hits": sum(p["same_answer"] for p in hits),
                "wrong_hits": sum(not p["same_answer"] for p in hits),
            }
        )
    result = {
        "date": datetime.now(UTC).date().isoformat(),
        "embedding_model": model,
        "table": table,
        "pairs": scored,
    }
    text = json.dumps(result, indent=1, ensure_ascii=False)
    (HERE / "results" / "semantic.json").write_text(text + "\n", encoding="utf-8")
    print("split  threshold  detail check  useful hits  wrong hits")
    for row in table:
        check = "yes" if row["detail_check"] else "no"
        useful = f"{row['useful_hits']} of {row['same_pairs']}"
        wrong = f"{row['wrong_hits']} of {row['different_pairs']}"
        print(f"{row['split']:5} {row['threshold']:10} {check:>13} {useful:>12} {wrong:>11}")


if __name__ == "__main__":
    main()
