#!/usr/bin/env python3
"""Manage DESIGN_LOOP_STATE.json deterministically across rounds (Step 12).

Why this exists
---------------
Cross-round memory is only useful if `killed_motifs[].smarts` parses in RDKit,
calibration hit rates are computed without hand-arithmetic errors or sentinels,
and falsified computational proxies (`invalidated_proxies[]`) are explicitly
frozen rather than silently kept in Step 11 scoring (calibrated deference).

Subcommands
-----------
  init                    Create a fresh schema 1.4 DESIGN_LOOP_STATE.json
  verify                  Validate state schema, SMARTS syntax, and calibration rules
  export-forbidden-smarts Print deduplicated SMARTS from killed_motifs (+ extras)
  record-round            Append round kills, invalidated proxies, experiments,
                          calibration and property runs (schema 1.4)

Usage
-----
  state_manager.py init --out molecule-design-stage/DESIGN_LOOP_STATE.json
  state_manager.py verify --state molecule-design-stage/DESIGN_LOOP_STATE.json
  state_manager.py export-forbidden-smarts --state DESIGN_LOOP_STATE.json --shell-flags
  state_manager.py record-round --state DESIGN_LOOP_STATE.json --round 1 \\
      --decision-md ROUND_1_DECISION.md --experiments-csv ROUND_1_EXPERIMENT_RESULTS.csv
"""
from __future__ import annotations

import argparse
import csv
import json
import os
import shlex
import sys
from pathlib import Path

try:
    from rdkit import Chem, RDLogger
except ImportError:  # pragma: no cover - import guard
    sys.exit("RDKit is required: conda install -c conda-forge rdkit")

RDLogger.DisableLog("rdApp.*")

SCHEMA_VERSION = "1.4"
VALID_DESIGN_MODES = {"small_molecule", "polymer"}
VALID_FAILURE_SOURCES = {
    "rdkit",
    "synthesis_gate",
    "xtb",
    "experiment",
    "adversarial_review",
    "user",
}
VALID_PROXY_STATUSES = {"frozen", "demoted", "reinstated"}
SENTINEL_NUMBERS = {-999, -999.0, 999999, -999999}

REQUIRED_BASE_KEYS = {
    "schema_version",
    "design_mode",
    "current_round",
    "max_rounds",
    "killed_motifs",
    "failed_reactions",
    "available_building_blocks",
    "successful_moves",
    "scaffold_families_explored",
    "evidence_gaps",
    "hypotheses_to_revisit",
    "experimental_endpoints",
    "loop_calibration",
}


class StateError(Exception):
    """Raised when DESIGN_LOOP_STATE.json violates schema or chemistry contracts."""


def default_state(mode: str = "small_molecule", max_rounds: int = 3) -> dict:
    if mode not in VALID_DESIGN_MODES:
        raise StateError(f"invalid design_mode {mode!r}; expected one of {sorted(VALID_DESIGN_MODES)}")
    return {
        "schema_version": SCHEMA_VERSION,
        "design_mode": mode,
        "current_round": 0,
        "max_rounds": max_rounds,
        "killed_motifs": [],
        "failed_reactions": [],
        "available_building_blocks": [],
        "successful_moves": [],
        "scaffold_families_explored": [],
        "evidence_gaps": [],
        "hypotheses_to_revisit": [],
        "invalidated_proxies": [],
        "experimental_endpoints": [],
        "loop_calibration": {
            "rounds": [],
            "prediction_vs_outcome": [],
            "known_bias": [],
            "calibration_summary": "No experimental feedback yet (not_computable).",
        },
        "provenance": [],
        "change_requests": [],
        "reviewer_routes": [],
        "property_runs": [],
        "notes": "",
    }


def load_json(path: Path) -> dict:
    try:
        with path.open(encoding="utf-8") as handle:
            data = json.load(handle)
    except (OSError, json.JSONDecodeError) as exc:
        raise StateError(f"cannot read state file {path}: {exc}") from exc
    if not isinstance(data, dict):
        raise StateError(f"state file {path} must be a JSON object")
    return data


