"""Deterministic graders. No model judges another model here."""

from __future__ import annotations

import json
import re
import sqlite3
import subprocess
import sys
import tempfile
from typing import Any

FENCE = re.compile(r"```[a-zA-Z0-9]*[ \t]*\n(.*?)```", re.DOTALL)
ANSWER_LINE = re.compile(r"^[ \t>*_#]*ANSWER:[ \t*_]*(.*?)[ \t*_]*$", re.MULTILINE)
CODE_TIMEOUT_SECONDS = 10


def final_answer(output: str) -> str | None:
    lines = ANSWER_LINE.findall(output)
    return lines[-1].strip().strip("`").strip() if lines else None


def code_block(output: str) -> str | None:
    blocks = FENCE.findall(output)
    return max(blocks, key=len) if blocks else None


def normalise(value: str) -> str:
    value = re.sub(r"\s*,\s*", ", ", value.strip().strip("\"'.").strip())
    return re.sub(r"\s+", " ", value).casefold()


def grade(output: str, check: dict[str, Any]) -> tuple[bool, str]:
    """Return (passed, short explanation)."""
    kind = check["type"]
    if kind == "json":
        return _grade_json(output, check["value"])
    if kind in ("python", "sql"):
        code = code_block(output)
        if code is None:
            return False, "no code block"
        return _run_python(code, check["tests"]) if kind == "python" else _run_sql(code, check)
    answer = final_answer(output)
    if answer is None:
        return False, "no ANSWER line"
    if kind == "text":
        # Case matters only where the expected answer is itself all upper case.
        exact_case = all(a.isupper() for a in check["accepted"])
        ok = (
            answer.strip("\"'") in check["accepted"]
            if exact_case
            else normalise(answer) in {normalise(a) for a in check["accepted"]}
        )
        return ok, f"answered {answer!r}"
    if kind == "number":
        found = re.fullmatch(
            r"\D{0,3}(-?\d[\d, ]*(?:\.\d+)?)\D{0,8}", answer.replace("\u2212", "-")
        )
        if not found:
            return False, f"not a single number: {answer!r}"
        negative = answer.replace("\u2212", "-").lstrip().startswith("-")
        value = float(re.sub(r"[, ]", "", found.group(1)).lstrip("-"))
        value = -value if negative else value
        return abs(value - check["value"]) < 0.005, f"answered {answer!r}"
    if kind == "sentence":
        words = answer.strip().rstrip(".!?").split()
        ok = (
            len(words) == check["words"]
            and all(w in answer.lower() for w in check["contains"])
            and not any(c in answer.lower() for c in check["forbidden"])
        )
        return ok, f"{len(words)} words: {answer!r}"
    if kind == "acrostic":
        words = answer.strip().rstrip(".").lower().split()
        ok = (
            "".join(w[0] for w in words) == check["letters"]
            and all(w.isalpha() and len(w) >= check["min_length"] for w in words)
            and len(set(words)) == len(words)
        )
        return ok, f"answered {answer!r}"
    raise ValueError(f"unknown check type {kind}")


def _grade_json(output: str, expected: Any) -> tuple[bool, str]:
    try:
        value = json.loads(output)
    except json.JSONDecodeError:
        return False, "not valid JSON"
    return value == expected, "matches" if value == expected else f"got {json.dumps(value)[:200]}"


def _run_python(code: str, tests: list[str]) -> tuple[bool, str]:
    """Run model-written code in a separate, isolated interpreter with a time limit.

    This limits accidents. It is not a security sandbox, so run the benchmark in a container
    when the model is not trusted.
    """
    program = code + "\n\n" + "\n".join(tests) + "\nprint('all tests passed')\n"
    with tempfile.TemporaryDirectory() as folder:
        try:
            done = subprocess.run(
                [sys.executable, "-I", "-c", program],
                cwd=folder,
                env={},
                capture_output=True,
                text=True,
                timeout=CODE_TIMEOUT_SECONDS,
                check=False,
            )
        except subprocess.TimeoutExpired:
            return False, "timed out"
    if done.returncode == 0 and done.stdout.endswith("all tests passed\n"):
        return True, "all tests passed"
    return False, (done.stderr.strip().splitlines() or ["tests did not finish"])[-1][:200]


def _run_sql(query: str, check: dict[str, Any]) -> tuple[bool, str]:
    db = sqlite3.connect(":memory:")
    try:
        db.executescript(check["setup"])
        rows = [list(row) for row in db.execute(query).fetchall()]
    except (sqlite3.Error, sqlite3.Warning) as error:
        return False, f"SQL error: {error}"
    finally:
        db.close()
    return rows == check["rows"], "rows match" if rows == check["rows"] else f"got {rows}"[:200]
