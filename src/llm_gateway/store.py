"""SQLite storage for gateway keys, budgets, cached answers and the decision log.

Calls are synchronous on purpose: each one is a tiny local transaction, and settling a budget must
still work while a request is being cancelled. Money is stored as whole billionths of a dollar.
"""

from __future__ import annotations

import hashlib
import json
import secrets
import sqlite3
import threading
import time
from collections.abc import Callable, Iterator
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

SCHEMA = """
CREATE TABLE IF NOT EXISTS keys (
    id TEXT PRIMARY KEY, name TEXT NOT NULL, secret_hash TEXT NOT NULL UNIQUE,
    monthly_budget INTEGER NOT NULL, active INTEGER NOT NULL DEFAULT 1, created_at REAL NOT NULL
);
CREATE TABLE IF NOT EXISTS spend (
    key_id TEXT NOT NULL REFERENCES keys(id), month TEXT NOT NULL, amount INTEGER NOT NULL,
    PRIMARY KEY (key_id, month)
);
CREATE TABLE IF NOT EXISTS reservations (
    id TEXT PRIMARY KEY, key_id TEXT NOT NULL REFERENCES keys(id), amount INTEGER NOT NULL,
    expires_at REAL NOT NULL
);
CREATE INDEX IF NOT EXISTS reservations_key ON reservations(key_id);
CREATE TABLE IF NOT EXISTS cache (
    key TEXT PRIMARY KEY, scope TEXT NOT NULL, expires_at REAL NOT NULL, tier TEXT NOT NULL,
    body TEXT NOT NULL, prompt TEXT, embedding BLOB
);
CREATE INDEX IF NOT EXISTS cache_scope ON cache(scope);
CREATE TABLE IF NOT EXISTS decisions (
    id TEXT PRIMARY KEY, key_id TEXT NOT NULL, created_at REAL NOT NULL, entry TEXT NOT NULL
);
CREATE INDEX IF NOT EXISTS decisions_key ON decisions(key_id, created_at);
"""


@dataclass(frozen=True)
class GatewayKey:
    id: str
    name: str
    monthly_budget: int


@dataclass(frozen=True)
class Usage:
    budget: int
    spent: int
    reserved: int


@dataclass(frozen=True)
class CachedAnswer:
    body: dict[str, Any]
    tier: str
    prompt: str | None = None
    embedding: bytes | None = None


class BudgetExceededError(Exception):
    def __init__(self, usage: Usage, needed: int) -> None:
        super().__init__("budget exceeded")
        self.usage = usage
        self.needed = needed


def hash_secret(secret: str) -> str:
    # Keys are 256-bit random strings, so a plain fast hash is enough. No salt or stretching needed.
    return hashlib.sha256(secret.encode()).hexdigest()


