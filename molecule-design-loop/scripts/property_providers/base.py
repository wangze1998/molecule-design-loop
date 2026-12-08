"""Shared definitions for property providers: statuses, evidence levels, digests.

Everything a provider, the cache and the CLI must agree on lives here, so there
is one parse path for a status and one definition of an identity (the rule in
references/xtb-integrity-rules.md: two readers of one artifact must not handle
failures differently).
"""

from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

STATUS_OK = "ok"
STATUS_FAIL = "fail"
STATUS_NOT_RUN = "not_run"
STATUS_UNKNOWN = "unknown"
STATUSES = (STATUS_OK, STATUS_FAIL, STATUS_NOT_RUN, STATUS_UNKNOWN)

EVIDENCE_CALCULATED = "计算模型"
EVIDENCE_STUB = "stub_not_evidence"

# Coordinates are rounded to this many decimals (Å) before hashing, so that the
# same geometry written twice with float noise gets the same key, while any real
# displacement changes it.
GEOMETRY_DECIMALS = 4


class ProviderError(Exception):
    """A request a provider cannot answer, reported rather than guessed."""


def digest(payload) -> str:
    """Stable short hash of any JSON-serialisable payload (keys sorted)."""
    text = json.dumps(payload, sort_keys=True, ensure_ascii=False, default=str)
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def skill_version(start: Path | None = None) -> str:
    """Read `version` from the SKILL.md above this file, or 'unknown'."""
    here = Path(start or __file__).resolve()
    for parent in [here, *here.parents]:
        candidate = parent / "SKILL.md"
        if candidate.is_file():
            match = re.search(r'(?m)^\s*version:\s*"([^"]+)"', candidate.read_text("utf-8"))
            if match:
                return match.group(1)
    return "unknown"


def parse_xyz(text: str) -> tuple[list[str], list[tuple[float, float, float]]]:
    """Symbols and coordinates from XYZ text. Raises ProviderError if malformed."""
    lines = [l for l in text.strip().splitlines()]
    try:
        natoms = int(lines[0].split()[0])
    except (IndexError, ValueError) as exc:
        raise ProviderError(f"malformed XYZ header: {exc}")
    body = lines[2:2 + natoms]
    if len(body) != natoms:
        raise ProviderError(f"XYZ declares {natoms} atoms but has {len(body)} coordinate lines")
    symbols, coords = [], []
    for line in body:
        parts = line.split()
        if len(parts) < 4:
            raise ProviderError(f"malformed XYZ line: {line!r}")
        symbols.append(parts[0])
        coords.append((float(parts[1]), float(parts[2]), float(parts[3])))
    return symbols, coords


def geometry_digest(xyz_text: str) -> str:
    """Hash of element symbols plus coordinates rounded to GEOMETRY_DECIMALS Å.

    This, not the InChIKey, identifies a geometry-dependent result: two
    conformers of one molecule share an InChIKey and differ here.
    """
    symbols, coords = parse_xyz(xyz_text)
    quantised = [
        [sym.capitalize()] + [round(c, GEOMETRY_DECIMALS) + 0.0 for c in xyz]
        for sym, xyz in zip(symbols, coords)
    ]
    return digest(quantised)


def canonical_identity(smiles: str) -> tuple[str, str]:
    """(canonical isomeric SMILES, InChIKey) for a SMILES, via RDKit.

    The canonical SMILES keeps stereochemistry and formal charge, which is why it
    -- not the InChIKey -- keys geometry-free results. The InChIKey is returned
    for readability in the results table. Raises ProviderError if unparseable.
    """
    try:
        from rdkit import Chem, RDLogger
    except ImportError as exc:  # pragma: no cover - import guard
        raise ProviderError(f"RDKit is required to canonicalise a structure: {exc}")
    RDLogger.DisableLog("rdApp.*")
    mol = Chem.MolFromSmiles(smiles or "")
    if mol is None:
        raise ProviderError("unparseable SMILES")
    return Chem.MolToSmiles(mol, isomericSmiles=True), Chem.MolToInchiKey(mol)


class Provider:
    """A source of candidate properties.

    A subclass declares:

    * ``name``            -- registry key and the `provider` column value;
    * ``provides``        -- the property names it can answer;
    * ``requires``        -- input columns every row must carry;
    * ``evidence_level``  -- stamped on every value it returns;
    * ``geometry_dependent`` -- True when its answers belong to one conformer, so
      the cache keys them by geometry rather than by constitution;
    * ``needs_opt_in``    -- True for providers whose numbers are not evidence.

    and implements ``answer(row, properties) -> Answer``.
    """

    name = "base"
    provides: frozenset = frozenset()
    requires: frozenset = frozenset({"smiles"})
    evidence_level = EVIDENCE_CALCULATED
    geometry_dependent = False
    needs_opt_in = False

    def __init__(self, params: dict | None = None):
        self.params = dict(params or {})

    @property
    def method(self) -> str:
        return self.name

    @property
    def tool_version(self) -> str:
        return "n/a"

    @property
    def params_hash(self) -> str:
        return digest(self.params)

    def cache_basis(self, row: dict) -> dict:
        """Extra cache-key fields for a row: geometry_key, charge, multiplicity.

        Empty for geometry-free providers. Must be cheap and deterministic --
        it runs before the cache lookup. Raises ProviderError when the row
        cannot be answered at all.
        """
        return {}

    def answer(self, row: dict, properties: list[str]) -> "Answer":
        raise NotImplementedError


class Answer:
    """What one provider returned for one candidate.

    ``values`` maps property -> (value, status, detail). ``geometry_key`` is the
    digest of the geometry the values belong to ("" for geometry-free answers).
    ``cacheable`` is False when the answer passed no fidelity check and must not
    be reused. ``extra`` carries provider-specific columns (charge, command, raw
    output directory, warnings) for the provider's own round file.
    """

    def __init__(self, values: dict, geometry_key: str = "", cacheable: bool = True,
                 extra: dict | None = None, input_xyz: str = "", output_xyz: str = ""):
        for prop, (value, status, _detail) in values.items():
            if status not in STATUSES:
                raise ValueError(f"{prop}: unknown status {status!r}")
            if status != STATUS_OK and value not in ("", None):
                # The sentinel rule: a failure never carries a number.
                values[prop] = ("", status, _detail)
        self.values = values
        self.geometry_key = geometry_key
        self.cacheable = cacheable
        self.extra = dict(extra or {})
        self.input_xyz = input_xyz
        self.output_xyz = output_xyz

    @classmethod
    def all(cls, properties, status, detail, **kw) -> "Answer":
        """The same non-ok status for every requested property."""
        return cls({p: ("", status, detail) for p in properties}, cacheable=False, **kw)
