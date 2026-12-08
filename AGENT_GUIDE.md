# ArtArmAi (Molecule Design Loop) Agent Guide

**For AI agents reading this repo.** If you are a human, start with [README.md](README.md).

`molecule-design-loop` is an agent skill (Claude Code and Codex) for constraint-driven molecular design. It turns a Markdown design brief into a reviewable candidate loop:

```text
[optional image extraction (0.5)]
→ design_spec.md
→ [Zotero extraction (1.5-A) || active search (1.5-B)]  ← parallel
→ LIT_PACKET.md (merged)
→ ROUND_N_CANDIDATES.csv
→ ROUND_N_GEMINI_ADVERSARIAL_REVIEW.md              ← Step 3.5
→ ROUND_N_FILTERED.csv (RDKit)
→ ROUND_N_SYNTHESIS_FEASIBILITY.csv
→ ROUND_N_NOVELTY_CHECK.md                           ← Step 5.5
→ ROUND_N_CANDIDATE_GALLERY.html
→ user approval checkpoint                           ← mandatory
→ ROUND_N_XTB_RESULTS.csv
→ ROUND_N_CLAIM_AUDIT.md                             ← Step 9.5
→ ROUND_N_NMR_PREDICTIONS.csv (optional)             ← Step 9.7
→ ROUND_N_NMR_VERIFICATION.md (when exp. data)       ← Step 9.7
→ ROUND_N_DECISION.md (Gemini + Pareto)
→ next round or DESIGN_REPORT.md
```

## Invocation

Codex:

```text
/molecule-design-loop "/path/to/design_spec.md"
```

Optional companion:

```text
/research-lit "topic"
```

If no design brief exists, start from:

- `examples/example_design_spec.md`
- `molecule-design-loop/templates/design_spec_template.md`

## When To Use This Skill

Use it when the user wants a molecule design loop with:

- explicit hard constraints
- interpretable candidate edits
- deterministic RDKit triage
- human review before xTB
- xTB used as low-cost evidence rather than as final judgment

Do not use it when the user wants xTB alone, docking alone, or unconstrained novelty generation.

## Context Rules

This loop writes large files; reading them whole is the main way a run becomes
expensive. Four rules, stated in full in SKILL.md:

1. **Read narrowly.** Open the one reference the current step names. Never `cat` a
   candidate CSV, a gallery or a literature packet — use `scripts/inspect_round.py`.
   If output was spilled to a file for being too long, re-run it narrower instead of
   reading that file back.
2. **Generate, don't type.** Derived columns belong to `scripts/build_candidates.py`.
   Write judgement fields in a config; `--print-columns` shows the split.
3. **Pass paths, not payloads.** Build review packets with
   `scripts/build_gemini_inputs.py` and hand the selected reviewer the path.
4. **Hand off between stages.** Write `DESIGN_LOOP_STATE.json` and continue in a
   fresh session after Step 2, at the Step 7 approval, and between rounds.

One integrity rule belongs here too, because it is about what you may touch:

5. **Do not edit the skill during a run.** `SKILL.md`, `scripts/`, `references/` and
   `templates/` are read-only mid-round. If a rule looks wrong, write
   `ROUND_N_CHANGE_REQUEST.md` from `templates/change_request_template.md` and stop.
   `scripts/provenance.py` snapshots the skill at Step 3 and verifies it before Steps
   7, 11 and 12; a failed verify stops the round.

## Core Files