class Store:
    def __init__(self, path: str, clock: Callable[[], float] = time.time) -> None:
        self._clock = clock
        self._lock = threading.Lock()
        self._db = sqlite3.connect(path, check_same_thread=False, isolation_level=None, timeout=10)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.executescript(SCHEMA)

    def close(self) -> None:
        self._db.close()

    @contextmanager
    def _transaction(self) -> Iterator[sqlite3.Connection]:
        """BEGIN IMMEDIATE takes the write lock first, so check-then-write is safe everywhere."""
        with self._lock:
            self._db.execute("BEGIN IMMEDIATE")
            try:
                yield self._db
            except BaseException:
                self._db.execute("ROLLBACK")
                raise
            self._db.execute("COMMIT")

    def _month(self) -> str:
        return datetime.fromtimestamp(self._clock(), UTC).strftime("%Y-%m")

    # --- keys -------------------------------------------------------------------------------

    def create_key(self, name: str, budget: int, secret: str | None = None) -> tuple[str, str]:
        """Return (key id, secret). The secret is stored only as a hash."""
        secret = secret or f"gw_{secrets.token_urlsafe(32)}"
        key_id = f"key_{secrets.token_hex(6)}"
        with self._transaction() as db:
            db.execute(
                "INSERT INTO keys (id, name, secret_hash, monthly_budget, created_at) "
                "VALUES (?, ?, ?, ?, ?)",
                (key_id, name, hash_secret(secret), budget, self._clock()),
            )
        return key_id, secret

    def find_key(self, secret: str) -> GatewayKey | None:
        with self._lock:
            row = self._db.execute(
                "SELECT id, name, monthly_budget FROM keys WHERE secret_hash = ? AND active = 1",
                (hash_secret(secret),),
            ).fetchone()
        return GatewayKey(*row) if row else None

    def list_keys(self) -> list[tuple[str, str, bool, Usage]]:
        with self._lock:
            rows = self._db.execute(
                "SELECT id, name, active FROM keys ORDER BY created_at"
            ).fetchall()
            return [(k, name, bool(active), self._usage(self._db, k)) for k, name, active in rows]

    def revoke_key(self, key_id: str) -> bool:
        with self._transaction() as db:
            return db.execute("UPDATE keys SET active = 0 WHERE id = ?", (key_id,)).rowcount == 1

    # --- budgets ----------------------------------------------------------------------------

    def _usage(self, db: sqlite3.Connection, key_id: str) -> Usage:
        row = db.execute(
            "SELECT monthly_budget,"
            " COALESCE((SELECT amount FROM spend WHERE key_id = k.id AND month = ?), 0),"
            " COALESCE((SELECT SUM(amount) FROM reservations"
            "           WHERE key_id = k.id AND expires_at > ?), 0)"
            " FROM keys k WHERE id = ?",
            (self._month(), self._clock(), key_id),
        ).fetchone()
        return Usage(*row)

    def usage(self, key_id: str) -> Usage:
        with self._lock:
            return self._usage(self._db, key_id)

    def reserve(self, key_id: str, amount: int, lifetime_seconds: float) -> str:
        """Hold the worst-case cost of one upstream call, or raise BudgetExceededError.

        A reservation left behind by a crashed process stops counting after its lifetime.
        """
        reservation = secrets.token_hex(12)
        now = self._clock()
        with self._transaction() as db:
            db.execute("DELETE FROM reservations WHERE expires_at <= ?", (now,))
            usage = self._usage(db, key_id)
            if usage.spent + usage.reserved + amount > usage.budget:
                raise BudgetExceededError(usage, amount)
            db.execute(
                "INSERT INTO reservations VALUES (?, ?, ?, ?)",
                (reservation, key_id, amount, now + lifetime_seconds),
            )
        return reservation

    def settle(self, reservation: str, key_id: str, actual: int) -> None:
        """Replace a reservation by what the call really cost."""
        with self._transaction() as db:
            db.execute("DELETE FROM reservations WHERE id = ?", (reservation,))
            if actual:
                db.execute(
                    "INSERT INTO spend VALUES (?, ?, ?) ON CONFLICT (key_id, month) "
                    "DO UPDATE SET amount = amount + excluded.amount",
                    (key_id, self._month(), actual),
                )

    # --- cache ------------------------------------------------------------------------------

    def cache_get(self, key: str) -> CachedAnswer | None:
        with self._lock:
            row = self._db.execute(
                "SELECT body, tier FROM cache WHERE key = ? AND expires_at > ?",
                (key, self._clock()),
            ).fetchone()
        return CachedAnswer(json.loads(row[0]), row[1]) if row else None

    def cache_scope(self, scope: str, limit: int = 500) -> list[CachedAnswer]:
        """Recent answers that carry an embedding and share everything but the last user message."""
        with self._lock:
            rows = self._db.execute(
                "SELECT body, tier, prompt, embedding FROM cache WHERE scope = ? "
                "AND expires_at > ? AND embedding IS NOT NULL ORDER BY expires_at DESC LIMIT ?",
                (scope, self._clock(), limit),
            ).fetchall()
        return [CachedAnswer(json.loads(b), t, p, e) for b, t, p, e in rows]

    def cache_put(self, key: str, scope: str, answer: CachedAnswer, ttl_seconds: int) -> None:
        now = self._clock()
        with self._transaction() as db:
            db.execute("DELETE FROM cache WHERE expires_at <= ?", (now,))
            db.execute(
                "INSERT OR REPLACE INTO cache VALUES (?, ?, ?, ?, ?, ?, ?)",
                (
                    key,
                    scope,
                    now + ttl_seconds,
                    answer.tier,
                    json.dumps(answer.body, ensure_ascii=False),
                    answer.prompt,
                    answer.embedding,
                ),
            )

    # --- decision log -----------------------------------------------------------------------

    def log_decision(self, request_id: str, key_id: str, entry: dict[str, Any]) -> None:
        with self._transaction() as db:
            db.execute(
                "INSERT INTO decisions VALUES (?, ?, ?, ?)",
                (request_id, key_id, self._clock(), json.dumps(entry, ensure_ascii=False)),
            )

    def decisions(self, key_id: str, limit: int) -> list[dict[str, Any]]:
        with self._lock:
            rows = self._db.execute(
                "SELECT id, created_at, entry FROM decisions WHERE key_id = ? "
                "ORDER BY created_at DESC, rowid DESC LIMIT ?",
                (key_id, limit),
            ).fetchall()
        return [
            {"id": i, "created_at": datetime.fromtimestamp(t, UTC).isoformat(), **json.loads(e)}
            for i, t, e in rows
        ]