def save_json(path: Path, data: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        json.dump(data, handle, indent=2, ensure_ascii=False)
        handle.write("\n")


def validate_smarts(smarts: str, label: str) -> str:
    if not isinstance(smarts, str) or not smarts.strip():
        raise StateError(f"{label}: SMARTS must be a non-empty string")
    if Chem.MolFromSmarts(smarts) is None:
        raise StateError(f"{label}: invalid SMARTS {smarts!r}")
    return smarts


def check_no_sentinels(obj: object, where: str) -> None:
    if isinstance(obj, bool):
        return
    if isinstance(obj, (int, float)) and obj in SENTINEL_NUMBERS:
        raise StateError(f"{where}: sentinel value {obj} is forbidden; use null or 'not_computable'")
    if isinstance(obj, dict):
        for k, v in obj.items():
            check_no_sentinels(v, f"{where}.{k}")
    elif isinstance(obj, list):
        for i, v in enumerate(obj):
            check_no_sentinels(v, f"{where}[{i}]")


def validate_killed_motif(entry: object, index: int) -> None:
    if not isinstance(entry, dict):
        raise StateError(f"killed_motifs[{index}] must be an object")
    for key in ("motif_id", "smarts", "reason", "failure_source", "killed_in_round", "evidence_ref"):
        if key not in entry or entry[key] in (None, ""):
            raise StateError(f"killed_motifs[{index}] missing required field {key!r}")
    if entry["failure_source"] not in VALID_FAILURE_SOURCES:
        raise StateError(
            f"killed_motifs[{index}] ({entry['motif_id']}): invalid failure_source {entry['failure_source']!r}"
        )
    if not isinstance(entry["killed_in_round"], int) or isinstance(entry["killed_in_round"], bool):
        raise StateError(f"killed_motifs[{index}] ({entry['motif_id']}): killed_in_round must be an int")
    validate_smarts(entry["smarts"], f"killed_motifs[{index}] ({entry['motif_id']})")


def validate_invalidated_proxy(entry: object, index: int) -> None:
    if not isinstance(entry, dict):
        raise StateError(f"invalidated_proxies[{index}] must be an object")
    for key in (
        "proxy_id",
        "proxy_name",
        "invalidated_in_round",
        "reason",
        "evidence_ref",
        "replacement_hypothesis",
        "status",
    ):
        if key not in entry or entry[key] in (None, ""):
            raise StateError(f"invalidated_proxies[{index}] missing required field {key!r}")
    if not isinstance(entry["invalidated_in_round"], int) or isinstance(entry["invalidated_in_round"], bool):
        raise StateError(f"invalidated_proxies[{index}] ({entry['proxy_id']}): invalidated_in_round must be an int")
    if entry["status"] not in VALID_PROXY_STATUSES:
        raise StateError(
            f"invalidated_proxies[{index}] ({entry['proxy_id']}): invalid status {entry['status']!r}"
        )


def validate_property_run(entry: object, index: int) -> None:
    """A property_runs[] record: who answered a property request, and how.

    It lets a number in a round file be traced to its provider without re-reading
    the provider's output, and it makes reuse visible: a value served from the
    cache is not a fresh calculation, and DESIGN_REPORT.md must be able to say so.
    """
    if not isinstance(entry, dict):
        raise StateError(f"property_runs[{index}] must be an object")
    for key in ("round", "property", "provider", "method", "evidence_level"):
        if key not in entry or entry[key] in (None, ""):
            raise StateError(f"property_runs[{index}] missing required field {key!r}")
    if not isinstance(entry["round"], int) or isinstance(entry["round"], bool):
        raise StateError(f"property_runs[{index}].round must be an integer")
    for key in ("cache_hits", "computed", "failed"):
        value = entry.get(key, 0)
        if not isinstance(value, int) or isinstance(value, bool) or value < 0:
            raise StateError(f"property_runs[{index}].{key} must be a non-negative integer")


def verify_state(data: dict) -> None:
    missing = sorted(REQUIRED_BASE_KEYS - set(data.keys()))
    if missing:
        raise StateError(f"missing top-level keys: {', '.join(missing)}")
    if data["design_mode"] not in VALID_DESIGN_MODES:
        raise StateError(f"invalid design_mode: {data['design_mode']!r}")
    if not isinstance(data["current_round"], int) or isinstance(data["current_round"], bool):
        raise StateError("current_round must be an integer")
    if not isinstance(data["max_rounds"], int) or isinstance(data["max_rounds"], bool):
        raise StateError("max_rounds must be an integer")

    seen_motifs: set[str] = set()
    for i, entry in enumerate(data.get("killed_motifs") or []):
        validate_killed_motif(entry, i)
        mid = entry["motif_id"]
        if mid in seen_motifs:
            raise StateError(f"duplicate killed_motifs motif_id: {mid!r}")
        seen_motifs.add(mid)

    seen_proxies: set[str] = set()
    for i, entry in enumerate(data.get("invalidated_proxies") or []):
        validate_invalidated_proxy(entry, i)
        pid = entry["proxy_id"]
        if pid in seen_proxies:
            raise StateError(f"duplicate invalidated_proxies proxy_id: {pid!r}")
        seen_proxies.add(pid)

    # Schema 1.3 files have no property_runs; that is valid, not an error.
    for i, entry in enumerate(data.get("property_runs") or []):
        validate_property_run(entry, i)

    cal = data.get("loop_calibration")
    if not isinstance(cal, dict):
        raise StateError("loop_calibration must be an object")
    check_no_sentinels(cal, "loop_calibration")

    rounds = cal.get("rounds") or []
    total_attempted = 0
    has_numeric_hit_rate = False
    for r in rounds:
        if not isinstance(r, dict):
            raise StateError("loop_calibration.rounds entries must be objects")
        att = r.get("attempted_count")
        if isinstance(att, int) and not isinstance(att, bool):
            total_attempted += att
        hr = r.get("hit_rate")
        if isinstance(hr, (int, float)) and not isinstance(hr, bool):
            has_numeric_hit_rate = True
    if 0 < total_attempted < 5 and has_numeric_hit_rate:
        summary = (cal.get("calibration_summary") or "").lower()
        if "small sample" not in summary and "small-sample" not in summary:
            raise StateError(
                "loop_calibration has < 5 attempted candidates with a numeric hit_rate "
                "but calibration_summary lacks a 'small-sample' / 'small sample' label"
            )


def parse_decision_markdown(path: Path) -> dict[str, dict[str, str]]:
    """Extract per-candidate decision rows from the first pipe table in ROUND_N_DECISION.md."""
    with path.open(encoding="utf-8") as handle:
        lines = handle.readlines()
    header: list[str] | None = None
    rows: dict[str, dict[str, str]] = {}
    for raw in lines:
        line = raw.strip()
        if not line.startswith("|") or not line.endswith("|"):
            if header is not None and rows:
                break
            continue
        cells = [c.strip() for c in line.strip("|").split("|")]
        if header is None:
            if "candidate_id" in cells:
                header = cells
            continue
        if all(re_cell_sep(c) for c in cells):
            continue
        if len(cells) != len(header):
            continue
        rec = dict(zip(header, cells))
        cid = rec.get("candidate_id", "").strip()
        if cid:
            rows[cid] = rec
    return rows


def re_cell_sep(cell: str) -> bool:
    stripped = cell.replace("-", "").replace(":", "").strip()
    return stripped == ""


def parse_score(raw: str | None) -> float | None:
    if not raw:
        return None
    try:
        return float(raw.strip())
    except ValueError:
        return None


def cmd_init(args: argparse.Namespace) -> int:
    out = Path(args.out)
    if out.exists() and not args.force:
        raise StateError(f"{out} already exists (pass --force to overwrite)")
    data = default_state(mode=args.mode, max_rounds=args.max_rounds)
    save_json(out, data)
    print(f"initialized schema {SCHEMA_VERSION} state -> {out}")
    return 0


def cmd_verify(args: argparse.Namespace) -> int:
    data = load_json(Path(args.state))
    verify_state(data)
    print(
        f"ok: schema {data.get('schema_version')} round {data.get('current_round')}, "
        f"{len(data.get('killed_motifs') or [])} killed_motifs, "
        f"{len(data.get('invalidated_proxies') or [])} invalidated_proxies"
    )
    return 0


def cmd_export_forbidden_smarts(args: argparse.Namespace) -> int:
    data = load_json(Path(args.state))
    verify_state(data)
    ordered: list[str] = []
    seen: set[str] = set()
    for entry in data.get("killed_motifs") or []:
        smarts = entry["smarts"]
        if smarts not in seen:
            seen.add(smarts)
            ordered.append(smarts)
    for i, extra in enumerate(args.extra_smarts):
        validate_smarts(extra, f"--extra-smarts[{i}]")
        if extra not in seen:
            seen.add(extra)
            ordered.append(extra)
    if args.shell_flags:
        print(" ".join(f"--forbidden-smarts {shlex.quote(s)}" for s in ordered))
    else:
        for s in ordered:
            print(s)
    return 0


def cmd_record_round(args: argparse.Namespace) -> int:
    state_path = Path(args.state)
    data = load_json(state_path)
    data["schema_version"] = SCHEMA_VERSION
    data.setdefault("invalidated_proxies", [])
    data.setdefault("experimental_endpoints", [])
    data.setdefault("property_runs", [])
    cal = data.setdefault(
        "loop_calibration",
        {"rounds": [], "prediction_vs_outcome": [], "known_bias": [], "calibration_summary": ""},
    )

    incoming_runs = []
    for raw in args.property_run:
        try:
            incoming_runs.append(json.loads(raw))
        except json.JSONDecodeError as exc:
            raise StateError(f"--property-run is not valid JSON: {exc}") from exc
    if args.property_runs_json:
        try:
            summary = json.loads(Path(args.property_runs_json).read_text("utf-8"))
        except (OSError, json.JSONDecodeError) as exc:
            raise StateError(f"--property-runs-json unreadable: {exc}") from exc
        for route in summary.get("routes") or []:
            incoming_runs.append({k: route.get(k) for k in (
                "property", "provider", "method", "tool_version", "evidence_level",
                "cache_hits", "computed", "failed")})
    for item in incoming_runs:
        if isinstance(item, dict):
            item.setdefault("round", args.round)
            if item.get("tool_version") is None:
                item.pop("tool_version", None)
        validate_property_run(item, len(data["property_runs"]))
        if item.get("evidence_level") == "stub_not_evidence":
            raise StateError("refusing to record a stub provider run in design state: "
                             "stub values are not evidence")
        data["property_runs"].append(item)

    existing_motif_ids = {m["motif_id"] for m in data.get("killed_motifs") or []}
    for raw in args.kill_motif:
        try:
            item = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise StateError(f"--kill-motif is not valid JSON: {exc}") from exc
        if isinstance(item, dict) and "killed_in_round" not in item:
            item["killed_in_round"] = args.round
        validate_killed_motif(item, len(data["killed_motifs"]))
        if item["motif_id"] in existing_motif_ids:
            raise StateError(f"duplicate motif_id {item['motif_id']!r}")
        existing_motif_ids.add(item["motif_id"])
        data["killed_motifs"].append(item)

    existing_proxy_ids = {p["proxy_id"] for p in data["invalidated_proxies"]}
    for raw in args.invalidate_proxy:
        try:
            item = json.loads(raw)
        except json.JSONDecodeError as exc:
            raise StateError(f"--invalidate-proxy is not valid JSON: {exc}") from exc
        if isinstance(item, dict) and "invalidated_in_round" not in item:
            item["invalidated_in_round"] = args.round
        if isinstance(item, dict) and "status" not in item:
            item["status"] = "frozen"
        validate_invalidated_proxy(item, len(data["invalidated_proxies"]))
        if item["proxy_id"] in existing_proxy_ids:
            raise StateError(f"duplicate proxy_id {item['proxy_id']!r}")
        existing_proxy_ids.add(item["proxy_id"])
        data["invalidated_proxies"].append(item)

    decisions: dict[str, dict[str, str]] = {}
    promoted_ids: set[str] = set()
    if args.decision_md:
        decisions = parse_decision_markdown(Path(args.decision_md))
        for cid, rec in decisions.items():
            dec = (rec.get("decision") or "").strip().lower()
            role = (rec.get("role") or "").strip().lower()
            rank = (rec.get("pareto_rank") or "").strip()
            if dec == "control" or role == "control":
                continue
            if dec == "keep" or rank in {"1", "2", "3"}:
                promoted_ids.add(cid)

    exp_rows: list[dict[str, str]] = []
    if args.experiments_csv:
        with Path(args.experiments_csv).open(newline="", encoding="utf-8") as handle:
            exp_rows = list(csv.DictReader(handle))

    if decisions or exp_rows:
        attempted: set[str] = set()
        synth_failed: set[str] = set()
        synth_passed: set[str] = set()
        endpoint_passed: set[str] = set()
        per_cand_status: dict[str, str] = {}

        for row in exp_rows:
            cid = (row.get("candidate_id") or "").strip()
            if not cid:
                continue
            attempted.add(cid)
            exp_type = (row.get("experiment_type") or "").strip().lower()
            status = (row.get("success_status") or "").strip().lower()
            data["experimental_endpoints"].append(
                {
                    "candidate_id": cid,
                    "measured_endpoint": row.get("measured_endpoint", ""),
                    "measured_value": row.get("measured_value", ""),
                    "unit": row.get("unit", ""),
                    "success_status": status or "inconclusive",
                    "source_round": args.round,
                }
            )
            if exp_type in {"synthesis", "purification"}:
                if status == "fail":
                    synth_failed.add(cid)
                elif status == "pass":
                    synth_passed.add(cid)
            else:
                if status == "pass":
                    endpoint_passed.add(cid)
                per_cand_status[cid] = status or "inconclusive"
            if cid not in per_cand_status:
                per_cand_status[cid] = status or "inconclusive"

        attempted_count = len(attempted) if exp_rows else None
        synth_ok = len(synth_passed - synth_failed) if (synth_passed or synth_failed) else (
            len(attempted - synth_failed) if exp_rows else None
        )
        ep_ok = len(endpoint_passed) if exp_rows else None
        hit_rate: float | str = (
            round(ep_ok / attempted_count, 2)
            if (attempted_count is not None and attempted_count > 0 and ep_ok is not None)
            else "not_computable"
        )

        # Replace any prior calibration entry for this exact round idempotently.
        rounds = [r for r in (cal.get("rounds") or []) if r.get("round") != args.round]
        rounds.append(
            {
                "round": args.round,
                "promoted_count": len(promoted_ids),
                "attempted_count": attempted_count,
                "synthesis_success_count": synth_ok,
                "endpoint_success_count": ep_ok,
                "hit_rate": hit_rate,
            }
        )
        rounds.sort(key=lambda r: r.get("round", 0))
        cal["rounds"] = rounds

        pvo = [p for p in (cal.get("prediction_vs_outcome") or []) if p.get("round") != args.round]
        for cid, observed in sorted(per_cand_status.items()):
            rec = decisions.get(cid, {})
            score = parse_score(
                rec.get("gemini_constraint_score") or rec.get("constraint_score")
            )
            priority = (rec.get("experimental_priority") or "unknown").strip().lower()
            if score is None:
                agreement = "inconclusive"
            elif score >= 4 and observed == "pass":
                agreement = "confirmed"
            elif score >= 4 and observed == "fail":
                agreement = "optimistic"
            elif score <= 2 and observed == "pass":
                agreement = "pessimistic"
            else:
                agreement = "inconclusive"
            pvo.append(
                {
                    "candidate_id": cid,
                    "round": args.round,
                    "predicted_score": int(score) if score is not None and score.is_integer() else score,
                    "predicted_priority": priority,
                    "observed_status": observed,
                    "agreement": agreement,
                }
            )
        cal["prediction_vs_outcome"] = pvo

        optimistic_count = sum(1 for p in pvo if p.get("agreement") == "optimistic")
        known_bias = list(cal.get("known_bias") or [])
        bias_msg = "Recurring optimistic scoring detected against experimental outcomes; tighten evidence_level weighting."
        if optimistic_count >= 2 and bias_msg not in known_bias:
            known_bias.append(bias_msg)
        cal["known_bias"] = known_bias

        total_att = sum(
            r["attempted_count"]
            for r in rounds
            if isinstance(r.get("attempted_count"), int) and not isinstance(r.get("attempted_count"), bool)
        )
        total_ok = sum(
            r["endpoint_success_count"]
            for r in rounds
            if isinstance(r.get("endpoint_success_count"), int)
            and not isinstance(r.get("endpoint_success_count"), bool)
        )
        if total_att == 0:
            cal["calibration_summary"] = (
                f"Round {args.round}: {len(promoted_ids)} promoted; no experimental outcomes recorded yet (not_computable)."
            )
        elif total_att < 5:
            cal["calibration_summary"] = (
                f"Round {args.round}: {total_ok} of {total_att} attempted candidates met the endpoint across completed rounds. "
                "Small-sample (<5 attempted) — not yet a performance figure."
            )
        else:
            cal["calibration_summary"] = (
                f"Round {args.round}: {total_ok} of {total_att} attempted candidates met the endpoint "
                f"(cumulative hit_rate {total_ok / total_att:.2f})."
            )

    data["current_round"] = max(int(data.get("current_round") or 0), args.round)
    verify_state(data)
    save_json(state_path, data)
    print(f"updated {state_path} -> round {data['current_round']} (schema {SCHEMA_VERSION})")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter
    )
    sub = parser.add_subparsers(dest="cmd", required=True)

    p_init = sub.add_parser("init", help="Initialize a new schema 1.4 DESIGN_LOOP_STATE.json")
    p_init.add_argument("--out", required=True)
    p_init.add_argument("--mode", default="small_molecule", choices=sorted(VALID_DESIGN_MODES))
    p_init.add_argument("--max-rounds", type=int, default=3)
    p_init.add_argument("--force", action="store_true")

    p_verify = sub.add_parser("verify", help="Verify DESIGN_LOOP_STATE.json schema, SMARTS, and calibration")
    p_verify.add_argument("--state", required=True)

    p_export = sub.add_parser(
        "export-forbidden-smarts", help="Validate and export killed_motifs[].smarts for Step 4"
    )
    p_export.add_argument("--state", required=True)
    p_export.add_argument("--extra-smarts", action="append", default=[])
    p_export.add_argument("--shell-flags", action="store_true")

    p_rec = sub.add_parser("record-round", help="Deterministically update state after a round")
    p_rec.add_argument("--state", required=True)
    p_rec.add_argument("--round", type=int, required=True)
    p_rec.add_argument("--decision-md")
    p_rec.add_argument("--experiments-csv")
    p_rec.add_argument("--kill-motif", action="append", default=[])
    p_rec.add_argument("--invalidate-proxy", action="append", default=[])
    p_rec.add_argument("--property-run", action="append", default=[],
                       help="one property_runs[] entry as JSON")
    p_rec.add_argument("--property-runs-json",
                       help="the --runs-json summary written by property_provider.py run")
    return parser


def main() -> int:
    parser = build_parser()
    args = parser.parse_args()
    try:
        if args.cmd == "init":
            return cmd_init(args)
        if args.cmd == "verify":
            return cmd_verify(args)
        if args.cmd == "export-forbidden-smarts":
            return cmd_export_forbidden_smarts(args)
        if args.cmd == "record-round":
            return cmd_record_round(args)
    except StateError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