- `molecule-design-loop/SKILL.md` — main specification
- `molecule-design-loop/scripts/build_candidates.py` — one YAML config to `ROUND_N_CANDIDATES.csv`; derives the mechanical columns and validates every structure
- `molecule-design-loop/scripts/build_gemini_inputs.py` — Step 3.5 / 5.5 / 9.5 review packets from the round files
- `molecule-design-loop/scripts/reviewer_route.py` — Step 0 reviewer / search backend selection, safe fallback, independence check
- `molecule-design-loop/scripts/inspect_round.py` — bounded views of a round file (stdlib only)
- `molecule-design-loop/scripts/rdkit_filter_candidates.py` — filter and annotate candidate CSV files
- `molecule-design-loop/scripts/render_candidate_gallery.py` — render HTML gallery from filtered CSV
- `molecule-design-loop/scripts/ranking_diagnostics.py` — deterministic Step 11 ranking diagnostics (dominance, pareto/shadow ranks, τ-b redundancy matrix); stdlib only
- `molecule-design-loop/scripts/provenance.py` — snapshot / verify / diff of the skill files, spec and environment a round ran on; stdlib only
- `molecule-design-loop/scripts/synthesis_gate_helper.py` — validate Step 5 gate enums, match stock building blocks, compute byproduct Δm/z & ΔcLogP purification risks, and emit `ROUND_N_BENCH_HANDOFF.md`
- `molecule-design-loop/scripts/nmr_verify.py` — validate Step 9.7 diagnostic peaks and compare predicted vs experimental NMR peak lists (stdlib only)
- `molecule-design-loop/scripts/state_manager.py` — validate `killed_motifs[].smarts`, compute `loop_calibration`, and record `invalidated_proxies[]` / `property_runs[]` (schema 1.4) in `DESIGN_LOOP_STATE.json`
- `molecule-design-loop/scripts/property_provider.py` (+ `scripts/property_providers/`) — Steps 7.5–9: preflight (unserved properties, refused candidates, frozen proxies); route property requests to RDKit / xTB providers, check xTB charge, spin, convergence and bond graph, cache by geometry, write `ROUND_N_XTB_RESULTS.csv` in the schema layout; a `fixture` provider reads cited reference values
- `molecule-design-loop/scripts/run_benchmark.py` — maintenance only: replay `benchmarks/` (deterministic steps, stub + RDKit + cited fixture values) and diff against the recordings. Not part of a design round
- `molecule-design-loop/references/candidate_schema.md` — candidate CSV contract + generation rules
- `molecule-design-loop/references/design-loop-state-schema.md` — `DESIGN_LOOP_STATE.json` cross-round memory contract
- `molecule-design-loop/templates/design_spec_template.md` — design brief template
- `molecule-design-loop/templates/xtb_approval_template.md` — mandatory approval checkpoint template
- `molecule-design-loop/templates/change_request_template.md` — what a run writes instead of editing a rule

Reference protocols in `molecule-design-loop/references/`:

| File | Step |
|---|---|
| `zotero-extraction-protocol.md` | 1.5-A — Zotero library mining |
| `active-search-protocol.md` | 1.5-B — latest + landmark papers |
| `candidate_schema.md` | 3 — CSV contracts, bucket rules, generation rules |
| `reviewer-selection-protocol.md` | 0 — choose reviewer / search backend, Agent HUD sessions, rebuttal exchange, safe fallback |
| `adversarial-review-protocol.md` | 3.5 — adversarial review (selected reviewer) |
| `synthesis-gate-schema.md` | 5 — synthesis feasibility gate |
| `novelty-check-protocol.md` | 5.5 — prior-art search |
| `structure-image-input-protocol.md` | 0.5 — extracting SMILES from images |
| `nmr-prediction-protocol.md` | 9.7 — NMR prediction and verification |
| `claim-audit-protocol.md` | 9.5 — evidence-to-claim matrix |
| `gemini-scoring-protocol.md` | 11 — scoring rubric, Pareto ranking |
| `ranking-diagnostics-protocol.md` | 11 — axis-redundancy check + practicality ablation |
| `design-loop-state-schema.md` | 1/3/4/12/13 — `DESIGN_LOOP_STATE.json` cross-round memory, `loop_calibration`, `provenance`, `change_requests` |
| `polymer-design-mode.md` | polymer/material branch |
| `xtb-integrity-rules.md` | xTB recording requirements |
| `property-provider-protocol.md` | 7.5–9 — preflight, frozen proxies, property requests, providers, xTB fidelity checks, geometry-keyed cache |
| `run-integrity-protocol.md` | 3/7/11/12 — read-only skill, change requests, provenance snapshot and verify |

## Output Contract

Prefer a project-local `molecule-design-stage/` directory with:

