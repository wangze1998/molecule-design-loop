#!/usr/bin/env python3
"""Tests for property_provider.py and the property_providers package.

Run: python3 -m unittest test_property_provider.py

The xTB optimisation path is tested against a fake ``xtb`` executable written
into a temp dir, so these tests need neither a working xTB nor network access.
Tests that call a real xTB are in ``TestRealXTB`` and skip when none is on PATH.
"""
import csv
import json
import os
import shutil
import sqlite3
import stat
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

HERE = Path(os.path.dirname(os.path.abspath(__file__)))
SCRIPT = HERE / "property_provider.py"
sys.path.insert(0, str(HERE))

from property_providers import PROVIDER_CLASSES, StubProvider, XTBProvider  # noqa: E402
from property_providers.base import (EVIDENCE_STUB, Answer, ProviderError,  # noqa: E402
                                     canonical_identity, geometry_digest)
from property_providers.cache import ResultCache, cache_key  # noqa: E402
from property_providers.xtb_provider import parse_xtb_output  # noqa: E402

try:
    import rdkit  # noqa: F401
    HAVE_RDKIT = True
except ImportError:  # pragma: no cover
    HAVE_RDKIT = False


def run_cli(*args, env=None, expect_ok=True):
    proc = subprocess.run([sys.executable, str(SCRIPT), *map(str, args)],
                          capture_output=True, text=True, env={**os.environ, **(env or {})})
    if expect_ok and proc.returncode != 0:
        raise AssertionError(f"command failed ({proc.returncode}):\n{proc.stdout}\n{proc.stderr}")
    return proc


def write_csv(path, rows):
    fields = list(dict.fromkeys(k for row in rows for k in row))
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fields)
        writer.writeheader()
        writer.writerows(rows)


