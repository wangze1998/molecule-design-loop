#!/usr/bin/env python3
"""Validate Step 9.7 NMR predictions and compare them against experimental peaks.

Why this exists
---------------
Model-predicted 1H/13C shifts are useful only when checked against physical bounds,
accompanied by differential diagnostic peaks for any isomer/coelution-risk candidate
flagged at Step 5, and compared deterministically (no hand-estimated MAE) against
experimental peak lists.

Subcommands
-----------
  validate  Check ROUND_N_NMR_PREDICTIONS.csv schema, physical shift bounds, and
            required `diagnostic_vs_byproduct` annotations when Step 5 flags risk.
  compare   Perform 1-to-1 closest-shift peak matching against experimental NMR CSV
            and emit ROUND_N_NMR_VERIFICATION.md.

Usage
-----
  nmr_verify.py validate --predictions ROUND_1_NMR_PREDICTIONS.csv \\
      [--gate-csv ROUND_1_SYNTHESIS_FEASIBILITY.csv]
  nmr_verify.py compare --predictions ROUND_1_NMR_PREDICTIONS.csv \\
      --experimental exp_nmr.csv --out ROUND_1_NMR_VERIFICATION.md

stdlib only.
"""
from __future__ import annotations

import argparse
import csv
import sys
from pathlib import Path

REQUIRED_PRED_COLUMNS = [
    "candidate_id",
    "nucleus",
    "predicted_shift_ppm",
    "solvent",
    "confidence",
]

VALID_NUCLEI = {"1H", "13C"}
VALID_CONFIDENCE = {"high", "medium", "low"}
SHIFT_BOUNDS = {"1H": (-5.0, 25.0), "13C": (-20.0, 260.0)}
SENTINELS = {-999.0, 999999.0, -999999.0}
DIAGNOSTIC_RISK_TRIGGERS = {
    "ms_degenerate_isomer",
    "coelution_risk",
    "shared_chromophore_warning",
}


class NmrVerifyError(Exception):
    """Raised when NMR prediction or experimental CSV files violate schema contracts."""


