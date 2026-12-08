# Benchmarks

Fixed design tasks replayed through the deterministic steps of the loop by
`molecule-design-loop/scripts/run_benchmark.py`. Each directory holds unchanging
inputs and a recorded `expected_summary.json`; `--check` diffs a fresh run
against the recording, and the test suite runs `--check` on every benchmark.

| benchmark | what it tests | properties from |
|---|---|---|
| `electronics_series` | the pipeline: build → filter → properties → ranking diagnostics behave as recorded (dominance, Pareto ranks, control handling) | RDKit (real) + stub (fabricated) |
| `logp_reference` | one chemical fact: RDKit Crippen clogP ranks eight aromatics like reported experimental logP (Kendall τ-b ≥ 0.6) | RDKit (real) + fixture (reported values) |

What a passing benchmark means: a change did not alter recorded behaviour, and
the clogP proxy still agrees with the reference ranking. What it does **not**
mean: that any prediction of the loop is right. Stub values are fabricated and
labelled `stub_not_evidence`; never read a benchmark as evidence about a
molecule.

The `logp_reference` fixture values are classic compilation values, checked by
the maintainer and marked `verified: yes`. A row added later without that check
must be marked `verified: no`; its values then carry `未核原文` in their detail.

Re-record after an intended change with `run_benchmark.py --benchmark <dir>
--update`, and say in the pull request why the recording moved.
