#!/usr/bin/env python3
"""Replay a fixed design task through the deterministic steps and diff it.

Why this exists
---------------
The per-script tests catch a broken function. They do not catch the change
that matters most: one that quietly reorders the candidates. A round is a
pipeline, and the question after every edit is "did the ranking move, and was
that intended?". That needs a fixed task and a recorded answer.

A benchmark is a directory under ``benchmarks/`` with unchanging inputs and a
recorded ``expected_summary.json``. This script replays the steps that need no
LLM -- build (3), filter (4), properties (8-9), ranking diagnostics (11) --
writes a summary, and with ``--check`` diffs it against the recording.

benchmark.json
--------------
  name, description
  candidates_config  YAML for build_candidates.py   } one of the two
  candidates_csv     a ready candidate table        }
  filter_args        list of rdkit_filter_candidates.py flags (omit: no filter)
  properties         property names to request
  providers          comma-separated providers (stub implies --allow-stub)
  fixture            cited value table for the fixture provider (optional)
  pareto_rank_mode   for ranking_diagnostics.py, when decision_axes.csv exists
  checks             e.g. {"kind": "rank_agreement", "x": "clogp",
                     "y": "logp_exp", "min_kendall_tau_b": 0.6}

What a benchmark tests, and what it does not
--------------------------------------------
Stub values are fabricated, so a benchmark built on them tests determinism and
plumbing only. A ``rank_agreement`` check against a cited fixture tests one
chemical fact: that a computed proxy orders known compounds the way reported
measurements do. Neither says that any prediction of the loop is right. A
failed check fails the run outright, with or without ``--check``.

Usage
-----
  run_benchmark.py --benchmark benchmarks/electronics_series
  run_benchmark.py --benchmark benchmarks/electronics_series --check
  run_benchmark.py --benchmark benchmarks/electronics_series --update
  run_benchmark.py --all --check

Standard library only; the steps it calls need RDKit.
"""

from __future__ import annotations

import argparse
import csv
import difflib
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent
REPO = SCRIPTS.parent.parent
SUMMARY_NAME = "expected_summary.json"
sys.path.insert(0, str(SCRIPTS))

from ranking_diagnostics import kendall_tau_b  # noqa: E402

# Only quantities stable across RDKit versions and machines. QED, SA score,
# tool versions, paths and timestamps are left out so a diff means behaviour.
FILTER_COLUMNS = ["candidate_id", "filter_decision", "filter_reason", "molecular_weight",
                  "clogp", "tpsa", "rotatable_bonds", "murcko_scaffold"]
RANK_COLUMNS = ["candidate_id", "practicality_dominance", "pareto_rank",
                "shadow_rank_property_only", "excluded_by_practicality"]
DECIMALS = 2


def step(cmd: list, where: Path) -> None:
    proc = subprocess.run([sys.executable, *map(str, cmd)], cwd=where,
                          capture_output=True, text=True)
    if proc.returncode != 0:
        raise SystemExit(f"benchmark step failed: {' '.join(map(str, cmd))}\n"
                         f"{proc.stdout}\n{proc.stderr}")


def read_csv(path: Path) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def tidy(value: str) -> str:
    """Round a decimal string to DECIMALS places; leave integers and text alone."""
    if not isinstance(value, str) or "." not in value:
        return value
    try:
        number = float(value)
    except ValueError:
        return value
    return f"{round(number, DECIMALS):.{DECIMALS}f}"


def subset(rows: list[dict], columns: list[str]) -> list[dict]:
    present = [c for c in columns if rows and c in rows[0]]
    return [{c: tidy(row.get(c, "")) for c in present} for row in rows]


def run_checks(checks: list[dict], properties: list[dict]) -> list[dict]:
    values: dict[str, dict[str, float]] = {}
    for row in properties:
        if row["status"] == "ok":
            values.setdefault(row["property"], {})[row["candidate_id"]] = float(row["value"])
    results = []
    for check in checks:
        if check.get("kind") != "rank_agreement":
            raise SystemExit(f"unknown check kind: {check.get('kind')!r}")
        x, y = values.get(check["x"], {}), values.get(check["y"], {})
        ids = sorted(set(x) & set(y))
        tau = kendall_tau_b([x[i] for i in ids], [y[i] for i in ids]) if len(ids) >= 3 else None
        floor = float(check["min_kendall_tau_b"])
        results.append({
            "kind": "rank_agreement", "x": check["x"], "y": check["y"], "n": len(ids),
            "kendall_tau_b": None if tau is None else round(tau, 3),
            "min_kendall_tau_b": floor,
            "passed": tau is not None and tau >= floor,
        })
    return results


