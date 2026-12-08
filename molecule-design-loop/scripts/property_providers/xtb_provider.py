"""GFN-xTB provider: one embedded conformer, optimised or single-point.

What it checks before a value may be cached
-------------------------------------------
A converged optimisation is not yet a usable result. xTB will happily migrate a
proton, open a strained ring or break a weak bond and report a converged energy
for the new species. That energy then belongs to a different molecule, and if it
is cached it re-enters every later round under the original candidate's name.
So a value is cacheable only when all of these hold:

1. the process exited 0 and, for an optimisation, the output says the geometry
   optimisation converged;
2. the total charge equals the formal charge of the SMILES, and the
   multiplicity is consistent with the electron count (both checked *before*
   running, so a mislabelled ion never reaches xTB);
3. the bond graph perceived from the optimised geometry equals the SMILES bond
   graph (with explicit hydrogens).

If the graph perceived from the *input* geometry already disagrees with the
SMILES graph, perception is unreliable for this molecule (unusual bonding,
hypervalence): the values are returned with ``geometry_warning`` set and are
never cached. A changed graph after optimisation is a failure.

Run layout
----------
Each job runs in ``<jobs_dir>/<candidate>/<geometry_key[:12]>/`` and keeps its
input, optimised geometry and full stdout, so a reviewer can open the raw
output (``raw_output_dir`` in ROUND_N_XTB_RESULTS.csv). Every job has its own
timeout; one stuck molecule cannot stall the batch, and because results are
written to the cache as each job finishes, re-running after an interruption
resumes rather than restarts.
"""

from __future__ import annotations

import re
import shutil
import subprocess
from pathlib import Path

from .base import (EVIDENCE_CALCULATED, STATUS_FAIL, STATUS_NOT_RUN, STATUS_OK,
                   STATUS_UNKNOWN, Answer, Provider, ProviderError, digest,
                   geometry_digest)

NUMERIC = ("total_energy", "homo", "lumo", "homo_lumo_gap", "dipole")


def parse_xtb_output(text: str) -> dict:
    """The numbers we record, parsed as numbers (never sliced at a fixed width).

    Where xTB prints a quantity more than once (initial and final SCC), the last
    occurrence wins. A quantity not found is None, never 0.
    """
    out: dict = {k: None for k in NUMERIC}
    for match in re.finditer(r"TOTAL ENERGY\s+(-?\d+\.\d+)", text):
        out["total_energy"] = float(match.group(1))
    for match in re.finditer(r"HOMO-LUMO GAP\s+(-?\d+\.\d+)", text):
        out["homo_lumo_gap"] = float(match.group(1))
    for line in text.splitlines():
        if "(HOMO)" in line or "(LUMO)" in line:
            numbers = re.findall(r"-?\d+\.\d+", line)
            if numbers:
                out["homo" if "(HOMO)" in line else "lumo"] = float(numbers[-1])
    # The dipole magnitude is the 4th number on the `full:` line of the
    # `molecular dipole:` block. The quadrupole block that follows also has a
    # `full:` line (6 numbers); taking the last `full:` in the file reads its zz
    # component instead, which is how a benzene once got a dipole of -2.8 D.
    for block in re.finditer(r"molecular dipole:(.*?)(?:molecular quadrupole|\n\s*\n)", text, re.S):
        for line in block.group(1).splitlines():
            if line.strip().startswith("full:"):
                numbers = re.findall(r"-?\d+\.\d+", line)
                if len(numbers) == 4:
                    out["dipole"] = abs(float(numbers[3]))
    if out["homo_lumo_gap"] is None and out["homo"] is not None and out["lumo"] is not None:
        out["homo_lumo_gap"] = round(out["lumo"] - out["homo"], 4)
    return out


def optimisation_converged(text: str) -> bool:
    return "GEOMETRY OPTIMIZATION CONVERGED" in text.upper()