- `DESIGN_SPEC_LOCKED.md`
- `IMAGE_EXTRACTED_SMILES.csv` (when structure images provided)
- `ZOTERO_KNOWLEDGE_PACKET.md`
- `ZOTERO_SEED_SMILES.csv`
- `ACTIVE_SEARCH_PACKET.md`
- `LIT_PACKET.md`
- `ROUND_N_CANDIDATES.csv`
- `ROUND_N_GEMINI_ADVERSARIAL_REVIEW.md`
- `ROUND_N_FILTERED.csv`
- `ROUND_N_SYNTHESIS_FEASIBILITY.csv`
- `ROUND_N_BENCH_HANDOFF.md` (expected species, RP elution order, and orthogonal confirmation checklist)
- `ROUND_N_NOVELTY_CHECK.md`
- `ROUND_N_CANDIDATE_GALLERY.html`
- `ROUND_N_XTB_APPROVAL.md`
- `ROUND_N_XTB_RESULTS.csv`
- `ROUND_N_EXTERNAL_EVIDENCE.csv` (optional external oracle metrics audited in Step 9.5)
- `ROUND_N_CLAIM_AUDIT.md`
- `ROUND_N_NMR_PREDICTIONS.csv` (optional)
- `ROUND_N_NMR_VERIFICATION.md` (optional)
- `ROUND_N_EXPERIMENT_RESULTS.csv` (when feedback available)
- `ROUND_N_GEMINI_INPUT.md`
- `ROUND_N_DECISION.md`
- `ROUND_N_PROVENANCE.json` (snapshot of the skill files, spec and environment the round ran on)
- `ROUND_N_CHANGE_REQUEST.md` (only when a run asked to change a rule)
- `DESIGN_LOOP_STATE.json` (cross-round memory; schema in `references/design-loop-state-schema.md`)
- `DESIGN_REPORT.md`
- `xtb_jobs/`

## Execution Checklist

1. Resolve the `review` and `search` routes with `reviewer_route.py resolve` (Step 0); record them in `DESIGN_LOOP_STATE.json` `reviewer_routes[]`.
1. Extract structures from user-provided images if any (Step 0.5).
2. Lock the design brief into `DESIGN_SPEC_LOCKED.md`.
3. Run Zotero extraction (1.5-A) and active search (1.5-B) in parallel.
4. Merge into `LIT_PACKET.md`; flag contradictions.
5. Snapshot the skill with `provenance.py snapshot` and pin the printed hash in `DESIGN_LOOP_STATE.json` `provenance[]`. Then generate interpretable SMILES candidates with `build_candidates.py`, tied to specific constraints. Before generating, read `DESIGN_LOOP_STATE.json` and exclude any candidate matching a `killed_motifs[]` SMARTS/scaffold (Step 3, Fix A); bias a portion toward `available_building_blocks[]` (Fix C).
6. Run the adversarial review (Step 3.5) on the selected reviewer: build the packet with `build_gemini_inputs.py --steps 3.5` and pass its path; contest flags only through the rebuttal exchange (at most 2 messages, evidence per item).
7. Run deterministic RDKit filtering with `--forbidden-smarts` = spec `forbidden_motifs` ∪ `DESIGN_LOOP_STATE.json` `killed_motifs[].smarts`; keep rejection reasons.
8. Run synthesis-feasibility gate (Step 5) via `synthesis_gate_helper.py`, verifying enums, matching `available_building_blocks[]`, flagging byproduct Δm/z & ΔcLogP co-elution/shared-chromophore risks, and emitting `ROUND_N_BENCH_HANDOFF.md`.
9. Run novelty check (Step 5.5).
10. Render `ROUND_N_CANDIDATE_GALLERY.html`.
11. Run `property_provider.py preflight --state …` (Step 7.5) and `provenance.py verify`, show both, then pause for explicit user approval before any xTB run.
12. Run xTB only on approved candidates, through `property_provider.py run --state … --xtb-results … --runs-json …` (never type an xTB number into a round file), and record the runs with `state_manager.py record-round --property-runs-json`.
13. Run result-to-claim audit (Step 9.5) — mandatory when xTB ran, `ROUND_N_EXTERNAL_EVIDENCE.csv` is present, OR a design objective is one the loop cannot evidence.
14. Run NMR prediction/verification if requested (Step 9.7) using `nmr_verify.py` (`diagnostic_vs_byproduct` required when Step 5 flagged isomer/co-elution risk).
15. Ingest experimental feedback if available.
16. Run `provenance.py verify` (stop on drift), then score with Gemini + Pareto ranking; synthesis practicality is a **dominance** criterion, not a tiebreaker — a candidate dominated on {property fit, cost, time, yield, hazard} is recorded in `practicality_dominance` and kept out of the top 3. Run both ranking diagnostics in the same step (Fix E): the Kendall τ-b axis-redundancy matrix plus `candidates_dominated / candidates_assessed`, and the property-only `shadow_rank_property_only` ablation. Report both in `ROUND_N_DECISION.md` whatever they show.
17. Run `provenance.py verify` before writing anything back. Either iterate or write the final report, including the *Run integrity* section (versions, verify results, change requests). Use `state_manager.py` to validate SMARTS, record `killed_motifs[]` / `failed_reactions[]` / `invalidated_proxies[]` (calibrated deference), and update `loop_calibration`.

