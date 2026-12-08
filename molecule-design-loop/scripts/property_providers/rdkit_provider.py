"""RDKit descriptor provider: deterministic, geometry-free cheminformatics values."""

from __future__ import annotations

from .base import (EVIDENCE_CALCULATED, STATUS_FAIL, STATUS_OK, Answer, Provider,
                   ProviderError)


class RDKitProvider(Provider):
    name = "rdkit"
    provides = frozenset({"mw", "clogp", "tpsa", "hbd", "hba", "rotatable_bonds", "heavy_atoms"})
    requires = frozenset({"smiles"})
    evidence_level = EVIDENCE_CALCULATED
    geometry_dependent = False

    @property
    def tool_version(self) -> str:
        try:
            import rdkit
        except ImportError:  # pragma: no cover - import guard
            return "unavailable"
        return f"rdkit-{rdkit.__version__}"

    def answer(self, row: dict, properties: list[str]) -> Answer:
        try:
            from rdkit import Chem, RDLogger
            from rdkit.Chem import Crippen, Descriptors, rdMolDescriptors
        except ImportError as exc:  # pragma: no cover - import guard
            raise ProviderError(f"RDKit is required for the rdkit provider: {exc}")
        RDLogger.DisableLog("rdApp.*")
        mol = Chem.MolFromSmiles(row.get("smiles", ""))
        if mol is None:
            return Answer.all(properties, STATUS_FAIL, "unparseable SMILES")
        table = {
            "mw": lambda: round(Descriptors.MolWt(mol), 4),
            "clogp": lambda: round(Crippen.MolLogP(mol), 4),
            "tpsa": lambda: round(rdMolDescriptors.CalcTPSA(mol), 4),
            "hbd": lambda: rdMolDescriptors.CalcNumHBD(mol),
            "hba": lambda: rdMolDescriptors.CalcNumHBA(mol),
            "rotatable_bonds": lambda: rdMolDescriptors.CalcNumRotatableBonds(mol),
            "heavy_atoms": lambda: mol.GetNumHeavyAtoms(),
        }
        return Answer({p: (table[p](), STATUS_OK, "rdkit") for p in properties})
