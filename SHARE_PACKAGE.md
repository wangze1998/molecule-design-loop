# Share Package

This document records the current shareable package scope for `molecule-design-loop` and how it maps back to the local working tree.

## Included In The Public Repo

- `molecule-design-loop/` — main public Codex skill
- `examples/example_design_spec.md`, `examples/example_polymer_design_spec.md`, `examples/example_polymer_candidates_config.yaml` — public small-molecule and polymer example inputs
- `examples/reviewer.example.json` — example reviewer / search backend choice
- `REVIEWER_SETUP*` — installing and checking reviewer backends on your own machine
- `optional-skills/research-lit/SKILL.md` — optional literature companion
- `install_molecule_design_loop.sh` — public installer
- `molecule-design-stage-src/` — sanitized reusable stage-runner source package
- top-level docs such as `README*`, `CHANGELOG*`, `CONTRIBUTING*`, and `AGENT_GUIDE.md`

## Verified Against The Local Source Tree

Checked on `2026-06-06` (v0.2.1):

- `molecule-design-loop/SKILL.md` in this repo matches the local source copy
- `molecule-design-loop/references/` — all 12 protocol files synced (including new `structure-image-input-protocol.md` and `nmr-prediction-protocol.md`; `candidate-generation-schema.md` merged into `candidate_schema.md`)
- `molecule-design-loop/templates/design_spec_template.md` synced (new image input and NMR sections)
- `examples/example_design_spec.md` in this repo matches the local source copy
- `optional-skills/research-lit/SKILL.md` matches the local context copy from `related-skills/research-lit.SKILL.md`
- the public installer intentionally keeps the newer directory-based `--install-research-lit` behavior

## Not Yet Verified Against The Local Source Tree

Changes made in the repo since the `2026-06-06` check above, which have **not** been reconciled with the local source tree:

- `v0.8.0` added `state_manager.py`, `synthesis_gate_helper.py`, `nmr_verify.py` (with tests), `examples/example_polymer_design_spec.md` and `examples/example_polymer_candidates_config.yaml`; added BigSMILES/polymerization-route guards to `build_candidates.py`, `ROUND_N_EXTERNAL_EVIDENCE.csv` slot to `build_gemini_inputs.py`, and `--target codex|claude|agents|all` to `install_molecule_design_loop.sh`.

- `v0.5.0` added `molecule-design-loop/scripts/provenance.py` and `test_provenance.py`,
  `references/run-integrity-protocol.md` and `templates/change_request_template.md`; added
  `--read-only` to the installer; edited `SKILL.md`, `AGENT_GUIDE.md`,
  `design-loop-state-schema.md` and `test_skill_contract.py`.
- `v0.4.0` fixed `pareto_rank` in `molecule-design-loop/scripts/ranking_diagnostics.py`
  (dominated candidates no longer take a free top-3 position under the new
  `--pareto-rank-mode protocol`), added `--role-column` for held-out controls, replaced the
  test assertion that had encoded the bug, and edited `SKILL.md`,
  `gemini-scoring-protocol.md` and `ranking-diagnostics-protocol.md`.
- `v0.3.0` added `build_candidates.py`, `build_gemini_inputs.py`, `inspect_round.py` and
  `test_skill_contract.py` (each with tests), `examples/example_candidates_config.yaml`, and a
  tests workflow; rewrote `SKILL.md` as a router; edited `AGENT_GUIDE.md`, `candidate_schema.md`,
  `zotero-extraction-protocol.md`, and the three Gemini protocol files.
- `v0.2.6` added `molecule-design-loop/scripts/ranking_diagnostics.py` and `test_ranking_diagnostics.py`, and edited `SKILL.md`, `AGENT_GUIDE.md`, and `ranking-diagnostics-protocol.md`.
- `v0.2.5` added a 13th protocol file, `molecule-design-loop/references/ranking-diagnostics-protocol.md`, and edited `SKILL.md`, `gemini-scoring-protocol.md`, `candidate_schema.md`, and `xtb-integrity-rules.md`.
- `v0.2.2`–`v0.2.4` edits to `SKILL.md`, `design-loop-state-schema.md`, `synthesis-gate-schema.md`, and `claim-audit-protocol.md`.

Re-run the local-vs-repo comparison and date a fresh check before treating the list above as current.

## Local-Only Items Not Bundled

- `related-skills/meta-optimize.SKILL.md`
- `related-skills/novelty-check.SKILL.md`
- `related-skills/research-wiki.SKILL.md`
- local packaging outputs such as `dist/`
- cache files such as `__pycache__/` and `.pytest_cache/`
- generated run artifacts such as `molecule-design-stage/` outputs

## Why Some Local Files Stay Local

- some files are context helpers from the broader local Codex skill library, not part of the main share package
- some files are generated artifacts or machine-local packaging outputs
- the public repo is meant to stay portable, minimal, and safe to publish
