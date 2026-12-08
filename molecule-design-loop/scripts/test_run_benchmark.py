#!/usr/bin/env python3
"""Tests for run_benchmark.py. Run: python3 -m unittest test_run_benchmark.py

Every benchmark under benchmarks/ is replayed with --check here, so the PR test
job fails when a change moves a recorded result without re-recording it.
"""
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = HERE / "run_benchmark.py"
BENCHMARKS = HERE.parent.parent / "benchmarks"

try:
    import rdkit  # noqa: F401
    HAVE_RDKIT = True
except ImportError:  # pragma: no cover
    HAVE_RDKIT = False


def run_cli(*args, expect_ok=True):
    proc = subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True)
    if expect_ok and proc.returncode != 0:
        raise AssertionError(f"command failed ({proc.returncode}):\n{proc.stdout}\n{proc.stderr}")
    return proc


def benchmark_dirs():
    if not BENCHMARKS.is_dir():
        return []
    return sorted(p for p in BENCHMARKS.iterdir() if (p / "benchmark.json").is_file())


class TestRecordings(unittest.TestCase):
    def test_benchmarks_exist_and_are_recorded(self):
        self.assertTrue(benchmark_dirs(), "benchmarks/ should hold at least one task")
        for bench in benchmark_dirs():
            with self.subTest(benchmark=bench.name):
                self.assertTrue((bench / "expected_summary.json").is_file())

    def test_stub_values_are_never_recorded_as_evidence(self):
        for bench in benchmark_dirs():
            summary = json.loads((bench / "expected_summary.json").read_text("utf-8"))
            for prop, rows in summary["properties"].items():
                for row in rows:
                    if row["provider"] == "stub":
                        with self.subTest(benchmark=bench.name, prop=prop):
                            self.assertEqual(row["evidence_level"], "stub_not_evidence")

    def test_unverified_fixture_values_say_so(self):
        for bench in benchmark_dirs():
            summary = json.loads((bench / "expected_summary.json").read_text("utf-8"))
            for rows in summary["properties"].values():
                for row in rows:
                    if row["provider"] == "fixture":
                        self.assertIn("unverified_source", row)

    def test_every_recorded_check_passed(self):
        for bench in benchmark_dirs():
            summary = json.loads((bench / "expected_summary.json").read_text("utf-8"))
            for check in summary.get("checks", []):
                with self.subTest(benchmark=bench.name, check=check["x"] + "~" + check["y"]):
                    self.assertTrue(check["passed"])


@unittest.skipUnless(HAVE_RDKIT, "RDKit is required to replay a benchmark")
class TestReplay(unittest.TestCase):
    def test_every_benchmark_matches_its_recording(self):
        proc = run_cli("--all", "--check")
        for bench in benchmark_dirs():
            self.assertIn(f"{bench.name}: matches", proc.stdout)

    def test_replay_is_deterministic(self):
        bench = benchmark_dirs()[0]
        first = json.loads(run_cli("--benchmark", bench).stdout)
        second = json.loads(run_cli("--benchmark", bench).stdout)
        self.assertEqual(first, second)

    def copy(self, tmp, name):
        target = Path(tmp) / name
        shutil.copytree(BENCHMARKS / name, target)
        return target

    def test_a_moved_result_fails_check_and_shows_the_diff(self):
        with tempfile.TemporaryDirectory() as tmp:
            bench = self.copy(tmp, benchmark_dirs()[0].name)
            summary = json.loads((bench / "expected_summary.json").read_text("utf-8"))
            summary["candidate_ids"].append("GHOST")
            (bench / "expected_summary.json").write_text(json.dumps(summary), encoding="utf-8")
            proc = run_cli("--benchmark", bench, "--check", expect_ok=False)
            self.assertEqual(proc.returncode, 1)
            self.assertIn("DIFFERS", proc.stdout)
            self.assertIn("GHOST", proc.stdout)

    def test_a_failing_chemistry_check_fails_even_without_check_mode(self):
        """Shuffle the reference values: the proxy no longer ranks like the experiment."""
        if not (BENCHMARKS / "logp_reference").is_dir():
            self.skipTest("logp_reference benchmark absent")
        with tempfile.TemporaryDirectory() as tmp:
            bench = self.copy(tmp, "logp_reference")
            lines = (bench / "fixture_logp.csv").read_text("utf-8").splitlines()
            header, rows = lines[0], lines[1:]
            values = [r.split(",")[2] for r in rows]
            values = values[::-1]  # reverse the experimental order
            rows = [",".join(r.split(",")[:2] + [v] + r.split(",")[3:]) for r, v in zip(rows, values)]
            (bench / "fixture_logp.csv").write_text("\n".join([header] + rows) + "\n", "utf-8")
            proc = run_cli("--benchmark", bench, expect_ok=False)
            self.assertEqual(proc.returncode, 1)
            self.assertIn("CHECK FAILED", proc.stdout)
            proc = run_cli("--benchmark", bench, "--update", expect_ok=False)
            self.assertIn("not recording", proc.stdout)

    def test_update_then_check_round_trips(self):
        with tempfile.TemporaryDirectory() as tmp:
            bench = self.copy(tmp, benchmark_dirs()[0].name)
            (bench / "expected_summary.json").unlink()
            run_cli("--benchmark", bench, "--update")
            run_cli("--benchmark", bench, "--check")

    def test_missing_benchmark_json_is_refused(self):
        with tempfile.TemporaryDirectory() as tmp:
            proc = run_cli("--benchmark", tmp, "--check", expect_ok=False)
            self.assertIn("benchmark.json", proc.stdout + proc.stderr)


if __name__ == "__main__":
    unittest.main()
