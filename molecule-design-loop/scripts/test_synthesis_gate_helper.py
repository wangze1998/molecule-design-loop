#!/usr/bin/env python3
"""Tests for synthesis_gate_helper.py. Run: python3 -m unittest test_synthesis_gate_helper.py"""
import csv
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

import yaml

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "synthesis_gate_helper.py")


def run_cli(*args, expect_ok=True):
    proc = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True)
    if expect_ok and proc.returncode != 0:
        raise AssertionError(f"command failed ({proc.returncode}):\n{proc.stdout}\n{proc.stderr}")
    return proc


class TestSynthesisGateHelper(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        self.cand_csv = self.root / "ROUND_1_FILTERED.csv"
        with self.cand_csv.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(
                handle, fieldnames=["candidate_id", "smiles", "building_block_source"]
            )
            writer.writeheader()
            # C1: 4-methoxy-N-methylbenzamide
            writer.writerow(
                {
                    "candidate_id": "C1",
                    "smiles": "COc1ccc(C(=O)NC)cc1",
                    "building_block_source": "in_stock",
                }
            )
            # C2: 4-methyl-N-methylbenzamide
            writer.writerow(
                {
                    "candidate_id": "C2",
                    "smiles": "Cc1ccc(C(=O)NC)cc1",
                    "building_block_source": "purchasable",
                }
            )

    def tearDown(self):
        self.tmp.cleanup()

    def base_gate_cfg(self):
        return {
            "defaults": {
                "synthesis_gate_status": "pass",
                "make_or_buy_status": "make_on_demand",
                "route_risk": "low",
                "synthesis_cost": "low",
                "time_to_first_sample": "days",
                "overall_yield_estimate": "medium",
                "hazard_toxicity_flag": "standard_care",
                "synthesis_confidence": "medium",
            },
            "candidates": [
                {
                    "candidate_id": "C1",
                    "make_or_buy_status": "buy",
                    "route_summary": "1-step amide coupling from commercial acid",
                    "route_steps_estimate": 1,
                    "starting_materials_or_building_blocks": "4-methoxybenzoic acid",
                    "synthesis_gate_reason": "in stock building block",
                    "byproducts": [
                        # Regioisomer (3-methoxy) -> same exact mass, near-identical cLogP, same aromatic scaffold
                        {"name": "3_methoxy_regioisomer", "smiles": "COc1cccc(C(=O)NC)c1"},
                        # Hydrophobic Trt-protected byproduct -> much higher cLogP, same benzamide chromophore
                        {
                            "name": "N_trityl_adduct",
                            "smiles": "COc1ccc(C(=O)N(C)C(c2ccccc2)(c2ccccc2)c2ccccc2)cc1",
                        },
                    ],
                },
                {
                    "candidate_id": "C2",
                    "route_summary": "amidation",
                    "route_steps_estimate": 1,
                    "starting_materials_or_building_blocks": "p-toluic acid",
                    "synthesis_gate_reason": "routine coupling",
                },
            ],
        }

    def test_byproduct_flags_bench_handoff_and_retrosynthesis_json(self):
        gate_yaml = self.root / "gate.yaml"
        gate_yaml.write_text(yaml.safe_dump(self.base_gate_cfg()), encoding="utf-8")

        stock_csv = self.root / "stock.csv"
        with stock_csv.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(handle, fieldnames=["name", "smiles"])
            writer.writeheader()
            writer.writerow({"name": "4-methoxybenzoic acid", "smiles": "COc1ccc(C(=O)O)cc1"})
            # Give exact target SMILES for C1 so C1 matches stock cleanly
            writer.writerow({"name": "C1_stock", "smiles": "COc1ccc(C(=O)NC)cc1"})

        retro_json = self.root / "retro.json"
        retro_json.write_text(
            json.dumps(
                {
                    "C2": {
                        "tool": "syntheseus",
                        "routes": [
                            {
                                "route_id": "r1",
                                "steps": 1,
                                "cost": "low",
                                "yield_estimate": "high",
                                "hazard_flag": "none",
                            }
                        ],
                    }
                }
            ),
            encoding="utf-8",
        )

        out_csv = self.root / "ROUND_1_SYNTHESIS_FEASIBILITY.csv"
        handoff = self.root / "ROUND_1_BENCH_HANDOFF.md"
        run_cli(
            "--candidates",
            str(self.cand_csv),
            "--gate-config",
            str(gate_yaml),
            "--stock-csv",
            str(stock_csv),
            "--retrosynthesis-json",
            str(retro_json),
            "--out",
            str(out_csv),
            "--bench-handoff",
            str(handoff),
        )
        run_cli("--verify-csv", str(out_csv))

        with out_csv.open(encoding="utf-8") as handle:
            rows = {r["candidate_id"]: r for r in csv.DictReader(handle)}

        c1 = rows["C1"]
        self.assertEqual(c1["stock_match_status"], "exact_in_stock")
        self.assertIn("ms_degenerate_isomer", c1["purification_risk_flag"])
        self.assertIn("coelution_risk", c1["purification_risk_flag"])
        self.assertIn("late_hydrophobic_adduct", c1["purification_risk_flag"])
        self.assertIn("shared_chromophore_warning", c1["purification_risk_flag"])
        self.assertEqual(c1["fraction_collection_rule"], "collect_all_peaks_until_nmr_confirmed")

        c2 = rows["C2"]
        self.assertEqual(c2["retrosynthesis_tool"], "syntheseus")
        self.assertIn("r1 | 1 | low | high | none", c2["route_alternatives"])
        self.assertEqual(c2["fraction_collection_rule"], "standard_target_pool_with_ms_check")

        handoff_text = handoff.read_text(encoding="utf-8")
        self.assertIn("3_methoxy_regioisomer", handoff_text)
        self.assertIn("N_trityl_adduct", handoff_text)
        self.assertIn("later_than_target", handoff_text)
        self.assertIn("isomer-degenerate in MS", handoff_text)

    def test_stock_mismatch_downgrades_pass_to_warn(self):
        gate_yaml = self.root / "gate.yaml"
        gate_yaml.write_text(yaml.safe_dump(self.base_gate_cfg()), encoding="utf-8")
        state_json = self.root / "DESIGN_LOOP_STATE.json"
        state_json.write_text(
            json.dumps(
                {
                    "available_building_blocks": [
                        {"name_or_smiles": "c1ccccc1Br", "source": "inventory"}
                    ]
                }
            ),
            encoding="utf-8",
        )
        out_csv = self.root / "ROUND_1_SYNTHESIS_FEASIBILITY.csv"
        run_cli(
            "--candidates",
            str(self.cand_csv),
            "--gate-config",
            str(gate_yaml),
            "--state",
            str(state_json),
            "--out",
            str(out_csv),
        )
        with out_csv.open(encoding="utf-8") as handle:
            rows = {r["candidate_id"]: r for r in csv.DictReader(handle)}
        self.assertEqual(rows["C1"]["stock_match_status"], "no_stock_match")
        self.assertEqual(rows["C1"]["synthesis_gate_status"], "warn")
        self.assertIn("stock_mismatch_warning", rows["C1"]["purification_or_stability_risk"])

    def test_verify_csv_rejects_sentinel_or_invalid_enum(self):
        bad_csv = self.root / "bad.csv"
        with bad_csv.open("w", newline="", encoding="utf-8") as handle:
            writer = csv.DictWriter(
                handle,
                fieldnames=[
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
                ],
            )
            writer.writeheader()
            writer.writerow(
                {
                    "candidate_id": "C1",
                    "synthesis_gate_status": "pass",
                    "make_or_buy_status": "buy",
                    "route_summary": "direct",
                    "route_steps_estimate": "0",
                    "starting_materials_or_building_blocks": "shelf",
                    "route_risk": "low",
                    "synthesis_cost": "-999",
                    "time_to_first_sample": "days",
                    "overall_yield_estimate": "unknown",
                    "hazard_toxicity_flag": "none",
                    "synthesis_confidence": "high",
                    "synthesis_gate_reason": "ok",
                }
            )
        proc = run_cli("--verify-csv", str(bad_csv), expect_ok=False)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("-999", proc.stderr)


if __name__ == "__main__":
    unittest.main(verbosity=2)
