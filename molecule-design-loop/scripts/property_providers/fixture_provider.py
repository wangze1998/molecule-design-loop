"""Fixture provider: reported values from a static, cited table. Read-only.

Why this exists
---------------
Every other provider computes. This one looks up a value someone measured and
published, so that a benchmark or a sanity check can compare a computed proxy
against something that is not itself a computation (RESEARCH_RULES: verify a
model with an independent quantity, never with its own output).

The table is a CSV with one row per (structure, property):

    smiles,property,value,unit,source,verified
    c1ccccc1,logp_exp,2.13,log units,<DOI or full citation>,no

* ``source`` is mandatory. A row without one is refused, not served.
* ``verified`` says whether someone checked the value against the original
  publication. ``no`` rows are still served, but every value carries
  ``未核原文`` (not checked against the source) in its detail, so the flag
  travels with the number into every downstream table.
* Rows match on canonical isomeric SMILES, so any spelling of the structure
  finds its row.

Evidence level is ``论文时期结论`` (a published claim, not a measurement made in
this project). Values never become ``实测``: that level belongs to
``ROUND_N_EXPERIMENT_RESULTS.csv``.

The tool version is a digest of the table's contents, so editing the table
invalidates every cached value read from it.
"""

from __future__ import annotations

import csv
from pathlib import Path

from .base import (STATUS_NOT_RUN, STATUS_OK, Answer, Provider, ProviderError,
                   canonical_identity, digest)

EVIDENCE_LITERATURE = "论文时期结论"
REQUIRED_COLUMNS = ("smiles", "property", "value", "source", "verified")


class FixtureProvider(Provider):
    name = "fixture"
    requires = frozenset({"smiles"})
    evidence_level = EVIDENCE_LITERATURE
    geometry_dependent = False

    def __init__(self, params: dict | None = None, *, path: str | Path | None = None):
        super().__init__(params)
        self.path = Path(path) if path else None
        self.table: dict[tuple[str, str], dict] = {}
        self._digest = "no-table"
        if self.path is not None:
            self._load()
        # `provides` is per instance: it is whatever the table holds.
        self.provides = frozenset(prop for _, prop in self.table)

    def _load(self) -> None:
        if not self.path.is_file():
            raise ProviderError(f"fixture table not found: {self.path}")
        text = self.path.read_text("utf-8")
        self._digest = "fixture-" + digest(text)
        rows = list(csv.DictReader(text.splitlines()))
        if rows:
            missing = [c for c in REQUIRED_COLUMNS if c not in rows[0]]
            if missing:
                raise ProviderError(f"fixture table lacks column(s): {', '.join(missing)}")
        for index, row in enumerate(rows, start=2):
            if not (row.get("source") or "").strip():
                raise ProviderError(f"fixture row {index} has no source; refusing the table")
            try:
                identity, _ = canonical_identity(row["smiles"])
                value = float(row["value"])
            except (ProviderError, ValueError) as exc:
                raise ProviderError(f"fixture row {index}: {exc}")
            key = (identity, row["property"].strip())
            if key in self.table:
                raise ProviderError(f"fixture row {index} duplicates {key[1]} for {row['smiles']}")
            self.table[key] = {
                "value": value,
                "unit": (row.get("unit") or "").strip(),
                "source": row["source"].strip(),
                "verified": (row.get("verified") or "").strip().lower() in ("yes", "true", "1"),
            }

    @property
    def method(self) -> str:
        return f"fixture:{self.path.name}" if self.path else "fixture"

    @property
    def tool_version(self) -> str:
        return self._digest

    def answer(self, row: dict, properties: list[str]) -> Answer:
        identity = row.get("_identity")
        if not identity:
            identity, _ = canonical_identity(row.get("smiles", ""))
        values = {}
        for prop in properties:
            entry = self.table.get((identity, prop))
            if entry is None:
                values[prop] = ("", STATUS_NOT_RUN, "no fixture value for this structure")
                continue
            flag = "" if entry["verified"] else "未核原文; "
            unit = f" {entry['unit']}" if entry["unit"] else ""
            values[prop] = (entry["value"], STATUS_OK, f"{flag}{entry['source']}{unit}")
        return Answer(values)
