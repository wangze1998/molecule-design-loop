# Property Provider Protocol (Steps 7.5, 8–9)

How a candidate property is requested, who answers, what an answer may claim,
and when a stored answer may be served again.

## Contents

- [Why a provider instead of a hand-run calculation](#why-a-provider-instead-of-a-hand-run-calculation)
- [The request and its two outputs](#the-request-and-its-two-outputs)
- [Providers](#providers)
- [Evidence levels are stamped, not written](#evidence-levels-are-stamped-not-written)
- [What xTB must pass before a value counts](#what-xtb-must-pass-before-a-value-counts)
- [The result cache](#the-result-cache)
- [Frozen and demoted sources](#frozen-and-demoted-sources)
- [Preflight (Step 7.5)](#preflight-step-75)
- [Running a batch](#running-a-batch)
- [Adding a provider](#adding-a-provider)
- [What this protocol does not do](#what-this-protocol-does-not-do)

## Why a provider instead of a hand-run calculation

Until v0.9.0, Steps 8–9 were the only calculation with no script. The model ran
xTB, read numbers off the output and typed them into `ROUND_N_XTB_RESULTS.csv`
with an evidence label it chose. That is where a failed job could enter the
table as a number, where the same fragment was recomputed every round, and where
an optimisation that had quietly moved a proton could be reported under the
original candidate's name.

`scripts/property_provider.py run` makes the step a request: the caller names
the properties and the candidates; a provider answers and stamps its method,
parameters, tool version and evidence level.

## The request and its two outputs

```
property_provider.py run \
  --candidates molecule-design-stage/ROUND_1_FILTERED.csv \
  --properties total_energy,homo_lumo_gap,dipole,opt_status \
  --provider xtb \
  --cache molecule-design-stage/property_cache.sqlite \
  --jobs-dir molecule-design-stage/xtb_jobs \
  --out molecule-design-stage/ROUND_1_PROPERTIES.csv \
  --xtb-results molecule-design-stage/ROUND_1_XTB_RESULTS.csv
```

Run it only on the ids the user approved at Step 7: filter the CSV to those
rows first.

- `ROUND_N_PROPERTIES.csv` — one row per candidate × property, with full
  provenance: `canonical_smiles`, `inchikey`, `value`, `status`, `provider`,
  `method`, `params_hash`, `tool_version`, `geometry_key`, `evidence_level`,
  `cache`, `skill_version`, `detail`.
- `ROUND_N_XTB_RESULTS.csv` — the same xTB answers in the one-row-per-candidate
  layout [candidate_schema.md](candidate_schema.md) requires and Step 9.5 reads
  (`energy_hartree`, `homo_ev`, `lumo_ev`, `gap_ev`, `dipole_debye`, `charge`,
  `multiplicity`, `geometry_warning`, `raw_output_dir`, …). `xtb_status` is
  `pass`, `warn`, `fail` or `not_run`. Polymer columns present on the candidate
  row (`model_type`, `oligomer_n`, …) are carried through.

`status` in the property table is `ok`, `fail`, `not_run` or `unknown`. **The
value is empty for every status but `ok`** — a provider cannot return a number
with a failure, because the shared `Answer` type strips it.

## Providers

| provider | provides | geometry-dependent | evidence level | opt-in |
|---|---|---|---|---|
| `rdkit` | mw, clogp, tpsa, hbd, hba, rotatable_bonds, heavy_atoms | no | 计算模型 | — |
| `xtb` | total_energy, homo, lumo, homo_lumo_gap, dipole, opt_status | yes | 计算模型 | — |
| `stub` | the xtb set | no | `stub_not_evidence` | `--allow-stub` |
| `fixture` | whatever its `--fixture` table holds | no | 论文时期结论 | — |

`property_provider.py list` prints the same table from the code.

The `fixture` provider reads reported values from a static CSV
(`smiles,property,value,unit,source,verified`). Every row needs a `source`
(DOI or full citation) or the whole table is refused; rows match on canonical
SMILES; a row marked `verified: no` is served with `未核原文` at the start of its
detail, so the flag travels with the number. Its tool version is a digest of the
table, so editing the table invalidates cached values. Use it to set a computed
proxy against something that is not a computation — never to put a number into
a design round as if it had been measured here.

The `stub` provider fabricates reproducible numbers from the canonical SMILES so
the tests can run with no quantum chemistry installed. Its evidence level says
it is not evidence and the script refuses it without `--allow-stub`. **Never
pass `--allow-stub` in a design round.**

## Evidence levels are stamped, not written

The evidence level of every value comes from the provider class. A calculation
is `计算模型`; the stub is `stub_not_evidence`. A provider reading measured
values would carry `实测`, one reading a literature table `论文时期结论`. This is
the mechanical half of "a number carries where it came from". What a number is
allowed to *support* is still decided at Step 9.5
([claim-audit-protocol.md](claim-audit-protocol.md)).

## What xTB must pass before a value counts

Before running:

- **Charge** is the formal charge of the SMILES. A `charge` column that disagrees
  is a failure, not an override: either the SMILES or the column is wrong.
- **Multiplicity** is the number of radical electrons + 1 unless a
  `multiplicity` column gives it; either way it must be consistent with the
  electron count.

After running:

- the process exited 0, and for an optimisation the output says the geometry
  optimisation converged;
- **the bond graph perceived from the optimised geometry equals the SMILES bond
  graph** (explicit hydrogens). A converged energy for a structure that lost a
  proton or opened a ring belongs to a different species. That is `fail`, with
  the bonds lost and gained in `notes`.

If the bond graph perceived from the *input* geometry already disagrees with the
SMILES (unusual bonding, where coordinate-based perception is unreliable), the
values are returned with `topology_unverified` in `geometry_warning`, `xtb_status`
is `warn`, and nothing is cached.

Every row also carries `single_conformer` in `geometry_warning`: one embedded
geometry is one conformer, and [xtb-integrity-rules.md](xtb-integrity-rules.md)
requires that to be visible.

## The result cache

`--cache` points at a SQLite file (WAL journal, 30 s busy timeout, so parallel
writers wait rather than fail). What the key contains depends on the property:

| kind | key |
|---|---|
| geometry-free (RDKit) | canonical isomeric SMILES + property + provider + method + params_hash + tool version |
| geometry-dependent (xTB) | geometry digest + charge + multiplicity + property + provider + method + params_hash + tool version |

The geometry digest is a hash of element symbols and coordinates rounded to
10⁻⁴ Å. That is the point of the second row: two conformers of one molecule
share a SMILES and an InChIKey and differ in energy, gap and dipole, and an
InChIKey carries no spin state. A cache keyed on identity would pin the first
conformer ever computed and serve it for every later one.

`params_hash` covers everything that changes the answer: GFN level,
optimisation level, solvent, and the whole conformer protocol (embedder, seed,
number of conformers, force-field pre-optimisation). Changing the seed is a new
conformer, so it misses. The tool version is in the key, so upgrading xTB never
serves an old build's numbers.

A value enters the cache only after it passed every check above. Failures are
stored but **not served** by default — a timeout or a killed job is often
transient, and a cached failure would lock that candidate out of later rounds.
`--reuse-failed` serves them; `--refresh` recomputes everything;
`property_provider.py cache --cache … --purge-status fail` clears them.

A hit is visible: the row says `cache=hit` and keeps the tool version and skill
version of the run that produced the value. Report reuse as reuse.

## Frozen and demoted sources

`invalidated_proxies[]` in `DESIGN_LOOP_STATE.json` lists computational proxies
an experiment falsified. Pass `--state` to `run` and `preflight`:

- **`frozen`** — the property is refused. `run` stops and names the proxy;
  with `--ignore-frozen` it continues and writes those rows as `not_run`,
  `cache=refused_frozen`, `gate=frozen:<proxy_id>`, so the refusal is visible.
- **`demoted`** — the value is computed but carries `gate=demoted:<proxy_id>`,
  and the xTB table's `notes` say it cannot raise a score (Step 11).
- **`reinstated`** — no restriction. Reinstating is a state edit with its own
  evidence, never a flag.

A proxy matches by exact name only: the property (`dipole`), the provider
(`xtb`), the method (`GFN2-xTB/opt-normal`), or a provider-qualified property
(`xtb:dipole`, `xtb_dipole`). Never by substring — a frozen `gap` must not
silently block `homo_lumo_gap`.

**The freeze is checked on every request, against the current state, before the
cache.** A value cached in round 1 is still in the cache when round 3 freezes its
proxy; if the verdict were stored with the value, the hit would carry round 1's
answer past round 3's experiment.

## Preflight (Step 7.5)

Run before the Step 7 approval, so the problems reach the user while the
structures are still on the table rather than after the jobs have run:

```
property_provider.py preflight \
  --candidates molecule-design-stage/ROUND_1_FILTERED.csv \
  --properties total_energy,homo_lumo_gap,dipole \
  --provider xtb \
  --state molecule-design-stage/DESIGN_LOOP_STATE.json \
  --out molecule-design-stage/ROUND_1_PREFLIGHT.md
```

`ROUND_N_PREFLIGHT.md` has a routing table (property → provider, method, tool
version, evidence level, gate) and lists:

- **blockers** — a property no provider serves (an un-evidenced objective:
  declare it in `DESIGN_REPORT.md`, or drop it); a frozen source, with the
  experiment that froze it and the replacement hypothesis; xTB not available;
  and every candidate a provider would refuse — an unparseable structure, a
  missing required column, a `charge` column that contradicts the SMILES, a
  multiplicity the electron count does not allow, a geometry that cannot be
  embedded;
- **notes** — demoted sources.

Preflight runs no calculation. `--strict` exits 2 when there is a blocker.
Put the blockers into the Step 7 question.

## Running a batch

Each molecule runs in `<jobs-dir>/<candidate_id>/<geometry_key[:12]>/`, which
keeps `input.xyz`, `xtbopt.xyz` and the full `xtb.out` for the reviewer
(`raw_output_dir`). Each has its own `--timeout` (default 1800 s), so one stuck
molecule cannot stall the batch. Results are written to the cache as each
molecule finishes, so re-running after an interruption resumes rather than
restarts.

## Adding a provider

Add a module to `scripts/property_providers/` with a `Provider` subclass that
declares `name`, `provides`, `requires`, `evidence_level` and
`geometry_dependent`, and implements `answer(row, properties) -> Answer`
(and `cache_basis(row)` if the answer depends on a geometry). Register it in
`property_providers/__init__.py`, add tests, add a row to the table above.

A new provider must not need any change to a step in `SKILL.md`. If it does,
the boundary is in the wrong place.

## What this protocol does not do

- It does not decide which properties are worth computing. That is the spec.
- It does not decide what a number supports. That is Step 9.5.
- It does not turn a model result into a measurement: a `计算模型` value stays
  one however many rounds it is reused.
- It does not interpolate. A surrogate trained on this cache's own xTB rows
  would be validated against the data that trained it. If one is ever added, it
  must declare its own evidence level and applicability domain and fall back to
  a real calculation outside that domain.