def read_csv(path):
    with open(path, newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


# A fake xtb. FAKE_XTB_MODE selects: ok | noconv | break | sleep | crash.
FAKE_XTB = textwrap.dedent('''\
    #!{python}
    import os, sys, time
    if "--version" in sys.argv:
        print("      * xtb version 9.9.9 (fake123) compiled by test")
        sys.exit(0)
    mode = os.environ.get("FAKE_XTB_MODE", "ok")
    lines = open("input.xyz").read().strip().splitlines()
    if mode == "sleep":
        time.sleep(30)
    if mode == "crash":
        sys.stderr.write("Fortran runtime error\\n")
        sys.exit(2)
    if "--opt" in sys.argv:
        out = list(lines)
        if mode == "break":
            # move the last atom (a hydrogen) 5 A away: one bond lost
            parts = out[-1].split()
            parts[1] = str(float(parts[1]) + 5.0)
            out[-1] = "  ".join(parts)
        open("xtbopt.xyz", "w").write("\\n".join(out) + "\\n")
    print("          ...")
    print("        10        2.0000           -0.3149495             -8.5701 (HOMO)")
    print("        11        0.0000           -0.0510449             -1.3890 (LUMO)")
    print("molecular dipole:")
    print("                 x           y           z       tot (Debye)")
    print(" q only:        0.100       0.000       0.000")
    print("   full:        0.500       0.000       0.000       1.234")
    print("molecular quadrupole (traceless):")
    print("   full:        1.393       0.001       1.393      -0.060       0.040      -2.786")
    print("")
    if "--opt" in sys.argv and mode != "noconv":
        print("   *** GEOMETRY OPTIMIZATION CONVERGED AFTER 7 ITERATIONS ***")
    print("          | TOTAL ENERGY              -11.393351578 Eh   |")
    print("          | HOMO-LUMO GAP               7.181100000 eV   |")
''')


def make_fake_xtb(directory: Path) -> Path:
    path = directory / "xtb"
    path.write_text(FAKE_XTB.format(python=sys.executable), encoding="utf-8")
    path.chmod(path.stat().st_mode | stat.S_IXUSR | stat.S_IXGRP | stat.S_IXOTH)
    return path


XTB_PROPS = "total_energy,homo,lumo,homo_lumo_gap,dipole,opt_status"


# --------------------------------------------------------------------------


class TestRegistry(unittest.TestCase):
    def test_list_names_every_provider(self):
        out = run_cli("list").stdout
        for name in ("rdkit", "xtb", "stub"):
            self.assertIn(name, out)
        self.assertIn(EVIDENCE_STUB, out)

    def test_only_xtb_is_geometry_dependent_and_only_stub_needs_opt_in(self):
        self.assertTrue(PROVIDER_CLASSES["xtb"].geometry_dependent)
        self.assertFalse(PROVIDER_CLASSES["rdkit"].geometry_dependent)
        self.assertTrue(PROVIDER_CLASSES["stub"].needs_opt_in)
        self.assertFalse(PROVIDER_CLASSES["xtb"].needs_opt_in)

    def test_answer_strips_a_number_from_a_failed_value(self):
        answer = Answer({"dipole": (0.0, "fail", "boom")})
        self.assertEqual(answer.values["dipole"][0], "")


@unittest.skipUnless(HAVE_RDKIT, "RDKit required")
class TestStubAndCache(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        d = Path(self.tmp.name)
        self.cands = d / "c.csv"
        write_csv(self.cands, [{"candidate_id": "c1", "smiles": "c1ccccc1"},
                               {"candidate_id": "c2", "smiles": "CCO"}])
        self.out = d / "p.csv"
        self.cache = d / "cache.sqlite"

    def tearDown(self):
        self.tmp.cleanup()

    def stub(self, *extra, props="homo_lumo_gap,dipole"):
        return run_cli("run", "--candidates", self.cands, "--properties", props,
                       "--provider", "stub", "--allow-stub", "--out", self.out, *extra)

    def test_stub_is_refused_without_opt_in(self):
        proc = run_cli("run", "--candidates", self.cands, "--properties", "dipole",
                       "--provider", "stub", "--out", self.out, expect_ok=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("not evidence", proc.stdout + proc.stderr)

    def test_stub_value_does_not_depend_on_what_else_was_requested(self):
        self.stub(props="dipole")
        alone = {r["candidate_id"]: r["value"] for r in read_csv(self.out)}
        self.stub(props="homo_lumo_gap,dipole,total_energy")
        together = {r["candidate_id"]: r["value"] for r in read_csv(self.out)
                    if r["property"] == "dipole"}
        self.assertEqual(alone, together)

    def test_second_run_is_served_from_the_cache(self):
        self.stub("--cache", self.cache)
        self.assertEqual({r["cache"] for r in read_csv(self.out)}, {"miss"})
        self.stub("--cache", self.cache)
        self.assertEqual({r["cache"] for r in read_csv(self.out)}, {"hit"})

    def test_refresh_recomputes(self):
        self.stub("--cache", self.cache)
        self.stub("--cache", self.cache, "--refresh")
        self.assertEqual({r["cache"] for r in read_csv(self.out)}, {"miss"})

    def test_cache_uses_wal_journal(self):
        self.stub("--cache", self.cache)
        mode = sqlite3.connect(self.cache).execute("PRAGMA journal_mode").fetchone()[0]
        self.assertEqual(mode.lower(), "wal")

    def test_cache_subcommand_reports_and_purges(self):
        self.stub("--cache", self.cache)
        self.assertEqual(json.loads(run_cli("cache", "--cache", self.cache).stdout)["entries"], 4)
        run_cli("cache", "--cache", self.cache, "--purge")
        self.assertEqual(json.loads(run_cli("cache", "--cache", self.cache).stdout)["entries"], 0)

    def test_rdkit_descriptors_are_real_and_unparseable_smiles_fail_without_a_number(self):
        write_csv(self.cands, [{"candidate_id": "ok", "smiles": "CCO"},
                               {"candidate_id": "bad", "smiles": "C1CC"}])
        run_cli("run", "--candidates", self.cands, "--properties", "mw,clogp",
                "--provider", "rdkit", "--out", self.out)
        rows = {(r["candidate_id"], r["property"]): r for r in read_csv(self.out)}
        self.assertAlmostEqual(float(rows[("ok", "mw")]["value"]), 46.069, places=2)
        self.assertEqual(rows[("bad", "mw")]["status"], "fail")
        self.assertEqual(rows[("bad", "mw")]["value"], "")


class TestCacheKey(unittest.TestCase):
    BASE = dict(identity="CCO", prop="total_energy", provider="xtb", method="GFN2-xTB/opt-normal",
                params_hash="p", tool_version="xtb-6.7.1", geometry_key="g1", charge=0,
                multiplicity=1)

    def key(self, **change):
        return cache_key(**{**self.BASE, **change})

    def test_two_conformers_of_one_molecule_get_different_keys(self):
        self.assertNotEqual(self.key(), self.key(geometry_key="g2"))

    def test_charge_spin_method_params_and_tool_version_all_separate_entries(self):
        for change in (dict(charge=1), dict(multiplicity=3), dict(method="GFN1-xTB/opt-normal"),
                       dict(params_hash="q"), dict(tool_version="xtb-6.6.0")):
            with self.subTest(**change):
                self.assertNotEqual(self.key(), self.key(**change))

    def test_geometry_key_not_identity_decides_a_3d_entry(self):
        # Same geometry, identity spelled differently: same entry.
        self.assertEqual(self.key(identity="OCC"), self.key())

    def test_identity_decides_a_2d_entry(self):
        a = cache_key(identity="CCO", prop="mw", provider="rdkit", method="rdkit",
                      params_hash="p", tool_version="rdkit-x")
        b = cache_key(identity="CCN", prop="mw", provider="rdkit", method="rdkit",
                      params_hash="p", tool_version="rdkit-x")
        self.assertNotEqual(a, b)

    def test_failures_are_stored_but_not_served_unless_asked(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "c.sqlite"
            cache = ResultCache(path)
            cache.put("k", {"status": "fail", "value": "", "provider": "xtb"})
            self.assertIsNone(cache.get("k"))
            cache.close()
            self.assertIsNotNone(ResultCache(path, reuse_failed=True).get("k"))

    def test_geometry_digest_ignores_float_noise_but_not_real_motion(self):
        a = "2\n\nH 0.0 0.0 0.0\nH 0.0 0.0 0.74\n"
        noisy = "2\n\nH 0.00000001 0.0 0.0\nH 0.0 0.0 0.74000002\n"
        moved = "2\n\nH 0.0 0.0 0.0\nH 0.0 0.0 0.75\n"
        self.assertEqual(geometry_digest(a), geometry_digest(noisy))
        self.assertNotEqual(geometry_digest(a), geometry_digest(moved))


@unittest.skipUnless(HAVE_RDKIT, "RDKit required")
class TestElectronicState(unittest.TestCase):
    def state(self, smiles, **row):
        from rdkit import Chem
        return XTBProvider(binary="").electronic_state(row, Chem.MolFromSmiles(smiles))

    def test_charge_comes_from_the_smiles(self):
        self.assertEqual(self.state("CC(=O)[O-]"), (-1, 1))
        self.assertEqual(self.state("C[NH3+]"), (1, 1))

    def test_a_radical_is_a_doublet(self):
        self.assertEqual(self.state("[CH3]"), (0, 2))

    def test_a_charge_column_that_contradicts_the_smiles_is_refused(self):
        with self.assertRaisesRegex(ProviderError, "formal charge"):
            self.state("CCO", charge="1")

    def test_an_impossible_multiplicity_is_refused(self):
        with self.assertRaisesRegex(ProviderError, "inconsistent"):
            self.state("CCO", multiplicity="2")  # even electron count, doublet


@unittest.skipUnless(HAVE_RDKIT, "RDKit required")
class TestXTBWithFakeBinary(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.fake = make_fake_xtb(self.dir)
        self.cands = self.dir / "c.csv"
        write_csv(self.cands, [{"candidate_id": "etoh", "smiles": "CCO"}])
        self.out = self.dir / "p.csv"
        self.wide = self.dir / "ROUND_1_XTB_RESULTS.csv"
        self.cache = self.dir / "cache.sqlite"
        self.jobs = self.dir / "xtb_jobs"

    def tearDown(self):
        self.tmp.cleanup()

    def run_xtb(self, mode="ok", *extra, expect_ok=True):
        return run_cli("run", "--candidates", self.cands, "--properties", XTB_PROPS,
                       "--provider", "xtb", "--xtb-binary", self.fake, "--jobs-dir", self.jobs,
                       "--cache", self.cache, "--out", self.out, "--xtb-results", self.wide,
                       *extra, env={"FAKE_XTB_MODE": mode}, expect_ok=expect_ok)

    def test_converged_run_passes_is_cached_and_keeps_its_raw_output(self):
        self.run_xtb("ok")
        wide = read_csv(self.wide)[0]
        self.assertEqual(wide["xtb_status"], "pass")
        self.assertAlmostEqual(float(wide["energy_hartree"]), -11.393351578)
        self.assertAlmostEqual(float(wide["dipole_debye"]), 1.234)  # not the quadrupole zz
        self.assertEqual(wide["charge"], "0")
        self.assertEqual(wide["multiplicity"], "1")
        self.assertIn("single_conformer", wide["geometry_warning"])
        self.assertEqual(wide["tool_version"], "xtb-9.9.9+fake123")
        self.assertTrue((Path(wide["raw_output_dir"]) / "xtb.out").is_file())
        self.assertEqual({r["cache"] for r in read_csv(self.out)}, {"miss"})
        self.run_xtb("ok")
        self.assertEqual({r["cache"] for r in read_csv(self.out)}, {"hit"})
        self.assertEqual(read_csv(self.wide)[0]["xtb_status"], "pass")

    def test_non_converged_optimisation_fails_and_is_retried_next_time(self):
        self.run_xtb("noconv")
        wide = read_csv(self.wide)[0]
        self.assertEqual(wide["xtb_status"], "fail")
        self.assertIn("did not converge", wide["notes"])
        self.assertEqual(wide["energy_hartree"], "")
        self.run_xtb("ok")
        self.assertEqual(read_csv(self.wide)[0]["xtb_status"], "pass")

    def test_a_bond_broken_during_optimisation_is_a_failure_not_a_result(self):
        self.run_xtb("break")
        wide = read_csv(self.wide)[0]
        self.assertEqual(wide["xtb_status"], "fail")
        self.assertIn("topology changed", wide["notes"])
        self.assertIn("lost", wide["notes"])
        self.assertEqual(wide["energy_hartree"], "")
        stats = json.loads(run_cli("cache", "--cache", self.cache).stdout)
        self.assertEqual(stats["statuses"].get("ok", 0), 0)

    def test_a_crash_is_a_failure_with_empty_values(self):
        self.run_xtb("crash")
        wide = read_csv(self.wide)[0]
        self.assertEqual(wide["xtb_status"], "fail")
        self.assertIn("exit 2", wide["notes"])
        for column in ("energy_hartree", "homo_ev", "lumo_ev", "gap_ev", "dipole_debye"):
            self.assertEqual(wide[column], "")

    def test_one_stuck_molecule_times_out_alone(self):
        self.run_xtb("sleep", "--timeout", "1")
        self.assertIn("timeout", read_csv(self.wide)[0]["notes"])

    def test_a_different_embedding_seed_is_a_different_conformer_and_misses(self):
        self.run_xtb("ok")
        self.run_xtb("ok", "--embed-seed", "7")
        self.assertEqual({r["cache"] for r in read_csv(self.out)}, {"miss"})

    def test_missing_binary_is_not_run(self):
        run_cli("run", "--candidates", self.cands, "--properties", "dipole", "--provider", "xtb",
                "--xtb-binary", self.dir / "nope", "--out", self.out, "--xtb-results", self.wide)
        # A path that does not exist is passed through and fails to start.
        self.assertIn(read_csv(self.wide)[0]["xtb_status"], ("fail", "not_run"))

    def test_polymer_columns_are_carried_into_the_schema_table(self):
        write_csv(self.cands, [{"candidate_id": "p1", "smiles": "CC(=O)NCC(=O)NC",
                                "model_type": "capped_oligomer", "oligomer_n": "2"}])
        self.run_xtb("ok")
        wide = read_csv(self.wide)[0]
        self.assertEqual(wide["model_type"], "capped_oligomer")
        self.assertEqual(wide["oligomer_n"], "2")


@unittest.skipUnless(HAVE_RDKIT, "RDKit required")
class TestDownstreamReadsTheSchemaTable(unittest.TestCase):
    """Step 9.5 reads ROUND_N_XTB_RESULTS.csv through build_gemini_inputs.py. A
    table in any other layout reaches the reviewer as a packet of empty cells."""

    def test_build_gemini_inputs_finds_every_core_column(self):
        import build_gemini_inputs as bgi
        with tempfile.TemporaryDirectory() as tmp:
            tmp = Path(tmp)
            fake = make_fake_xtb(tmp)
            cands = tmp / "c.csv"
            write_csv(cands, [{"candidate_id": "etoh", "smiles": "CCO"}])
            wide = tmp / "ROUND_1_XTB_RESULTS.csv"
            run_cli("run", "--candidates", cands, "--properties", XTB_PROPS, "--provider", "xtb",
                    "--xtb-binary", fake, "--out", tmp / "p.csv", "--xtb-results", wide,
                    env={"FAKE_XTB_MODE": "ok"})
            body, missing = bgi.csv_subset(str(wide), bgi.XTB_EVIDENCE_COLUMNS,
                                           bgi.XTB_COLUMN_ALIASES)
            core = {"candidate_id", "xtb_status", "xtb_command", "energy_hartree", "homo_ev",
                    "lumo_ev", "gap_ev", "dipole_debye", "geometry_warning", "notes"}
            self.assertEqual(core & set(missing), set())
            self.assertIn("-11.393351578", body)


class TestParsing(unittest.TestCase):
    # Real GFN2-xTB 6.7.1 output for benzene: the dipole is 0, and the quadrupole
    # block below it also has a `full:` line whose last number is -2.786.
    BENZENE = """
molecular dipole:
                 x           y           z       tot (Debye)
 q only:        0.000      -0.000       0.000
   full:        0.000      -0.000       0.000       0.000
molecular quadrupole (traceless):
                xx          xy          yy          xz          yz          zz
 q only:        0.648       0.000       0.648      -0.028       0.019      -1.296
  q+dip:        2.775       0.001       2.776      -0.119       0.080      -5.552
   full:        1.393       0.001       1.393      -0.060       0.040      -2.786
"""

    def test_dipole_is_read_from_the_dipole_block_not_the_quadrupole(self):
        self.assertEqual(parse_xtb_output(self.BENZENE)["dipole"], 0.0)

    def test_nothing_found_is_none_never_zero(self):
        for key, value in parse_xtb_output("").items():
            self.assertIsNone(value, key)

    def test_last_occurrence_wins(self):
        text = "| TOTAL ENERGY   -1.0 Eh |\n| TOTAL ENERGY   -2.5 Eh |\n"
        self.assertEqual(parse_xtb_output(text)["total_energy"], -2.5)


@unittest.skipUnless(HAVE_RDKIT and shutil.which("xtb"), "a real xtb on PATH is required")
class TestRealXTB(unittest.TestCase):
    """Single points only: some xtb builds crash while printing optimiser progress."""

    def test_benzene_single_point_has_no_dipole(self):
        with tempfile.TemporaryDirectory() as tmp:
            provider = XTBProvider({"opt": None}, jobs_dir=tmp)
            answer = provider.answer({"candidate_id": "bz", "smiles": "c1ccccc1"},
                                     ["dipole", "homo_lumo_gap", "total_energy"])
            self.assertEqual(answer.values["dipole"][1], "ok", answer.values)
            self.assertLess(answer.values["dipole"][0], 0.05)
            self.assertGreater(answer.values["homo_lumo_gap"][0], 0)
            self.assertLess(answer.values["total_energy"][0], 0)


def state_file(directory: Path, proxy_name: str, status: str = "frozen", proxy_id="px_r1_01"):
    path = directory / "DESIGN_LOOP_STATE.json"
    path.write_text(json.dumps({"schema_version": "1.4", "invalidated_proxies": [{
        "proxy_id": proxy_id, "proxy_name": proxy_name, "invalidated_in_round": 1,
        "reason": "measured trend ran opposite", "evidence_ref":
        "ROUND_1_EXPERIMENT_RESULTS.csv:c7", "replacement_hypothesis": "measure it directly",
        "status": status}]}), encoding="utf-8")
    return path


class TestGateMatching(unittest.TestCase):
    def gate(self, name, provider="xtb", method="GFN2-xTB/opt-normal", prop="dipole",
             status="frozen"):
        from property_providers.state import gate
        return gate([{"proxy_name": name, "status": status}], provider, method, prop)

    def test_exact_names_match(self):
        for name in ("dipole", "xtb", "GFN2-xTB/opt-normal", "xtb:dipole", "xtb_dipole"):
            with self.subTest(name=name):
                self.assertIsNotNone(self.gate(name))

    def test_a_substring_does_not_match(self):
        self.assertIsNone(self.gate("gap", prop="homo_lumo_gap"))
        self.assertIsNone(self.gate("dip"))

    def test_reinstated_never_gates(self):
        from property_providers.state import load_proxies
        with tempfile.TemporaryDirectory() as tmp:
            path = state_file(Path(tmp), "dipole", status="reinstated")
            self.assertEqual(load_proxies(str(path)), [])


@unittest.skipUnless(HAVE_RDKIT, "RDKit required")
class TestFrozenProxies(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.fake = make_fake_xtb(self.dir)
        self.cands = self.dir / "c.csv"
        write_csv(self.cands, [{"candidate_id": "etoh", "smiles": "CCO"}])
        self.out = self.dir / "p.csv"
        self.cache = self.dir / "cache.sqlite"

    def tearDown(self):
        self.tmp.cleanup()

    def run_xtb(self, *extra, expect_ok=True):
        return run_cli("run", "--candidates", self.cands, "--properties", "dipole,total_energy",
                       "--provider", "xtb", "--xtb-binary", self.fake, "--cache", self.cache,
                       "--out", self.out, *extra, env={"FAKE_XTB_MODE": "ok"},
                       expect_ok=expect_ok)

    def test_run_stops_on_a_frozen_source(self):
        state = state_file(self.dir, "dipole")
        proc = self.run_xtb("--state", state, expect_ok=False)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("froze", proc.stdout + proc.stderr)

    def test_a_value_cached_before_the_freeze_is_not_served_after_it(self):
        self.run_xtb()  # round 1: dipole computed and cached
        self.assertEqual({r["cache"] for r in read_csv(self.out)}, {"miss"})
        state = state_file(self.dir, "dipole")  # round 3: an experiment froze it
        self.run_xtb("--state", state, "--ignore-frozen")
        rows = {r["property"]: r for r in read_csv(self.out)}
        self.assertEqual(rows["dipole"]["cache"], "refused_frozen")
        self.assertEqual(rows["dipole"]["value"], "")
        self.assertEqual(rows["dipole"]["gate"], "frozen:px_r1_01")
        self.assertEqual(rows["total_energy"]["cache"], "hit")  # unrelated property unaffected

    def test_a_demoted_source_computes_but_is_labelled(self):
        state = state_file(self.dir, "xtb:dipole", status="demoted")
        wide = self.dir / "w.csv"
        self.run_xtb("--state", state, "--xtb-results", wide)
        rows = {r["property"]: r for r in read_csv(self.out)}
        self.assertEqual(rows["dipole"]["status"], "ok")
        self.assertEqual(rows["dipole"]["gate"], "demoted:px_r1_01")
        self.assertIn("cannot raise a score", read_csv(wide)[0]["notes"])


@unittest.skipUnless(HAVE_RDKIT, "RDKit required")
class TestPreflight(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = Path(self.tmp.name)
        self.fake = make_fake_xtb(self.dir)
        self.cands = self.dir / "c.csv"
        self.out = self.dir / "ROUND_1_PREFLIGHT.md"

    def tearDown(self):
        self.tmp.cleanup()

    def preflight(self, rows, props="dipole", *extra, expect_ok=True):
        write_csv(self.cands, rows)
        return run_cli("preflight", "--candidates", self.cands, "--properties", props,
                       "--provider", "rdkit,xtb", "--xtb-binary", self.fake, "--out", self.out,
                       *extra, expect_ok=expect_ok)

    def test_clean_round_has_no_blockers(self):
        self.preflight([{"candidate_id": "a", "smiles": "CCO"}])
        text = self.out.read_text("utf-8")
        self.assertIn("## Blockers\n\nNone.", text)
        self.assertIn("xtb-9.9.9+fake123", text)

    def test_unserved_property_is_a_blocker(self):
        self.preflight([{"candidate_id": "a", "smiles": "CCO"}], props="dipole,melting_point")
        self.assertIn("**No provider** serves melting_point", self.out.read_text("utf-8"))

    def test_a_charge_contradiction_is_caught_before_approval(self):
        self.preflight([{"candidate_id": "ion", "smiles": "CC(=O)[O-]", "charge": "0"},
                        {"candidate_id": "ok", "smiles": "CC(=O)[O-]"}])
        text = self.out.read_text("utf-8")
        self.assertIn("| ion | xtb | charge column says 0 but the SMILES has formal charge -1 |", text)
        self.assertNotIn("| ok |", text)

    def test_an_unparseable_structure_is_listed(self):
        self.preflight([{"candidate_id": "bad", "smiles": "C1CC"}])
        self.assertIn("| bad | structure | unparseable SMILES |", self.out.read_text("utf-8"))

    def test_frozen_is_a_blocker_and_demoted_is_a_note_with_its_evidence(self):
        state = state_file(self.dir, "dipole")
        self.preflight([{"candidate_id": "a", "smiles": "CCO"}], "dipole", "--state", state)
        text = self.out.read_text("utf-8")
        self.assertIn("**Frozen source**", text)
        self.assertIn("ROUND_1_EXPERIMENT_RESULTS.csv:c7", text)
        self.assertIn("measure it directly", text)
        state = state_file(self.dir, "dipole", status="demoted")
        self.preflight([{"candidate_id": "a", "smiles": "CCO"}], "dipole", "--state", state)
        text = self.out.read_text("utf-8")
        self.assertIn("## Notes", text)
        self.assertIn("Demoted source", text)

    def test_missing_xtb_is_a_blocker(self):
        write_csv(self.cands, [{"candidate_id": "a", "smiles": "CCO"}])
        run_cli("preflight", "--candidates", self.cands, "--properties", "dipole",
                "--provider", "xtb", "--xtb-binary", self.dir / "absent", "--out", self.out)
        self.assertIn("xtb is not available", self.out.read_text("utf-8"))

    def test_strict_exits_two_on_a_blocker(self):
        proc = self.preflight([{"candidate_id": "bad", "smiles": "C1CC"}], "dipole", "--strict",
                              expect_ok=False)
        self.assertEqual(proc.returncode, 2)


@unittest.skipUnless(HAVE_RDKIT, "RDKit required")
class TestFixtureProvider(unittest.TestCase):
    HEADER = "smiles,property,value,unit,source,verified\n"

    def table(self, tmp, body):
        path = Path(tmp) / "fixture.csv"
        path.write_text(self.HEADER + body, encoding="utf-8")
        return path

    def test_any_spelling_of_the_structure_finds_its_row_and_unverified_is_flagged(self):
        from property_providers import FixtureProvider
        with tempfile.TemporaryDirectory() as tmp:
            path = self.table(tmp, "c1ccccc1,logp_exp,2.13,log Kow,Some citation,no\n")
            provider = FixtureProvider(path=path)
            self.assertEqual(provider.provides, frozenset({"logp_exp"}))
            self.assertEqual(provider.evidence_level, "论文时期结论")
            value, status, detail = provider.answer({"smiles": "C1=CC=CC=C1"},
                                                    ["logp_exp"]).values["logp_exp"]
            self.assertEqual((value, status), (2.13, "ok"))
            self.assertTrue(detail.startswith("未核原文"))

    def test_verified_rows_carry_no_flag(self):
        from property_providers import FixtureProvider
        with tempfile.TemporaryDirectory() as tmp:
            provider = FixtureProvider(path=self.table(tmp, "CCO,logp_exp,-0.31,,Cite,yes\n"))
            detail = provider.answer({"smiles": "CCO"}, ["logp_exp"]).values["logp_exp"][2]
            self.assertNotIn("未核原文", detail)

    def test_a_row_without_a_source_refuses_the_table(self):
        from property_providers import FixtureProvider
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ProviderError, "no source"):
                FixtureProvider(path=self.table(tmp, "CCO,logp_exp,-0.31,,,no\n"))

    def test_a_duplicate_row_is_refused(self):
        from property_providers import FixtureProvider
        with tempfile.TemporaryDirectory() as tmp:
            with self.assertRaisesRegex(ProviderError, "duplicates"):
                FixtureProvider(path=self.table(
                    tmp, "CCO,logp_exp,-0.31,,A,no\nOCC,logp_exp,-0.30,,B,no\n"))

    def test_a_structure_not_in_the_table_is_not_run(self):
        from property_providers import FixtureProvider
        with tempfile.TemporaryDirectory() as tmp:
            provider = FixtureProvider(path=self.table(tmp, "CCO,logp_exp,-0.31,,A,no\n"))
            self.assertEqual(provider.answer({"smiles": "CCN"}, ["logp_exp"]).values["logp_exp"][1],
                             "not_run")

    def test_editing_the_table_changes_the_tool_version(self):
        from property_providers import FixtureProvider
        with tempfile.TemporaryDirectory() as tmp:
            a = FixtureProvider(path=self.table(tmp, "CCO,logp_exp,-0.31,,A,no\n")).tool_version
            b = FixtureProvider(path=self.table(tmp, "CCO,logp_exp,-0.32,,A,no\n")).tool_version
            self.assertNotEqual(a, b)

    def test_cli_requires_a_table(self):
        with tempfile.TemporaryDirectory() as tmp:
            cands = Path(tmp) / "c.csv"
            write_csv(cands, [{"candidate_id": "a", "smiles": "CCO"}])
            proc = run_cli("run", "--candidates", cands, "--properties", "logp_exp",
                           "--provider", "fixture", "--out", Path(tmp) / "o.csv", expect_ok=False)
            self.assertIn("--fixture", proc.stdout + proc.stderr)


@unittest.skipUnless(HAVE_RDKIT and shutil.which("xtb") and os.environ.get("XTB_OPT_TESTS"),
                     "real-xtb optimisation tests run in the nightly job (XTB_OPT_TESTS=1)")
class TestRealXTBOptimisation(unittest.TestCase):
    """Some local xtb builds crash while printing optimiser progress, so the
    optimisation path against a real binary runs only where it is known to work."""

    def test_ethanol_optimises_converges_and_keeps_its_bonds(self):
        with tempfile.TemporaryDirectory() as tmp:
            provider = XTBProvider(jobs_dir=tmp)
            answer = provider.answer({"candidate_id": "etoh", "smiles": "CCO"},
                                     ["total_energy", "dipole", "opt_status"])
            self.assertEqual(answer.values["opt_status"][1], "ok", answer.values)
            self.assertTrue(answer.cacheable)
            self.assertNotIn("topology", answer.extra["geometry_warning"].replace("single_conformer", ""))


class TestIdentity(unittest.TestCase):
    @unittest.skipUnless(HAVE_RDKIT, "RDKit required")
    def test_canonical_smiles_keeps_stereo_and_charge(self):
        r, _ = canonical_identity("C[C@H](N)C(=O)O")
        s, _ = canonical_identity("C[C@@H](N)C(=O)O")
        self.assertNotEqual(r, s)
        self.assertIn("-", canonical_identity("CC(=O)[O-]")[0])

    def test_unparseable_smiles_raises(self):
        if not HAVE_RDKIT:
            self.skipTest("RDKit required")
        with self.assertRaises(ProviderError):
            canonical_identity("C1CC")


if __name__ == "__main__":
    unittest.main()
