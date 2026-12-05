#!/usr/bin/env python3
"""Tests for state_manager.py. Run: python3 -m unittest test_state_manager.py"""
import csv
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "state_manager.py")


def run_cli(*args, expect_ok=True):
    proc = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True)
    if expect_ok and proc.returncode != 0:
        raise AssertionError(f"command failed ({proc.returncode}):\n{proc.stdout}\n{proc.stderr}")
    return proc


class TestStateManager(unittest.TestCase):
    def test_init_creates_schema_13_and_refuses_overwrite_without_force(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = os.path.join(tmp, "DESIGN_LOOP_STATE.json")
            run_cli("init", "--out", state, "--mode", "polymer", "--max-rounds", "4")
            with open(state, encoding="utf-8") as handle:
                data = json.load(handle)
            self.assertEqual(data["schema_version"], "1.3")
            self.assertEqual(data["design_mode"], "polymer")
            self.assertEqual(data["max_rounds"], 4)
            self.assertEqual(data["invalidated_proxies"], [])

            proc = run_cli("init", "--out", state, expect_ok=False)
            self.assertEqual(proc.returncode, 2)
            run_cli("init", "--out", state, "--force")

    def test_verify_rejects_invalid_smarts_and_missing_small_sample_label(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = os.path.join(tmp, "DESIGN_LOOP_STATE.json")
            run_cli("init", "--out", state)
            with open(state, encoding="utf-8") as handle:
                data = json.load(handle)
            data["killed_motifs"].append(
                {
                    "motif_id": "km_bad",
                    "smarts": "C((((",
                    "murcko_scaffold": None,
                    "reason": "broken smarts",
                    "failure_source": "experiment",
                    "killed_in_round": 1,
                    "evidence_ref": "ROUND_1_EXPERIMENT_RESULTS.csv:C1",
                }
            )
            with open(state, "w", encoding="utf-8") as handle:
                json.dump(data, handle)
            proc = run_cli("verify", "--state", state, expect_ok=False)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("km_bad", proc.stderr)

            # Fix SMARTS, break small-sample calibration summary rule
            data["killed_motifs"][0]["smarts"] = "[N+](=O)[O-]"
            data["loop_calibration"]["rounds"] = [
                {
                    "round": 1,
                    "promoted_count": 3,
                    "attempted_count": 2,
                    "synthesis_success_count": 2,
                    "endpoint_success_count": 1,
                    "hit_rate": 0.5,
                }
            ]
            data["loop_calibration"]["calibration_summary"] = "50% hit rate!"
            with open(state, "w", encoding="utf-8") as handle:
                json.dump(data, handle)
            proc = run_cli("verify", "--state", state, expect_ok=False)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("small-sample", proc.stderr)

    def test_verify_rejects_bad_proxy_status(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = os.path.join(tmp, "DESIGN_LOOP_STATE.json")
            run_cli("init", "--out", state)
            with open(state, encoding="utf-8") as handle:
                data = json.load(handle)
            data["invalidated_proxies"].append(
                {
                    "proxy_id": "px_01",
                    "proxy_name": "gas_phase_xtb_dipole",
                    "invalidated_in_round": 1,
                    "reason": "failed to predict aqueous solubility rank",
                    "evidence_ref": "ROUND_1_EXPERIMENT_RESULTS.csv:C1",
                    "replacement_hypothesis": "use explicit H-bond donor count + TPSA",
                    "status": "ignored",
                }
            )
            with open(state, "w", encoding="utf-8") as handle:
                json.dump(data, handle)
            proc = run_cli("verify", "--state", state, expect_ok=False)
            self.assertEqual(proc.returncode, 2)
            self.assertIn("invalid status", proc.stderr)

    def test_export_forbidden_smarts_deduplicates_and_formats_flags(self):
        with tempfile.TemporaryDirectory() as tmp:
            state = os.path.join(tmp, "DESIGN_LOOP_STATE.json")
            run_cli("init", "--out", state)
            kill_json = json.dumps(
                {
                    "motif_id": "km_r1_01",
                    "smarts": "[N+](=O)[O-]",
                    "murcko_scaffold": None,
                    "reason": "reduction instability",
                    "failure_source": "synthesis_gate",
                    "evidence_ref": "ROUND_1_SYNTHESIS_FEASIBILITY.csv:C2",
                }
            )
            run_cli("record-round", "--state", state, "--round", "1", "--kill-motif", kill_json)
            proc = run_cli(
                "export-forbidden-smarts",
                "--state",
                state,
                "--extra-smarts",
                "[N+](=O)[O-]",
                "--extra-smarts",
                "c1ccccc1",
                "--shell-flags",
            )
            self.assertEqual(proc.stdout.count("--forbidden-smarts"), 2)
            self.assertIn("c1ccccc1", proc.stdout)

    def test_record_round_aggregates_calibration_and_preserves_history(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            state = tmp_path / "DESIGN_LOOP_STATE.json"
            decision = tmp_path / "ROUND_1_DECISION.md"
            exp_csv = tmp_path / "ROUND_1_EXPERIMENT_RESULTS.csv"
            run_cli("init", "--out", str(state))

            decision.write_text(
                "# Round 1 Decision\n\n"
                "| candidate_id | gemini_constraint_score | pareto_rank | experimental_priority | decision |\n"
                "|---|---|---|---|---|\n"
                "| C1 | 5 | 1 | high | keep |\n"
                "| C2 | 4 | 2 | high | keep |\n"
                "| C3 | 3 | not_ranked | low | control |\n",
                encoding="utf-8",
            )
            with exp_csv.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.DictWriter(
                    handle,
                    fieldnames=[
                        "candidate_id",
                        "experiment_type",
                        "condition_summary",
                        "measured_endpoint",
                        "measured_value",
                        "unit",
                        "success_status",
                        "failure_mode",
                        "data_quality",
                        "notes",
                    ],
                )
                writer.writeheader()
                writer.writerow(
                    {
                        "candidate_id": "C1",
                        "experiment_type": "assay",
                        "condition_summary": "pH 7.4",
                        "measured_endpoint": "solubility",
                        "measured_value": "120",
                        "unit": "uM",
                        "success_status": "pass",
                        "failure_mode": "none",
                        "data_quality": "high",
                        "notes": "confirmed",
                    }
                )
                writer.writerow(
                    {
                        "candidate_id": "C2",
                        "experiment_type": "assay",
                        "condition_summary": "pH 7.4",
                        "measured_endpoint": "solubility",
                        "measured_value": "5",
                        "unit": "uM",
                        "success_status": "fail",
                        "failure_mode": "insoluble",
                        "data_quality": "high",
                        "notes": "precipitated",
                    }
                )

            proxy_json = json.dumps(
                {
                    "proxy_id": "px_r1_01",
                    "proxy_name": "xtb_gas_dipole",
                    "reason": "did not correlate with aqueous solubility",
                    "evidence_ref": "ROUND_1_EXPERIMENT_RESULTS.csv:C2",
                    "replacement_hypothesis": "prioritize HBD and glycol arms",
                }
            )
            run_cli(
                "record-round",
                "--state",
                str(state),
                "--round",
                "1",
                "--decision-md",
                str(decision),
                "--experiments-csv",
                str(exp_csv),
                "--invalidate-proxy",
                proxy_json,
            )
            with state.open(encoding="utf-8") as handle:
                data = json.load(handle)

            self.assertEqual(data["current_round"], 1)
            self.assertEqual(len(data["invalidated_proxies"]), 1)
            self.assertEqual(data["invalidated_proxies"][0]["status"], "frozen")
            r1 = data["loop_calibration"]["rounds"][0]
            self.assertEqual(r1["promoted_count"], 2)
            self.assertEqual(r1["attempted_count"], 2)
            self.assertEqual(r1["endpoint_success_count"], 1)
            self.assertEqual(r1["hit_rate"], 0.5)
            self.assertIn("Small-sample", data["loop_calibration"]["calibration_summary"])

            agreements = {p["candidate_id"]: p["agreement"] for p in data["loop_calibration"]["prediction_vs_outcome"]}
            self.assertEqual(agreements["C1"], "confirmed")
            self.assertEqual(agreements["C2"], "optimistic")
            run_cli("verify", "--state", str(state))


if __name__ == "__main__":
    unittest.main(verbosity=2)
