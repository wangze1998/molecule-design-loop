"""Stub provider: reproducible fabricated numbers so the pipeline runs without QM.

Values are a deterministic function of the canonical SMILES, so a test or a
benchmark gives the same answer on every machine. They are **not evidence**:
the evidence level says so, and the CLI refuses this provider unless
``--allow-stub`` is passed. Never use it in a design round.
"""

from __future__ import annotations

from .base import EVIDENCE_STUB, STATUS_OK, Answer, Provider, digest

# (low, span) for each fabricated property; chosen only so values look like the
# real quantity's order of magnitude, which keeps downstream formatting honest.
SPREAD = {
    "total_energy": (-60.0, 20.0),
    "homo": (-9.0, 3.0),
    "lumo": (-2.0, 3.0),
    "homo_lumo_gap": (1.0, 6.0),
    "dipole": (0.0, 8.0),
}


class StubProvider(Provider):
    name = "stub"
    provides = frozenset(SPREAD) | {"opt_status"}
    requires = frozenset({"smiles"})
    evidence_level = EVIDENCE_STUB
    geometry_dependent = False
    needs_opt_in = True

    @property
    def tool_version(self) -> str:
        return "stub-1"

    def answer(self, row: dict, properties: list[str]) -> Answer:
        identity = row.get("_identity") or row.get("smiles", "")
        values = {}
        for prop in properties:
            if prop == "opt_status":
                values[prop] = ("converged", STATUS_OK, "stub")
                continue
            # Seeded per property, so a value does not depend on which other
            # properties were requested alongside it.
            low, span = SPREAD[prop]
            frac = (int(digest([identity, prop]), 16) % 10_000) / 10_000
            values[prop] = (round(low + span * frac, 4), STATUS_OK, "stub")
        return Answer(values)
