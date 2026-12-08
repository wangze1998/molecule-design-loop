"""SQLite result cache for property providers.

Why the key looks the way it does
---------------------------------
A cached value may be served again only when everything that could change it is
the same. That differs by kind of property:

* geometry-free (RDKit descriptors): canonical isomeric SMILES + provider +
  method + params_hash + tool version. Constitution, stereo and charge are all
  the answer depends on.
* geometry-dependent (xTB): geometry digest + charge + multiplicity + provider +
  method + params_hash + tool version. Two conformers of one molecule share a
  SMILES and an InChIKey and differ in energy, gap and dipole; the InChIKey also
  carries no spin state. Keying these by identity would pin the first conformer
  ever computed and serve it for every later one.

Failures are recorded but, by default, never served: a timeout or an
out-of-memory kill is often transient, and a cached failure would lock a
candidate out of every later round. ``reuse_failed=True`` serves them.

Concurrency: WAL journal and a busy timeout, so two sub-agents writing to the
same stage directory wait for each other instead of failing with
``database is locked``.
"""

from __future__ import annotations

import os
import sqlite3
from datetime import datetime, timezone
from pathlib import Path

from .base import STATUS_OK, digest

CACHE_SCHEMA = "2"
BUSY_TIMEOUT_MS = 30_000

COLUMNS = (
    "cache_key", "identity", "inchikey", "property", "provider", "method",
    "params_hash", "tool_version", "geometry_key", "charge", "multiplicity",
    "value", "status", "detail", "evidence_level", "skill_version",
    "input_xyz", "output_xyz", "extra_json", "recorded_at", "schema",
)


def utc_now() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def cache_key(*, identity: str, prop: str, provider: str, method: str, params_hash: str,
              tool_version: str, geometry_key: str = "", charge="", multiplicity="") -> str:
    """The one place a cache key is built. See the module docstring."""
    if geometry_key:
        basis = ["3d", geometry_key, str(charge), str(multiplicity)]
    else:
        basis = ["2d", identity]
    return digest(basis + [prop, provider, method, params_hash, tool_version])


class ResultCache:
    """Append-mostly store; one row per cache key, newest write wins."""

    def __init__(self, path: str | os.PathLike | None, reuse_failed: bool = False):
        self.path = Path(path) if path else None
        self.reuse_failed = reuse_failed
        self.conn = None
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.conn = sqlite3.connect(str(self.path), timeout=BUSY_TIMEOUT_MS / 1000)
        self.conn.execute("PRAGMA journal_mode=WAL")
        self.conn.execute(f"PRAGMA busy_timeout={BUSY_TIMEOUT_MS}")
        columns = ", ".join(
            f"{c} TEXT PRIMARY KEY" if c == "cache_key" else f"{c} TEXT" for c in COLUMNS
        )
        self.conn.execute(f"CREATE TABLE IF NOT EXISTS results ({columns})")
        self.conn.commit()

    @property
    def enabled(self) -> bool:
        return self.conn is not None

    def get(self, key: str) -> dict | None:
        if not self.conn:
            return None
        row = self.conn.execute(
            f"SELECT {', '.join(COLUMNS)} FROM results WHERE cache_key = ?", (key,)
        ).fetchone()
        if not row:
            return None
        record = dict(zip(COLUMNS, row))
        if record["status"] != STATUS_OK and not self.reuse_failed:
            return None
        return record

    def put(self, key: str, record: dict) -> None:
        if not self.conn:
            return
        values = dict(record)
        values.update(cache_key=key, recorded_at=utc_now(), schema=CACHE_SCHEMA)
        row = tuple("" if values.get(c) is None else str(values.get(c, "")) for c in COLUMNS)
        placeholders = ",".join("?" for _ in COLUMNS)
        self.conn.execute(f"INSERT OR REPLACE INTO results VALUES ({placeholders})", row)
        self.conn.commit()

    def stats(self) -> dict:
        if not self.conn:
            return {"entries": 0, "providers": {}, "statuses": {}}
        total = self.conn.execute("SELECT COUNT(*) FROM results").fetchone()[0]
        by_provider = dict(self.conn.execute(
            "SELECT provider, COUNT(*) FROM results GROUP BY provider").fetchall())
        by_status = dict(self.conn.execute(
            "SELECT status, COUNT(*) FROM results GROUP BY status").fetchall())
        return {"entries": total, "providers": by_provider, "statuses": by_status}

    def purge(self, provider: str | None = None, status: str | None = None) -> int:
        if not self.conn:
            return 0
        clauses, args = [], []
        if provider:
            clauses.append("provider = ?")
            args.append(provider)
        if status:
            clauses.append("status = ?")
            args.append(status)
        where = (" WHERE " + " AND ".join(clauses)) if clauses else ""
        cur = self.conn.execute(f"DELETE FROM results{where}", args)
        self.conn.commit()
        return cur.rowcount

    def close(self) -> None:
        if self.conn:
            self.conn.close()
            self.conn = None