def perceive_bonds(xyz_text: str, charge: int = 0) -> set:
    """Bond set {frozenset(i, j)} perceived from coordinates alone."""
    from rdkit import Chem
    from rdkit.Chem import rdDetermineBonds

    mol = Chem.MolFromXYZBlock(xyz_text)
    if mol is None:
        raise ProviderError("could not read XYZ for bond perception")
    rdDetermineBonds.DetermineConnectivity(mol, charge=charge)
    return {frozenset((b.GetBeginAtomIdx(), b.GetEndAtomIdx())) for b in mol.GetBonds()}


def graph_bonds(mol) -> set:
    return {frozenset((b.GetBeginAtomIdx(), b.GetEndAtomIdx())) for b in mol.GetBonds()}


def describe_change(expected: set, found: set, symbols: list[str]) -> str:
    def label(pair):
        i, j = sorted(pair)
        return f"{symbols[i]}{i + 1}-{symbols[j]}{j + 1}"
    lost = sorted(label(p) for p in expected - found)
    gained = sorted(label(p) for p in found - expected)
    parts = []
    if lost:
        parts.append("lost " + ", ".join(lost[:6]) + (" …" if len(lost) > 6 else ""))
    if gained:
        parts.append("gained " + ", ".join(gained[:6]) + (" …" if len(gained) > 6 else ""))
    return "; ".join(parts)