def read_csv(path: Path) -> list[dict[str, str]]:
    if not path.exists():
        raise NmrVerifyError(f"file not found: {path}")
    with path.open(newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        raise NmrVerifyError(f"no rows in {path}")
    return rows


def parse_shift(raw: str, cid: str, nucleus: str, index: int) -> float:
    text = (raw or "").strip()
    if not text:
        raise NmrVerifyError(f"row {index} ({cid}): empty shift value")
    try:
        val = float(text)
    except ValueError as exc:
        raise NmrVerifyError(f"row {index} ({cid}): non-numeric shift {text!r}") from exc
    if val in SENTINELS:
        raise NmrVerifyError(f"row {index} ({cid}): sentinel shift {val} is forbidden")
    lo, hi = SHIFT_BOUNDS[nucleus]
    if not (lo <= val <= hi):
        raise NmrVerifyError(
            f"row {index} ({cid}): {nucleus} shift {val} ppm outside physical bounds [{lo}, {hi}]"
        )
    return val


def validate_predictions(pred_rows: list[dict[str, str]], gate_rows: list[dict[str, str]] | None) -> None:
    missing = [c for c in REQUIRED_PRED_COLUMNS if c not in pred_rows[0]]
    if missing:
        raise NmrVerifyError(f"predictions CSV missing required columns: {', '.join(missing)}")

    diagnostics_by_cand: dict[str, list[str]] = {}
    for i, row in enumerate(pred_rows, start=1):
        cid = (row.get("candidate_id") or "").strip()
        if not cid:
            raise NmrVerifyError(f"row {i}: missing candidate_id")
        nucleus = (row.get("nucleus") or "").strip()
        if nucleus not in VALID_NUCLEI:
            raise NmrVerifyError(f"row {i} ({cid}): invalid nucleus {nucleus!r}; expected 1H or 13C")
        parse_shift(row.get("predicted_shift_ppm") or "", cid, nucleus, i)
        solvent = (row.get("solvent") or "").strip()
        if not solvent:
            raise NmrVerifyError(f"row {i} ({cid}): missing solvent")
        conf = (row.get("confidence") or "").strip().lower()
        if conf not in VALID_CONFIDENCE:
            raise NmrVerifyError(f"row {i} ({cid}): invalid confidence {conf!r}")
        diag = (row.get("diagnostic_vs_byproduct") or "").strip()
        if diag:
            diagnostics_by_cand.setdefault(cid, []).append(diag)

    if gate_rows is not None:
        pred_cids = {(r.get("candidate_id") or "").strip() for r in pred_rows}
        for grow in gate_rows:
            cid = (grow.get("candidate_id") or "").strip()
            if cid not in pred_cids:
                continue
            flags = {f.strip() for f in (grow.get("purification_risk_flag") or "").split(";") if f.strip()}
            triggered = sorted(flags & DIAGNOSTIC_RISK_TRIGGERS)
            if triggered and not diagnostics_by_cand.get(cid):
                raise NmrVerifyError(
                    f"{cid}: Step 5 flagged {triggered}, so ROUND_N_NMR_PREDICTIONS.csv must "
                    "carry a non-empty `diagnostic_vs_byproduct` peak distinguishing target from byproduct/isomer"
                )


def match_peaks(
    preds: list[dict[str, str]],
    exps: list[dict[str, str]],
    tol: float,
) -> tuple[list[dict], list[dict[str, str]]]:
    """Deterministic 1-to-1 greedy closest-shift matching within tolerance."""
    pairs: list[tuple[float, int, int]] = []
    for pi, p in enumerate(preds):
        pshift = float(p["predicted_shift_ppm"])
        for ei, e in enumerate(exps):
            eshift = float(e["experimental_shift_ppm"])
            diff = abs(pshift - eshift)
            if diff <= tol:
                pairs.append((diff, pi, ei))
    pairs.sort(key=lambda item: (item[0], item[1], item[2]))

    used_p: set[int] = set()
    used_e: set[int] = set()
    assigned: dict[int, tuple[int, float]] = {}
    for diff, pi, ei in pairs:
        if pi not in used_p and ei not in used_e:
            used_p.add(pi)
            used_e.add(ei)
            assigned[pi] = (ei, diff)

    results: list[dict] = []
    for pi, p in enumerate(preds):
        if pi in assigned:
            ei, diff = assigned[pi]
            erow = exps[ei]
            results.append(
                {
                    "pred": p,
                    "exp": erow,
                    "status": "matched",
                    "abs_err": diff,
                }
            )
        else:
            results.append({"pred": p, "exp": None, "status": "unmatched", "abs_err": None})
    extra = [e for ei, e in enumerate(exps) if ei not in used_e]
    return results, extra


def classify_status(
    nucleus: str,
    n_pred: int,
    n_matched: int,
    n_extra: int,
    mae: float | None,
) -> str:
    ratio = (n_matched / n_pred) if n_pred else 0.0
    conf_mae = 0.15 if nucleus == "1H" else 2.0
    cons_mae = 0.25 if nucleus == "1H" else 3.0
    bad_mae = 0.40 if nucleus == "1H" else 5.0
    if ratio >= 0.90 and mae is not None and mae < conf_mae and n_extra == 0:
        return "confirmed"
    if ratio >= 0.75 and mae is not None and mae < cons_mae:
        return "consistent"
    if ratio < 0.50 or (mae is not None and mae >= bad_mae):
        return "mismatch"
    return "inconclusive"


def cmd_validate(args: argparse.Namespace) -> int:
    pred_rows = read_csv(Path(args.predictions))
    gate_rows = read_csv(Path(args.gate_csv)) if args.gate_csv else None
    validate_predictions(pred_rows, gate_rows)
    print(f"ok: validated {len(pred_rows)} NMR prediction row(s) in {args.predictions}")
    return 0


def cmd_compare(args: argparse.Namespace) -> int:
    pred_rows = read_csv(Path(args.predictions))
    exp_rows = read_csv(Path(args.experimental))
    gate_rows = read_csv(Path(args.gate_csv)) if args.gate_csv else None
    validate_predictions(pred_rows, gate_rows)

    for col in ("candidate_id", "nucleus", "experimental_shift_ppm"):
        if col not in exp_rows[0]:
            raise NmrVerifyError(f"experimental CSV missing required column {col!r}")
    for i, row in enumerate(exp_rows, start=1):
        cid = (row.get("candidate_id") or "").strip()
        nuc = (row.get("nucleus") or "").strip()
        if nuc not in VALID_NUCLEI:
            raise NmrVerifyError(f"experimental row {i} ({cid}): invalid nucleus {nuc!r}")
        parse_shift(row.get("experimental_shift_ppm") or "", cid, nuc, i)

    grouped_p: dict[tuple[str, str], list[dict[str, str]]] = {}
    grouped_e: dict[tuple[str, str], list[dict[str, str]]] = {}
    for row in pred_rows:
        grouped_p.setdefault((row["candidate_id"].strip(), row["nucleus"].strip()), []).append(row)
    for row in exp_rows:
        grouped_e.setdefault((row["candidate_id"].strip(), row["nucleus"].strip()), []).append(row)

    summary_rows: list[dict] = []
    detail_blocks: list[str] = []
    diag_blocks: list[str] = []
    red_flags: list[str] = []

    for key in sorted(grouped_p):
        cid, nuc = key
        preds = grouped_p[key]
        exps = grouped_e.get(key, [])
        if not exps:
            continue
        tol = args.tol_1h if nuc == "1H" else args.tol_13c
        matched_list, extra_list = match_peaks(preds, exps, tol)
        n_pred = len(preds)
        matched_errs = [m["abs_err"] for m in matched_list if m["status"] == "matched"]
        n_matched = len(matched_errs)
        n_unmatched = n_pred - n_matched
        n_extra = len(extra_list)
        mae = (sum(matched_errs) / n_matched) if n_matched else None

        mult_checked = 0
        mult_matched = 0
        if nuc == "1H":
            for m in matched_list:
                if m["status"] != "matched":
                    continue
                pm = (m["pred"].get("multiplicity") or "").strip().lower()
                em = (m["exp"].get("multiplicity") or "").strip().lower()
                if pm and em:
                    mult_checked += 1
                    if pm == em:
                        mult_matched += 1
        mult_rate = f"{(100.0 * mult_matched / mult_checked):.0f}%" if mult_checked else "not_assessed"
        status = classify_status(nuc, n_pred, n_matched, n_extra, mae)
        mae_str = f"{mae:.3f}" if mae is not None else "n/a"

        summary_rows.append(
            {
                "candidate_id": cid,
                "nucleus": nuc,
                "peaks_predicted": n_pred,
                "peaks_matched": n_matched,
                "peaks_unmatched": n_unmatched,
                "peaks_extra": n_extra,
                "mae_ppm": mae_str,
                "multiplicity_match_rate": mult_rate,
                "verification_status": status,
            }
        )

        detail_blocks.append(f"### {cid} ({nuc})")
        detail_blocks.append("")
        detail_blocks.append(
            "| Environment | Predicted (ppm) | Experimental (ppm) | |Δδ| (ppm) | Status |"
        )
        detail_blocks.append("|---|---|---|---|---|")
        for m in matched_list:
            p = m["pred"]
            env = p.get("atom_environment") or "-"
            ps = p["predicted_shift_ppm"]
            if m["status"] == "matched":
                es = m["exp"]["experimental_shift_ppm"]
                err = f"{m['abs_err']:.3f}"
            else:
                es = "-"
                err = "-"
            detail_blocks.append(f"| {env} | {ps} | {es} | {err} | {m['status']} |")
            diag = (p.get("diagnostic_vs_byproduct") or "").strip()
            if diag:
                diag_blocks.append(
                    f"- **{cid} ({nuc}, {ps} ppm)**: {diag} — status `{m['status']}`"
                )
        for ex in extra_list:
            detail_blocks.append(
                f"| (unassigned experimental peak) | - | {ex['experimental_shift_ppm']} | - | extra |"
            )
        detail_blocks.append("")

        if status == "mismatch" or n_extra > 0:
            red_flags.append(
                f"- **{cid} ({nuc})**: status `{status}`, unmatched={n_unmatched}, extra={n_extra} "
                "— inspect for regioisomer, tautomer, or retained-protecting-group adduct before discarding fractions."
            )

    if not summary_rows:
        raise NmrVerifyError("no overlapping (candidate_id, nucleus) pairs between predictions and experimental CSV")

    out_lines = [
        "# NMR Verification",
        "",
        "Predictions are model-predicted plausibility checks (not DFT or experimental assignment); "
        "matching computed deterministically by `scripts/nmr_verify.py`.",
        "",
        "## Summary",
        "| candidate_id | nucleus | peaks_predicted | peaks_matched | peaks_unmatched | peaks_extra | mae_ppm | multiplicity_match_rate | verification_status |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for s in summary_rows:
        out_lines.append(
            f"| {s['candidate_id']} | {s['nucleus']} | {s['peaks_predicted']} | "
            f"{s['peaks_matched']} | {s['peaks_unmatched']} | {s['peaks_extra']} | "
            f"{s['mae_ppm']} | {s['multiplicity_match_rate']} | {s['verification_status']} |"
        )
    out_lines += ["", "## Detailed Comparison", ""] + detail_blocks
    out_lines += ["## Differential Diagnostic Peaks", ""] + (
        diag_blocks if diag_blocks else ["- None annotated in `diagnostic_vs_byproduct`."]
    )
    out_lines += ["", "## Red Flags", ""] + (
        red_flags if red_flags else ["- No mismatch or unassigned extra peaks detected."]
    )

    out_path = Path(args.out)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text("\n".join(out_lines) + "\n", encoding="utf-8")
    print(f"wrote NMR verification ({len(summary_rows)} series) -> {out_path}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_val = sub.add_parser("validate", help="Validate ROUND_N_NMR_PREDICTIONS.csv")
    p_val.add_argument("--predictions", required=True)
    p_val.add_argument("--gate-csv", help="Optional Step 5 CSV to enforce diagnostic peaks on flagged risks")

    p_cmp = sub.add_parser("compare", help="Compare predicted vs experimental NMR peak lists")
    p_cmp.add_argument("--predictions", required=True)
    p_cmp.add_argument("--experimental", required=True)
    p_cmp.add_argument("--out", required=True)
    p_cmp.add_argument("--gate-csv")
    p_cmp.add_argument("--tol-1h", type=float, default=0.20)
    p_cmp.add_argument("--tol-13c", type=float, default=2.0)
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        if args.cmd == "validate":
            return cmd_validate(args)
        if args.cmd == "compare":
            return cmd_compare(args)
    except NmrVerifyError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
