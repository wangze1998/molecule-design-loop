#!/usr/bin/env python3
"""Tests for nmr_verify.py. Run: python3 -m unittest test_nmr_verify.py"""
import csv
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = os.path.dirname(os.path.abspath(__file__))
SCRIPT = os.path.join(HERE, "nmr_verify.py")


def run_cli(*args, expect_ok=True):
    proc = subprocess.run([sys.executable, SCRIPT, *args], capture_output=True, text=True)
    if expect_ok and proc.returncode != 0:
        raise AssertionError(f"command failed ({proc.returncode}):\n{proc.stdout}\n{proc.stderr}")
    return proc


def write_csv(path: Path, fieldnames: list[str], rows: list[dict[str, str]]) -> None:
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)


class TestNmrVerify(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)

    def tearDown(self):
        self.tmp.cleanup()

    def test_validate_requires_diagnostic_peak_when_gate_flags_isomer_risk(self):
        preds = self.root / "ROUND_1_NMR_PREDICTIONS.csv"
        gate = self.root / "ROUND_1_SYNTHESIS_FEASIBILITY.csv"
        write_csv(
            preds,
            [
                "candidate_id",
                "nucleus",
                "atom_environment",
                "predicted_shift_ppm",
                "multiplicity",
                "solvent",
                "confidence",
                "diagnostic_vs_byproduct",
            ],
            [
                {
                    "candidate_id": "C1",
                    "nucleus": "1H",
                    "atom_environment": "Ar-H ortho to OMe",
                    "predicted_shift_ppm": "6.92",
                    "multiplicity": "d",
                    "solvent": "CDCl3",
                    "confidence": "high",
                    "diagnostic_vs_byproduct": "",
                }
            ],
        )
        write_csv(
            gate,
            ["candidate_id", "purification_risk_flag"],
            [{"candidate_id": "C1", "purification_risk_flag": "ms_degenerate_isomer;coelution_risk"}],
        )
        proc = run_cli(
            "validate", "--predictions", str(preds), "--gate-csv", str(gate), expect_ok=False
        )
        self.assertEqual(proc.returncode, 2)
        self.assertIn("diagnostic_vs_byproduct", proc.stderr)

        # Adding the differential peak annotation makes validation pass.
        write_csv(
            preds,
            [
                "candidate_id",
                "nucleus",
                "atom_environment",
                "predicted_shift_ppm",
                "multiplicity",
                "solvent",
                "confidence",
                "diagnostic_vs_byproduct",
            ],
            [
                {
                    "candidate_id": "C1",
                    "nucleus": "1H",
                    "atom_environment": "Ar-H ortho to OMe",
                    "predicted_shift_ppm": "6.92",
                    "multiplicity": "d",
                    "solvent": "CDCl3",
                    "confidence": "high",
                    "diagnostic_vs_byproduct": "para-isomer gives clean AA'BB' doublet at 6.92 vs 3-isomer multiplet",
                }
            ],
        )
        run_cli("validate", "--predictions", str(preds), "--gate-csv", str(gate))

    def test_validate_rejects_out_of_bounds_shift_and_sentinel(self):
        preds = self.root / "bad_preds.csv"
        write_csv(
            preds,
            ["candidate_id", "nucleus", "predicted_shift_ppm", "solvent", "confidence"],
            [
                {
                    "candidate_id": "C1",
                    "nucleus": "1H",
                    "predicted_shift_ppm": "-999",
                    "solvent": "CDCl3",
                    "confidence": "high",
                }
            ],
        )
        proc = run_cli("validate", "--predictions", str(preds), expect_ok=False)
        self.assertEqual(proc.returncode, 2)
        self.assertIn("sentinel", proc.stderr)

    def test_compare_emits_confirmed_and_mismatch_statuses(self):
        preds = self.root / "ROUND_1_NMR_PREDICTIONS.csv"
        exp = self.root / "exp_nmr.csv"
        out = self.root / "ROUND_1_NMR_VERIFICATION.md"

        write_csv(
            preds,
            [
                "candidate_id",
                "nucleus",
                "atom_environment",
                "predicted_shift_ppm",
                "multiplicity",
                "solvent",
                "confidence",
                "diagnostic_vs_byproduct",
            ],
            [
                {
                    "candidate_id": "C1",
                    "nucleus": "1H",
                    "atom_environment": "OMe",
                    "predicted_shift_ppm": "3.85",
                    "multiplicity": "s",
                    "solvent": "CDCl3",
                    "confidence": "high",
                    "diagnostic_vs_byproduct": "distinct from N-Me",
                },
                {
                    "candidate_id": "C1",
                    "nucleus": "1H",
                    "atom_environment": "Ar-H",
                    "predicted_shift_ppm": "7.75",
                    "multiplicity": "d",
                    "solvent": "CDCl3",
                    "confidence": "high",
                    "diagnostic_vs_byproduct": "",
                },
                {
                    "candidate_id": "C2",
                    "nucleus": "1H",
                    "atom_environment": "Ar-CH3",
                    "predicted_shift_ppm": "2.40",
                    "multiplicity": "s",
                    "solvent": "CDCl3",
                    "confidence": "medium",
                    "diagnostic_vs_byproduct": "",
                },
                {
                    "candidate_id": "C2",
                    "nucleus": "1H",
                    "atom_environment": "Ar-H",
                    "predicted_shift_ppm": "7.68",
                    "multiplicity": "d",
                    "solvent": "CDCl3",
                    "confidence": "medium",
                    "diagnostic_vs_byproduct": "",
                },
            ],
        )
        write_csv(
            exp,
            ["candidate_id", "nucleus", "experimental_shift_ppm", "multiplicity"],
            [
                {"candidate_id": "C1", "nucleus": "1H", "experimental_shift_ppm": "3.84", "multiplicity": "s"},
                {"candidate_id": "C1", "nucleus": "1H", "experimental_shift_ppm": "7.76", "multiplicity": "d"},
                {"candidate_id": "C2", "nucleus": "1H", "experimental_shift_ppm": "5.10", "multiplicity": "s"},
                {"candidate_id": "C2", "nucleus": "1H", "experimental_shift_ppm": "9.10", "multiplicity": "s"},
            ],
        )
        run_cli("compare", "--predictions", str(preds), "--experimental", str(exp), "--out", str(out))
        text = out.read_text(encoding="utf-8")
        self.assertIn("| C1 | 1H | 2 | 2 | 0 | 0 | 0.010 | 100% | confirmed |", text)
        self.assertIn("| C2 | 1H | 2 | 0 | 2 | 2 | n/a | not_assessed | mismatch |", text)
        self.assertIn("Differential Diagnostic Peaks", text)
        self.assertIn("distinct from N-Me", text)


if __name__ == "__main__":
    unittest.main(verbosity=2)