class XTBProvider(Provider):
    name = "xtb"
    provides = frozenset(NUMERIC) | {"opt_status"}
    requires = frozenset({"smiles"})
    evidence_level = EVIDENCE_CALCULATED
    geometry_dependent = True

    # Settings that change the answer go into params (and so into the cache key).
    # Settings that only change how the job is run (binary, where, how long) do not.
    DEFAULTS = {
        "gfn": 2,
        "opt": "normal",          # None for a single point; "tight" etc. for xtb --opt LEVEL
        "solvent": None,          # ALPB solvent name, e.g. "water"; None for gas phase
        "embedder": "ETKDGv3",
        "embed_seed": 61453,
        "n_conformers": 1,
        "preopt": "MMFF94",
        "preopt_max_iters": 500,
    }

    def __init__(self, params: dict | None = None, *, binary: str | None = None,
                 jobs_dir: str | Path | None = None, timeout: float = 1800.0):
        merged = dict(self.DEFAULTS)
        merged.update(params or {})
        super().__init__(merged)
        self.binary = binary if binary is not None else shutil.which("xtb")
        self.jobs_dir = Path(jobs_dir) if jobs_dir else None
        self.timeout = timeout
        self._version: str | None = None
        self._prepared: dict = {}

    @property
    def method(self) -> str:
        level = f"GFN{self.params['gfn']}-xTB"
        level += f"/opt-{self.params['opt']}" if self.params["opt"] else "/sp"
        if self.params["solvent"]:
            level += f"/ALPB({self.params['solvent']})"
        return level

    @property
    def tool_version(self) -> str:
        if self._version is None:
            self._version = "unavailable"
            if self.binary:
                try:
                    proc = subprocess.run([self.binary, "--version"], capture_output=True,
                                          text=True, timeout=60)
                    match = re.search(r"xtb version\s+(\S+)(?:\s+\((\w+)\))?",
                                      proc.stdout + proc.stderr)
                    if match:
                        self._version = "xtb-" + match.group(1) + (
                            f"+{match.group(2)}" if match.group(2) else "")
                except (OSError, subprocess.SubprocessError):
                    pass
        return self._version

    # ------------------------------------------------------------------ inputs

    def electronic_state(self, row: dict, mol) -> tuple[int, int]:
        """(charge, multiplicity) from the SMILES, cross-checked with the row.

        Raises ProviderError on a contradiction, so a mislabelled ion or an
        impossible spin state never reaches xTB.
        """
        from rdkit import Chem

        formal = Chem.GetFormalCharge(mol)
        given = (row.get("charge") or "").strip()
        if given:
            try:
                given_charge = int(float(given))
            except ValueError:
                raise ProviderError(f"charge column {given!r} is not an integer")
            if given_charge != formal:
                raise ProviderError(
                    f"charge column says {given_charge} but the SMILES has formal charge {formal}")
        radicals = sum(a.GetNumRadicalElectrons() for a in mol.GetAtoms())
        given_mult = (row.get("multiplicity") or "").strip()
        if given_mult:
            try:
                multiplicity = int(float(given_mult))
            except ValueError:
                raise ProviderError(f"multiplicity column {given_mult!r} is not an integer")
        else:
            multiplicity = radicals + 1
        if multiplicity < 1:
            raise ProviderError(f"multiplicity {multiplicity} is impossible")
        electrons = sum(a.GetAtomicNum() for a in Chem.AddHs(mol).GetAtoms()) - formal
        if (electrons - (multiplicity - 1)) % 2:
            raise ProviderError(
                f"multiplicity {multiplicity} is inconsistent with {electrons} electrons")
        return formal, multiplicity

    def embed(self, mol) -> tuple[str, object]:
        """ETKDG + MMFF pre-optimisation at the recorded seed. Returns (xyz, molH)."""
        from rdkit import Chem
        from rdkit.Chem import AllChem

        molh = Chem.AddHs(mol)
        params = AllChem.ETKDGv3()
        params.randomSeed = int(self.params["embed_seed"])
        if AllChem.EmbedMolecule(molh, params) != 0:
            raise ProviderError("ETKDG embedding failed")
        if self.params.get("preopt") == "MMFF94":
            if AllChem.MMFFHasAllMoleculeParams(molh):
                AllChem.MMFFOptimizeMolecule(molh, maxIters=int(self.params["preopt_max_iters"]))
            else:
                AllChem.UFFOptimizeMolecule(molh, maxIters=int(self.params["preopt_max_iters"]))
        return Chem.MolToXYZBlock(molh), molh

    # ------------------------------------------------------------------ answer

    def prepare(self, row: dict) -> dict:
        """Electronic state and input geometry for a row, memoised.

        Cheap and deterministic (no xTB call), so the CLI can build the cache key
        -- which needs the geometry digest -- before deciding whether to run.
        Raises ProviderError on anything that would make the run meaningless.
        """
        external = (row.get("geometry_xyz") or "").strip()
        memo_key = (row.get("smiles", ""), external, (row.get("charge") or "").strip(),
                    (row.get("multiplicity") or "").strip())
        if memo_key in self._prepared:
            cached = self._prepared[memo_key]
            if isinstance(cached, ProviderError):
                raise cached
            return cached
        try:
            prepared = self._prepare(row, external)
        except ProviderError as exc:
            self._prepared[memo_key] = exc
            raise
        self._prepared[memo_key] = prepared
        return prepared

    def _prepare(self, row: dict, external: str) -> dict:
        try:
            from rdkit import Chem, RDLogger
        except ImportError as exc:  # pragma: no cover - import guard
            raise ProviderError(f"RDKit is required for the xtb provider: {exc}")
        RDLogger.DisableLog("rdApp.*")
        mol = Chem.MolFromSmiles(row.get("smiles", ""))
        if mol is None:
            raise ProviderError("unparseable SMILES")
        charge, multiplicity = self.electronic_state(row, mol)
        if external:
            path = Path(external)
            if not path.is_file():
                raise ProviderError(f"geometry_xyz file not found: {external}")
            input_xyz, molh = path.read_text("utf-8"), None
            source = f"external:{path.name}"
        else:
            input_xyz, molh = self.embed(mol)
            source = (f"{self.params['embedder']} seed {self.params['embed_seed']}"
                      f" + {self.params['preopt']}")
        return {
            "charge": charge, "multiplicity": multiplicity, "input_xyz": input_xyz,
            "molh": molh, "geometry_key": geometry_digest(input_xyz), "source": source,
        }

    def cache_basis(self, row: dict) -> dict:
        prepared = self.prepare(row)
        return {key: prepared[key] for key in ("geometry_key", "charge", "multiplicity")}

    def answer(self, row: dict, properties: list[str]) -> Answer:
        try:
            prepared = self.prepare(row)
        except ProviderError as exc:
            return Answer.all(properties, STATUS_FAIL, str(exc))
        charge, multiplicity = prepared["charge"], prepared["multiplicity"]
        input_xyz, molh = prepared["input_xyz"], prepared["molh"]
        geometry_key = prepared["geometry_key"]
        extra = {"charge": charge, "multiplicity": multiplicity,
                 "xtb_input_geometry_source": prepared["source"]}

        if not self.binary:
            return Answer.all(properties, STATUS_NOT_RUN, "xtb binary not found",
                              extra=extra, input_xyz=input_xyz)

        job = self._job_dir(row, geometry_key)
        (job / "input.xyz").write_text(input_xyz, encoding="utf-8")
        cmd = [self.binary, "input.xyz", "--gfn", str(self.params["gfn"]),
               "--chrg", str(charge), "--uhf", str(multiplicity - 1)]
        if self.params["opt"]:
            cmd += ["--opt", str(self.params["opt"])]
        if self.params["solvent"]:
            cmd += ["--alpb", str(self.params["solvent"])]
        extra["xtb_command"] = " ".join(["xtb", *cmd[1:]])
        extra["raw_output_dir"] = str(job)

        try:
            proc = subprocess.run(cmd, cwd=job, capture_output=True, text=True,
                                  timeout=self.timeout)
        except subprocess.TimeoutExpired:
            return Answer.all(properties, STATUS_FAIL, f"timeout after {self.timeout:.0f} s",
                              geometry_key=geometry_key, extra=extra, input_xyz=input_xyz)
        except OSError as exc:
            return Answer.all(properties, STATUS_FAIL, f"xtb could not start: {exc}",
                              geometry_key=geometry_key, extra=extra, input_xyz=input_xyz)
        (job / "xtb.out").write_text(proc.stdout, encoding="utf-8")
        if proc.stderr:
            (job / "xtb.err").write_text(proc.stderr, encoding="utf-8")

        failure = None
        if proc.returncode != 0:
            failure = f"xtb exit {proc.returncode}"
        elif self.params["opt"] and not optimisation_converged(proc.stdout):
            failure = "geometry optimisation did not converge"

        output_xyz = input_xyz
        if failure is None and self.params["opt"]:
            opt_file = job / "xtbopt.xyz"
            if not opt_file.is_file():
                failure = "optimisation reported converged but xtbopt.xyz is missing"
            else:
                output_xyz = opt_file.read_text("utf-8")

        cacheable = True
        warning = "single_conformer"
        if failure is None:
            try:
                symbols = [line.split()[0] for line in input_xyz.strip().splitlines()[2:]]
                before = perceive_bonds(input_xyz, charge)
                after = perceive_bonds(output_xyz, charge)
                reference = graph_bonds(molh) if molh is not None else before
                if molh is not None and before != reference:
                    warning += "; topology_unverified: bond perception disagrees with the SMILES on the input geometry"
                    cacheable = False
                elif after != reference:
                    failure = "topology changed during optimisation: " + describe_change(
                        reference, after, symbols)
            except (ProviderError, ValueError, RuntimeError) as exc:
                warning += f"; topology_unverified: {exc}"
                cacheable = False
        extra["geometry_warning"] = warning

        if failure is not None:
            return Answer.all(properties, STATUS_FAIL, failure, geometry_key=geometry_key,
                              extra=extra, input_xyz=input_xyz, output_xyz=output_xyz)

        parsed = parse_xtb_output(proc.stdout)
        values = {}
        for prop in properties:
            if prop == "opt_status":
                values[prop] = ("converged" if self.params["opt"] else "single_point",
                                STATUS_OK, extra["xtb_command"])
            elif parsed.get(prop) is None:
                values[prop] = ("", STATUS_UNKNOWN, "not present in xtb output")
            else:
                values[prop] = (parsed[prop], STATUS_OK, extra["xtb_command"])
        return Answer(values, geometry_key=geometry_key, cacheable=cacheable, extra=extra,
                      input_xyz=input_xyz, output_xyz=output_xyz)

    def _job_dir(self, row: dict, geometry_key: str) -> Path:
        import tempfile

        base = self.jobs_dir or Path(tempfile.mkdtemp(prefix="xtb_jobs_"))
        candidate = re.sub(r"[^A-Za-z0-9_.-]", "_", row.get("candidate_id") or "") or digest(
            row.get("smiles", ""))
        job = base / candidate / geometry_key[:12]
        job.mkdir(parents=True, exist_ok=True)
        return job