## Hard Guardrails

- Do not treat xTB as proof of binding, selectivity, mechanism, or synthesis feasibility.
- Do not continue into xTB without explicit user approval.
- Do not edit `SKILL.md`, `scripts/`, `references/` or `templates/` during a run. Write a change request and stop; a failed `provenance.py verify` stops the round.
- Do not collapse all candidates into near-duplicate variants.
- Do not discard rejected candidates silently; keep the rejection reason for later refinement.
- If a hard constraint is ambiguous, stop and ask a targeted question before expensive calculations.
- NMR predictions are Claude-native plausibility checks, not validated computational methods. Always label as "Claude-predicted."
- Structure image extractions with low confidence require user confirmation before proceeding.
- Never let a candidate reach a synthesis recommendation without stating which design objectives have no direct evidence. A clean descriptor profile and a literature analogy are not evidence of affinity, potency, selectivity, or self-assembly.
- Report the loop's own hit rate honestly, including when it is bad. Never estimate a hit rate from predictions alone; use `not_computable` when there is no experimental feedback.
- Synthesis practicality axes (`synthesis_cost`, `time_to_first_sample`, `overall_yield_estimate`, `hazard_toxicity_flag`, `route_alternatives`) are heuristic estimates unless a retrosynthesis/CASP tool produced them — never present them as an optimality-guaranteed route Pareto front. Use `unknown` instead of inventing a yield or cost.
- Do not present a non-dominated front as a rich multi-axis trade-off without checking axis redundancy first, and do not let a round pass silently when the dominance criterion dominated nothing — a gate that filtered nothing must say so. Never report the practicality ablation only when it makes the loop look good.
- Never map a failed or missing computation to a numeric sentinel (`0`, `-999`, an imputed mean). Use `fail` / `not_run` / `unknown` and exclude the row from numeric comparison. Sentinels sort to the extremes, so a crashed job becomes a top-ranked candidate. When two code paths read the same results file, they must handle failures, units, and precision identically.
- Never normalize a descriptor against this round's min/max. Scoring anchors must be fixed (design spec, physical bound, named reference compound) or the score means nothing across rounds — and this loop is multi-round with cross-round memory.
- Do not claim that correlated ranking axes "double-penalize" candidates under Pareto dominance. They do not; a duplicate axis creates no new way to be worse. The redundancy check exists for reporting honesty, not to fix the dominance math.

## Local Validation

Useful checks in this repo:

```bash
python3 -m pytest molecule-design-loop/scripts          # all of them
python3 -m pytest molecule-design-loop/scripts/test_skill_contract.py   # repo contract
```

The contract test enforces the SKILL.md line budget, live links, tested scripts and
no local paths. If it fails because SKILL.md grew, move the detail into
`references/` rather than raising the limit.

Install locally with:

```bash
bash install_molecule_design_loop.sh
```

## Source Of Truth

- Workflow behavior: `molecule-design-loop/SKILL.md`
- Candidate table contract: `molecule-design-loop/references/candidate_schema.md`
- Human-oriented overview: `README.md`