def execute(bench: Path, work: Path) -> dict:
    config = json.loads((bench / "benchmark.json").read_text("utf-8"))
    work.mkdir(parents=True, exist_ok=True)

    candidates = work / "CANDIDATES.csv"
    if config.get("candidates_config"):
        step([SCRIPTS / "build_candidates.py", "--config", bench / config["candidates_config"],
              "--out", candidates], work)
    elif config.get("candidates_csv"):
        shutil.copyfile(bench / config["candidates_csv"], candidates)
    elif (bench / "candidates_config.yaml").is_file():
        step([SCRIPTS / "build_candidates.py", "--config", bench / "candidates_config.yaml",
              "--out", candidates], work)
    else:
        raise SystemExit(f"{bench.name}: give candidates_config or candidates_csv")

    pool = candidates
    filtered_rows = []
    if "filter_args" in config:
        pool = work / "FILTERED.csv"
        step([SCRIPTS / "rdkit_filter_candidates.py", *config["filter_args"], candidates, pool],
             work)
        filtered_rows = read_csv(pool)

    properties_csv = work / "PROPERTIES.csv"
    providers = config.get("providers", "rdkit")
    cmd = [SCRIPTS / "property_provider.py", "run", "--candidates", pool,
           "--properties", ",".join(config["properties"]), "--provider", providers,
           "--out", properties_csv]
    if "stub" in providers.split(","):
        cmd.append("--allow-stub")
    if config.get("fixture"):
        cmd += ["--fixture", bench / config["fixture"]]
    step(cmd, work)
    properties = read_csv(properties_csv)

    ranked_rows = []
    if (bench / "decision_axes.csv").is_file():
        ranked = work / "RANKED.csv"
        step([SCRIPTS / "ranking_diagnostics.py",
              "--pareto-rank-mode", config.get("pareto_rank_mode", "protocol"),
              "--role-column", "role", "--report", work / "RANKING.md",
              bench / "decision_axes.csv", ranked], work)
        ranked_rows = read_csv(ranked)

    by_property: dict[str, list] = {}
    for row in properties:
        by_property.setdefault(row["property"], []).append({
            "candidate_id": row["candidate_id"],
            "value": tidy(row["value"]),
            "status": row["status"],
            "provider": row["provider"],
            "evidence_level": row["evidence_level"],
            "unverified_source": row["detail"].startswith("未核原文"),
        })
    summary = {
        "benchmark": config["name"],
        "candidate_ids": [r["candidate_id"] for r in read_csv(candidates)],
        "properties": {k: sorted(v, key=lambda r: r["candidate_id"])
                       for k, v in sorted(by_property.items())},
    }
    if filtered_rows:
        summary["filter"] = subset(filtered_rows, FILTER_COLUMNS)
    if ranked_rows:
        summary["ranking"] = subset(ranked_rows, RANK_COLUMNS)
    if config.get("checks"):
        summary["checks"] = run_checks(config["checks"], properties)
    return summary


def diff_text(expected: dict, actual: dict) -> str:
    return "\n".join(difflib.unified_diff(
        json.dumps(expected, indent=2, ensure_ascii=False).splitlines(),
        json.dumps(actual, indent=2, ensure_ascii=False).splitlines(),
        fromfile=SUMMARY_NAME, tofile="this run", lineterm=""))


def one(bench: Path, args) -> int:
    if not (bench / "benchmark.json").is_file():
        raise SystemExit(f"{bench} has no benchmark.json")
    if args.out_dir:
        summary = execute(bench, Path(args.out_dir) / bench.name)
    else:
        with tempfile.TemporaryDirectory() as tmp:
            summary = execute(bench, Path(tmp))

    failed = [c for c in summary.get("checks", []) if not c["passed"]]
    for c in failed:
        print(f"{bench.name}: CHECK FAILED {c['x']} vs {c['y']}: tau-b {c['kendall_tau_b']} "
              f"< {c['min_kendall_tau_b']} (n={c['n']})")

    expected_path = bench / SUMMARY_NAME
    text = json.dumps(summary, indent=2, ensure_ascii=False) + "\n"
    if args.update:
        if failed:
            print(f"{bench.name}: not recording a run whose checks failed")
            return 1
        expected_path.write_text(text, encoding="utf-8")
        print(f"wrote {expected_path}")
        return 0
    if args.check:
        if not expected_path.is_file():
            raise SystemExit(f"{expected_path} does not exist; run with --update once")
        expected = json.loads(expected_path.read_text("utf-8"))
        if expected == summary and not failed:
            print(f"{bench.name}: matches {SUMMARY_NAME}")
            return 0
        if expected != summary:
            print(f"{bench.name}: DIFFERS from {SUMMARY_NAME}\n")
            print(diff_text(expected, summary))
            print("\nIf the change is intended, re-record with --update and say why in the PR.")
        return 1
    print(text, end="")
    return 1 if failed else 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    target = parser.add_mutually_exclusive_group(required=True)
    target.add_argument("--benchmark", help="one benchmark directory")
    target.add_argument("--all", action="store_true", help="every directory under benchmarks/")
    parser.add_argument("--out-dir", help="keep intermediates here (default: a temp dir)")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--check", action="store_true",
                      help=f"compare with {SUMMARY_NAME}; exit 1 on any difference")
    mode.add_argument("--update", action="store_true",
                      help=f"rewrite {SUMMARY_NAME} (review the diff first)")
    args = parser.parse_args(argv)

    if args.all:
        root = REPO / "benchmarks"
        benches = sorted(p for p in root.iterdir() if (p / "benchmark.json").is_file())
        if not benches:
            raise SystemExit(f"no benchmarks under {root}")
    else:
        benches = [Path(args.benchmark).resolve()]
    return max(one(b, args) for b in benches)


if __name__ == "__main__":
    sys.exit(main())
