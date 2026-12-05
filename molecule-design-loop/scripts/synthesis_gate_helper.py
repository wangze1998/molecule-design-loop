#!/usr/bin/env python3
"""Annotate, verify, and audit Step 5 synthesis & purification feasibility.

Why this exists
---------------
Synthesis gates often fail in two ways: a model asserts a candidate is in-stock
without matching `available_building_blocks`, or a route produces side products /
retained protecting groups / regioisomers that co-elute or share the same UV
chromophore and exact mass as the target. This helper validates gate enums,
checks stock matches via RDKit, predicts paper-first byproduct Δm/z and ΔcLogP
elution offsets, ingests optional retrosynthesis JSON, and emits a bench handoff.

Usage
-----
  synthesis_gate_helper.py --candidates ROUND_1_FILTERED.csv \\
      --gate-config gate.yaml --out ROUND_1_SYNTHESIS_FEASIBILITY.csv \\
      [--state DESIGN_LOOP_STATE.json] [--stock-csv stock.csv] \\
      [--retrosynthesis-json retro.json] [--bench-handoff ROUND_1_BENCH_HANDOFF.md]
  synthesis_gate_helper.py --verify-csv ROUND_1_SYNTHESIS_FEASIBILITY.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

try:
    import yaml
except ImportError:  # pragma: no cover - import guard
    sys.exit("PyYAML is required: pip install pyyaml")

try:
    from rdkit import Chem, RDLogger
    from rdkit.Chem import Crippen, Descriptors, rdMolDescriptors
    from rdkit.Chem.Scaffolds import MurckoScaffold
except ImportError:  # pragma: no cover - import guard
    sys.exit("RDKit is required: conda install -c conda-forge rdkit")

RDLogger.DisableLog("rdApp.*")

ALLOWED_ENUMS = {
    "synthesis_gate_status": {"pass", "warn", "fail", "not_run"},
    "make_or_buy_status": {"buy", "make_on_demand", "custom_synthesis", "unknown", "not_applicable"},
    "route_risk": {"low", "medium", "high", "unknown"},
    "synthesis_cost": {"low", "medium", "high", "very_high"},
    "time_to_first_sample": {"same_day", "days", "weeks", "months"},
    "overall_yield_estimate": {"high", "medium", "low", "unknown"},
    "hazard_toxicity_flag": {"none", "standard_care", "high_hazard", "unknown"},
    "synthesis_confidence": {"high", "medium", "low", "unknown"},
}

REQUIRED_GATE_COLUMNS = [
    "candidate_id",
    "synthesis_gate_status",
    "make_or_buy_status",
    "route_summary",
    "route_steps_estimate",
    "starting_materials_or_building_blocks",
    "route_risk",
    "synthesis_cost",
    "time_to_first_sample",
    "overall_yield_estimate",
    "hazard_toxicity_flag",
    "synthesis_confidence",
    "synthesis_gate_reason",
]

DERIVED_GATE_COLUMNS = [
    "route_alternatives",
    "retrosynthesis_tool",
    "purification_or_stability_risk",
    "stock_match_status",
    "expected_byproducts_summary",
    "purification_risk_flag",
    "fraction_collection_rule",
]

FORBIDDEN_SENTINELS = {"-999", "-999.0", "999999", "-999999"}
PROTON_MASS = 1.007276
SODIUM_MASS = 22.989218
COLLECT_ALL_TRIGGERS = {"ms_degenerate_isomer", "coelution_risk", "shared_chromophore_warning"}


class GateError(Exception):
    """Raised when synthesis gate data or configuration violates schema contracts."""


def canonical_or_none(smiles: str) -> tuple[Chem.Mol | None, str]:
    text = (smiles or "").strip()
    if not text:
        return None, ""
    mol = Chem.MolFromSmiles(text)
    if mol is None:
        return None, ""
    return mol, Chem.MolToSmiles(mol, canonical=True)


def load_stock_mols(state_path: Path | None, stock_csv: Path | None) -> list[tuple[str, Chem.Mol, str]]:
    """Return list of (label, mol, canonical_smiles) from state and optional stock CSV."""
    items: list[tuple[str, Chem.Mol, str]] = []
    if state_path and state_path.exists():
        try:
            state = json.loads(state_path.read_text(encoding="utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise GateError(f"cannot read state file {state_path}: {exc}") from exc
        for entry in state.get("available_building_blocks") or []:
            raw = (entry.get("name_or_smiles") or "").strip() if isinstance(entry, dict) else ""
            mol, can = canonical_or_none(raw)
            if mol is not None:
                items.append((raw, mol, can))

    if stock_csv and stock_csv.exists():
        with stock_csv.open(newline="", encoding="utf-8") as handle:
            for row in csv.DictReader(handle):
                raw = (row.get("smiles") or row.get("name_or_smiles") or "").strip()
                label = (row.get("name") or raw).strip()
                mol, can = canonical_or_none(raw)
                if mol is not None:
                    items.append((label, mol, can))
    return items


def check_stock_match(
    target_mol: Chem.Mol | None,
    target_can: str,
    stock_items: list[tuple[str, Chem.Mol, str]],
    declared_bbs: list[str],
) -> str:
    if not stock_items:
        return "stock_not_provided"
    stock_cans = {can for _, _, can in stock_items}
    if target_can and target_can in stock_cans:
        return "exact_in_stock"
    for bb in declared_bbs:
        _, bb_can = canonical_or_none(bb)
        if bb_can and bb_can in stock_cans:
            return "building_block_substructure"
    if target_mol is not None:
        for _, smol, _ in stock_items:
            if smol.GetNumHeavyAtoms() >= 5 and target_mol.HasSubstructMatch(smol):
                return "building_block_substructure"
    return "no_stock_match"


def parse_byproducts_spec(raw_spec: str) -> list[dict[str, str]]:
    items: list[dict[str, str]] = []
    for chunk in (raw_spec or "").split(";"):
        chunk = chunk.strip()
        if not chunk or ":" not in chunk:
            continue
        name, smiles = chunk.split(":", 1)
        items.append({"name": name.strip(), "smiles": smiles.strip()})
    return items


def aromatic_signature(mol: Chem.Mol) -> tuple[str, int]:
    """Canonical Murcko scaffold + aromatic atom count as a chromophore proxy."""
    if rdMolDescriptors.CalcNumAromaticRings(mol) == 0:
        return "", 0
    scaffold = MurckoScaffold.MurckoScaffoldSmiles(mol=mol)
    arom_atoms = sum(1 for a in mol.GetAtoms() if a.GetIsAromatic())
    return scaffold, arom_atoms


def analyze_byproducts(
    cid: str,
    target_mol: Chem.Mol | None,
    byproducts: list[dict],
) -> tuple[str, list[str], list[dict]]:
    """Compute Δm/z, ΔcLogP, ΔTPSA, elution order, and purification risk flags."""
    if target_mol is None or not byproducts:
        return "none_declared", [], []

    t_mass = Descriptors.ExactMolWt(target_mol)
    t_clogp = Crippen.MolLogP(target_mol)
    t_tpsa = rdMolDescriptors.CalcTPSA(target_mol)
    t_scaf, t_arom = aromatic_signature(target_mol)

    summaries: list[str] = []
    flags: list[str] = []
    details: list[dict] = []

    for bp in byproducts:
        name = (bp.get("name") or "byproduct").strip()
        smiles = (bp.get("smiles") or "").strip()
        bmol, bcan = canonical_or_none(smiles)
        if bmol is None:
            raise GateError(f"{cid}: byproduct {name!r} has invalid SMILES: {smiles!r}")
        bmass = Descriptors.ExactMolWt(bmol)
        bclogp = Crippen.MolLogP(bmol)
        btpsa = rdMolDescriptors.CalcTPSA(bmol)
        dmz = bmass - t_mass
        dlogp = bclogp - t_clogp
        dtpsa = btpsa - t_tpsa
        if dlogp >= 0.50:
            elution = "later_than_target"
            short_elution = "later"
        elif dlogp <= -0.50:
            elution = "earlier_than_target"
            short_elution = "earlier"
        else:
            elution = "near_coeluting"
            short_elution = "near_coeluting"

        bp_flags: list[str] = []
        if abs(dmz) < 0.005:
            bp_flags.append("ms_degenerate_isomer")
        if abs(dlogp) < 0.50:
            bp_flags.append("coelution_risk")
        if dlogp >= 1.50:
            bp_flags.append("late_hydrophobic_adduct")
        bscaf, barom = aromatic_signature(bmol)
        if t_scaf and bscaf and t_arom == barom and t_scaf == bscaf:
            bp_flags.append("shared_chromophore_warning")

        for f in bp_flags:
            if f not in flags:
                flags.append(f)

        summaries.append(f"{name}:{dmz:+.2f}Da,dLogP={dlogp:+.2f}({short_elution})")
        details.append(
            {
                "name": name,
                "canonical_smiles": bcan,
                "exact_mass": bmass,
                "delta_mz": dmz,
                "clogp": bclogp,
                "delta_clogp": dlogp,
                "delta_tpsa": dtpsa,
                "elution_order_rp": elution,
                "flags": bp_flags,
            }
        )
    return "; ".join(summaries), flags, details


def validate_gate_row(row: dict[str, str], index: int) -> None:
    cid = (row.get("candidate_id") or "").strip()
    if not cid:
        raise GateError(f"row {index}: missing candidate_id")
    for col in REQUIRED_GATE_COLUMNS:
        if col not in row:
            raise GateError(f"{cid}: missing required column {col!r}")
        val = str(row.get(col) or "").strip()
        if val in FORBIDDEN_SENTINELS:
            raise GateError(f"{cid}: sentinel {val!r} is forbidden in {col!r}; use 'unknown'")
        if col in ALLOWED_ENUMS and val not in ALLOWED_ENUMS[col]:
            raise GateError(
                f"{cid}: invalid {col}={val!r}; expected one of {sorted(ALLOWED_ENUMS[col])}"
            )
    steps_raw = str(row.get("route_steps_estimate") or "").strip()
    if steps_raw and steps_raw.lower() != "unknown":
        try:
            steps = int(steps_raw)
            if steps < 0:
                raise ValueError
        except ValueError as exc:
            raise GateError(
                f"{cid}: route_steps_estimate must be a non-negative integer or 'unknown', got {steps_raw!r}"
            ) from exc


def format_retro_routes(retro_entry: dict) -> tuple[str, str]:
    tool = str(retro_entry.get("tool") or "").strip()
    routes = retro_entry.get("routes") or []
    formatted: list[str] = []
    for r in routes[:3]:
        rid = r.get("route_id", "r1")
        steps = r.get("steps", "unknown")
        cost = r.get("cost", "unknown")
        yld = r.get("yield_estimate", "unknown")
        haz = r.get("hazard_flag", "unknown")
        formatted.append(f"{rid} | {steps} | {cost} | {yld} | {haz}")
    return ("; ".join(formatted) if formatted else "single_route_only"), tool


def write_bench_handoff(
    out_path: Path,
    records: list[dict],
) -> None:
    lines = [
        "# Round Bench Handoff — Expected Species, Fraction Plan & Orthogonal Verification",
        "",
        "Generated deterministically by `scripts/synthesis_gate_helper.py`.",
        "MS confirms predicted mass only (isomer-degenerate); UV/TLC confirms presence only.",
        "",
    ]
    for rec in records:
        row = rec["row"]
        if row["synthesis_gate_status"] == "fail":
            continue
        cid = row["candidate_id"]
        lines.append(f"## {cid} — `{row['synthesis_gate_status']}` ({row['make_or_buy_status']})")
        lines.append("")
        lines.append(f"- **Route**: {row['route_summary']} (steps: {row['route_steps_estimate']})")
        lines.append(f"- **Stock check**: `{row['stock_match_status']}`")
        lines.append(f"- **Purification risk flags**: `{row['purification_risk_flag']}`")
        lines.append(f"- **Fraction collection rule**: `{row['fraction_collection_rule']}`")
        lines.append("")
        tmol = rec["target_mol"]
        if tmol is not None:
            tmass = Descriptors.ExactMolWt(tmol)
            tclogp = Crippen.MolLogP(tmol)
            ttpsa = rdMolDescriptors.CalcTPSA(tmol)
            lines.append(
                f"Target exact mass: `{tmass:.4f}` Da "
                f"(`[M+H]+` `{tmass + PROTON_MASS:.4f}`, `[M+Na]+` `{tmass + SODIUM_MASS:.4f}`), "
                f"cLogP `{tclogp:.2f}`, TPSA `{ttpsa:.1f}` A^2."
            )
            lines.append("")
            lines.append(
                "| Species | Exact mass (Da) | Δm/z (Da) | ΔcLogP | Predicted RP elution | What MS/UV cannot exclude |"
            )
            lines.append("|---|---|---|---|---|---|")
            lines.append(
                f"| **Target ({cid})** | {tmass:.4f} | +0.00 | +0.00 | reference | regioisomer if Δm/z=0 |"
            )
            for bp in rec["byproduct_details"]:
                limit_note = (
                    "isomer-degenerate in MS"
                    if "ms_degenerate_isomer" in bp["flags"]
                    else (
                        "same chromophore in UV"
                        if "shared_chromophore_warning" in bp["flags"]
                        else "MS resolves mass"
                    )
                )
                lines.append(
                    f"| {bp['name']} | {bp['exact_mass']:.4f} | {bp['delta_mz']:+.4f} | "
                    f"{bp['delta_clogp']:+.2f} | {bp['elution_order_rp']} | {limit_note} |"
                )
            lines.append("")
        lines.append(
            "- **Orthogonal confirmation**: verify identity via Step 9.7 `ROUND_N_NMR_PREDICTIONS.csv` "
            "(`diagnostic_vs_byproduct`) before discarding side fractions."
        )
        lines.append("")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(lines), encoding="utf-8")


def cmd_verify_csv(path: Path) -> int:
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        raise GateError(f"no rows in {path}")
    for i, row in enumerate(rows, start=1):
        validate_gate_row(row, i)
    print(f"ok: verified {len(rows)} synthesis gate row(s) in {path}")
    return 0


def cmd_build(args: argparse.Namespace) -> int:
    with Path(args.candidates).open(newline="", encoding="utf-8") as handle:
        cand_rows = list(csv.DictReader(handle))
    cand_by_id = {r["candidate_id"]: r for r in cand_rows if r.get("candidate_id")}

    with Path(args.gate_config).open(encoding="utf-8") as handle:
        cfg = yaml.safe_load(handle) or {}
    defaults = cfg.get("defaults") or {}
    entries = cfg.get("candidates") or []
    if not entries:
        raise GateError("gate-config has no `candidates` list")

    stock_items = load_stock_mols(
        Path(args.state) if args.state else None,
        Path(args.stock_csv) if args.stock_csv else None,
    )
    retro_map: dict = {}
    if args.retrosynthesis_json:
        retro_map = json.loads(Path(args.retrosynthesis_json).read_text(encoding="utf-8"))

    out_rows: list[dict[str, str]] = []
    handoff_records: list[dict] = []

    for i, entry in enumerate(entries, start=1):
        cid = str(entry.get("candidate_id") or "").strip()
        if not cid:
            raise GateError(f"gate entry #{i} missing candidate_id")
        cand = cand_by_id.get(cid)
        if cand is None:
            raise GateError(f"{cid}: not found in {args.candidates}")

        row = {col: "" for col in REQUIRED_GATE_COLUMNS + DERIVED_GATE_COLUMNS}
        for k, v in defaults.items():
            if k in row and v is not None:
                row[k] = str(v)
        for k, v in entry.items():
            if k in row and v is not None:
                row[k] = str(v)
        row["candidate_id"] = cid
        if not row["route_alternatives"]:
            row["route_alternatives"] = "single_route_only"

        if cid in retro_map:
            alts, tool = format_retro_routes(retro_map[cid])
            if not entry.get("route_alternatives"):
                row["route_alternatives"] = alts
            if not entry.get("retrosynthesis_tool") and tool:
                row["retrosynthesis_tool"] = tool

        target_mol, target_can = canonical_or_none(cand.get("smiles") or "")
        declared_bbs = entry.get("building_block_smiles") or []
        if isinstance(declared_bbs, str):
            declared_bbs = [s.strip() for s in declared_bbs.split(";") if s.strip()]
        stock_status = check_stock_match(target_mol, target_can, stock_items, declared_bbs)
        row["stock_match_status"] = stock_status

        bb_source_hint = (cand.get("building_block_source") or "").strip().lower()
        claims_stock = bb_source_hint in {"in_stock", "inventory"} or bool(entry.get("claims_in_stock"))
        if row["make_or_buy_status"] == "buy" and claims_stock and stock_status == "no_stock_match":
            note = "stock_mismatch_warning: claimed in_stock/inventory but unmatched in stock list"
            row["purification_or_stability_risk"] = (
                f"{row['purification_or_stability_risk']}; {note}"
                if row["purification_or_stability_risk"]
                else note
            )
            if row["synthesis_gate_status"] == "pass" and not entry.get("allow_stock_mismatch"):
                row["synthesis_gate_status"] = "warn"

        byproducts = entry.get("byproducts") or parse_byproducts_spec(
            entry.get("expected_byproducts_spec") or ""
        )
        bp_summary, flags, bp_details = analyze_byproducts(cid, target_mol, byproducts)
        row["expected_byproducts_summary"] = bp_summary
        row["purification_risk_flag"] = ";".join(flags) if flags else "none"
        row["fraction_collection_rule"] = (
            "collect_all_peaks_until_nmr_confirmed"
            if set(flags) & COLLECT_ALL_TRIGGERS
            else "standard_target_pool_with_ms_check"
        )

        validate_gate_row(row, i)
        out_rows.append(row)
        handoff_records.append(
            {"row": row, "target_mol": target_mol, "byproduct_details": bp_details}
        )

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    fieldnames = REQUIRED_GATE_COLUMNS + DERIVED_GATE_COLUMNS
    with out_path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(out_rows)
    print(f"wrote {len(out_rows)} synthesis gate row(s) -> {out_path}")

    if args.bench_handoff:
        handoff_path = Path(args.bench_handoff)
        write_bench_handoff(handoff_path, handoff_records)
        print(f"wrote bench handoff -> {handoff_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    parser.add_argument("--verify-csv", help="Validate an existing ROUND_N_SYNTHESIS_FEASIBILITY.csv")
    parser.add_argument("--candidates", help="Filtered candidate CSV (with candidate_id and smiles)")
    parser.add_argument("--gate-config", help="YAML describing route estimates and expected byproducts")
    parser.add_argument("--out", help="Output ROUND_N_SYNTHESIS_FEASIBILITY.csv path")
    parser.add_argument("--state", help="Optional DESIGN_LOOP_STATE.json for available_building_blocks")
    parser.add_argument("--stock-csv", help="Optional CSV with stock building-block SMILES")
    parser.add_argument("--retrosynthesis-json", help="Optional Syntheseus/AiZynthFinder route JSON")
    parser.add_argument("--bench-handoff", help="Optional ROUND_N_BENCH_HANDOFF.md output path")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        if args.verify_csv:
            return cmd_verify_csv(Path(args.verify_csv))
        for required in ("candidates", "gate_config", "out"):
            if not getattr(args, required):
                parser.error(f"--{required.replace('_', '-')} is required unless --verify-csv is set")
        return cmd_build(args)
    except GateError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
