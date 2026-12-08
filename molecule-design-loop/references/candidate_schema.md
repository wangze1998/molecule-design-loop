# Molecule Design Loop Candidate Schema

Use CSV files for round artifacts so they can be filtered, sorted and inspected.

## ROUND_N_CANDIDATES.csv

### Literature grounding

Every candidate must trace back to at least one source in `LIT_PACKET.md`. Record in `zotero_grounding`:

- `scaffold` — derived from a scaffold in `ZOTERO_SEED_SMILES.csv` or found via active search
- `sar_rule` — motivated by an SAR rule from either stream
- `design_principle` — motivated by a design principle from any consulted paper
- `field_consensus` — implementing what the most authoritative recent papers identify as current standard
- `none` — no literature grounding; pure exploratory invention (≤10% of the round)

When a candidate is motivated by active-search findings (not Zotero), record `source: active_search` in the rationale.

### Who writes which column

`scripts/build_candidates.py` derives every mechanical column from one structure:
the SMILES copies (`smiles`, `canonical_smiles`, `rdkit_input_smiles`,
`rdkit_display_smiles`, `oligomer_model_smiles`), formula and mass, backbone atom
indices, repeat-unit drawing, and the side-chain summaries. It refuses a config
that sets them, so the CSV cannot disagree with the molecule it was built from.

Write only the judgement columns -- the design move, what it tests, why, the risk,
and the synthesis hypothesis. Run `build_candidates.py --print-columns` for the
current split, and see `examples/example_candidates_config.yaml` for a worked file.
Prose repeated on every row (surrogate scope, evidence role) belongs in the config's
`text_blocks`, written once.

Hand-writing the full table is still valid when no config fits, but then the four
SMILES copies must be byte-identical and the atom indices must refer to
`rdkit_display_smiles`.

### Required columns

- `candidate_id`
- `smiles`: RDKit input. For polymer/material rows, this must be a finite valid surrogate molecule, not BigSMILES or `(unit)n` notation.
- `parent_or_seed`
- `zotero_source_key`: Zotero item key of the paper that motivated this candidate; `none` if not Zotero-sourced
- `zotero_source_title`: short paper title; `none` if not applicable
- `zotero_grounding`: `scaffold`, `sar_rule`, `design_principle`, `field_consensus`, or `none`
- `design_move`
- `target_constraint`
- `rationale`
- `expected_proxy_effect`
- `risk`
- `source_hint`
- `synthesis_hypothesis`
- `make_or_buy_hint`
- `building_block_source`: `in_stock`, `purchasable`, `custom`, or `unknown` — provenance of the starting materials, so the shelf-availability bias (Fix C) is visible in the CSV and cross-checkable at Step 5
- `route_risk`
- `experimental_readout`

### Recommended columns

- `design_mode`: `small_molecule` or `polymer`
- `proposal_family`
- `constraint_coverage`
- `novelty_class`

Small-molecule columns, when relevant:

- `small_molecule_design_mode`: `scaffold_optimization`, `de_novo_bounded`, `library_triage`, or `closed_loop_experiment`
- `small_molecule_target_type`: `ligand`, `inhibitor`, `host`, `guest`, `catalyst`, `dye`, `photoswitch`, `supramolecular_building_block`, or `other`
- `mechanism_or_property_hypothesis`
- `scaffold_policy`: `preserve`, `bounded_modification`, or `scaffold_hop_allowed`
- `key_positions`
- `experimental_priority`: `high`, `medium`, `low`, or `control`
- `recommended_experiments`
- `computational_evidence_role`: what RDKit/xTB/ML evidence can and cannot support

Polymer/material columns, when relevant:

- `polymer_design_mode`: `mechanism_first`, `informatics_screen`, or `closed_loop_experiment`
- `structure_property_hypothesis`
- `primary_mechanism_to_tune`
- `synthesis_feasibility_notes`
- `experimental_priority`: `high`, `medium`, `low`, or `control`
- `recommended_experiments`
- `computational_evidence_role`: what RDKit/xTB/ML evidence can and cannot support
- `polymer_html_view`: `embedded_gallery`, `standalone_html`, or `both`
- `target_type`: `monomer`, `repeat_unit`, `oligomer`, `polymer`, or `copolymer`
- `polymer_topology`: `homopolymer`, `random`, `block`, `alternating`, `gradient`, or `graft`
- `repeat_units`: `label[=name]:SMILES` pairs separated by `;`, each SMILES with two handles `[*:1]`/`[*:2]` (PSMILES style), e.g. `A=styrene:[*:1]CC([*:2])c1ccccc1;B=MMA:[*:1]CC(C)([*:2])C(=O)OC`
- `degree_of_polymerization`: target or measured DP (say which in `rationale`)
- `end_groups`: `alpha: X / omega: Y`
- `bigsmiles`: BigSMILES annotation (never an RDKit input)
- `polymer_spec_json`: the same record as one JSON object (`topology`, `repeat_units`, `ratio`, `dp`, `end_groups`, `bigsmiles`, `graft_every`); wins over the flat columns. See `polymer-design-mode.md`
- `repeat_unit_display_smiles`: primary polymer drawing input; must preserve extension handles as mapped dummy atoms `[*:1]` and `[*:2]`
- `repeat_unit_caption`: compact caption under the repeat-unit drawing, e.g. `{candidate_id} intended repeat unit; [*:1] and [*:2] = polymer chain extension; OEG = solubility side chain; terpy = bundling side patch`
- `sru_bracket_schematic`: primary human polymer view, e.g. `B_start - [p-Ph(O-2EH)-C#C-p-Ph(L_terpy)-C#C]n - B_end`
- `repeat_unit_handles_explanation`: plain-language block explaining `[*:1]`, `[*:2]`, main chain, side chains, solubilizing/steric groups, and that RDKit/xTB structures are finite surrogates
- `polymer_notation`: human-readable repeat notation or BigSMILES, if useful
- `monomer_smiles`
- `repeat_unit_smiles`
- `oligomer_model_smiles`: finite capped structure used for RDKit/xTB
- `rdkit_display_smiles`: explicitly extended capped oligomer used for the human gallery; choose `n = 2-4` when practical so backbone continuation and side chains are visible
- `rdkit_input_smiles`: same structure as `smiles` when the row is polymeric; included to make the surrogate choice explicit
- `xtb_input_model`: `monomer`, `repeat_unit_surrogate`, `capped_oligomer`, or `periodic_cell`
- `xtb_input_geometry_source`: `generated_from_oligomer_model_smiles`, `supplied_xyz`, `supplied_sdf`, or project runner path
- `oligomer_n`
- `end_group_model`
- `backbone_start_atom`: label or atom index for the first repeat-unit extension point
- `backbone_end_atom`: label or atom index for the second repeat-unit extension point
- `backbone_connection_points`: both extension points and their intended connection direction
- `connection_point_atoms`: numeric atom indices for repeat-unit extension points in the display oligomer
- `backbone_path_atoms`: ordered labels/indices for the main-chain path through the repeat unit or display oligomer
- `backbone_direction_label`: human-readable path rendered as `START -> ... -> END` when atom labels alone are not clear
- `backbone_bonds`: optional ordered bond indices for the main-chain path
- `backbone_only_smiles`: optional finite structure containing only the main-chain path
- `side_chain_attachment_atoms`: labels/indices where side chains attach to the main chain
- `side_chain_fragment_smiles`: semicolon-separated `label:SMILES` fragments, one per side chain when possible
- `side_chain_descriptions`: compact text naming each side chain and attachment position
- `polymerization_route`
- `comonomer_ratio`
- `tacticity_or_regioregularity`
- `target_polymer_property`
- `surrogate_scope`: what the finite structure can and cannot support
- `polymer_xtb_preflight_status`: `pass`, `block`, or `not_applicable`
- `polymer_xtb_preflight_notes`: connection, side-chain, end-group, geometry-source, or periodic-cell issues to check before xTB

Do not put polymer-only expressions in `smiles`, `rdkit_input_smiles`, `rdkit_display_smiles`, or `oligomer_model_smiles`: no `(unit)n`, no molecular-weight distribution text, no uncapped `[*]` descriptor model, and no BigSMILES unless a downstream parser explicitly supports it. Use `polymer_notation` for those human-readable forms.

### Generation rules

- Every small molecule must have a valid SMILES. For polymers, use a valid monomer, repeat-unit surrogate, or capped oligomer SMILES for RDKit/xTB; BigSMILES or repeat notation are annotations only.
- Every candidate must be tied to at least one design constraint.
- Include control candidates when useful.
- Avoid pure novelty theater: design moves must be chemically interpretable.

### Candidate buckets

- **10-20%** conservative controls close to trusted seeds
- **50-70%** directional edits that each test one primary hypothesis
- **10-30%** bounded exploratory variants that still respect scaffold-level constraints
- **shelf-biased building-block candidates** (Fix C): when `DESIGN_LOOP_STATE.json`'s `available_building_blocks[]` is non-empty, deliberately build a portion of the round from those in-stock/purchasable starting materials and tag them `building_block_source: in_stock` or `purchasable`. This bucket overlaps the directional/exploratory buckets — it is a sourcing bias, not an extra quota on top of 100%.

### Preferred mutation families

- Substituent electronics tuning
- Linker rigidification or flexibilization
- Heteroatom walk or polarity rebalance
- Steric twist introduction
- Motif replacement preserving the core hypothesis
- For polymers: monomer/repeat-unit substitution, comonomer ratio changes, linker/spacer changes, end-group changes, side-chain tuning, tacticity/regioregularity assumptions, capped oligomer model changes

Avoid filling a round with near-isomorphic variants. One candidate should primarily test one interpretable design move.

## ROUND_N_FILTERED.csv

Required columns:

- all columns from candidates;
- `valid_smiles`
- `canonical_smiles`
- `rdkit_input_smiles`
- `formula`
- `exact_mass`
- `mol_wt`
- `formal_charge`
- `rotatable_bonds`
- `aromatic_rings`
- `ring_count`
- `heavy_atoms`
- `qed`
- `clogp`
- `tpsa`
- `hba`
- `hbd`
- `fraction_csp3`
- `sa_score`
- `murcko_scaffold`
- `scaffold_duplicate_of`
- `scaffold_seen_count`
- `pains_alerts`
- `brenk_alerts`
- `medchem_alert_count`
- `forbidden_motif_hit`
- `hard_constraint_status`
- `filter_decision`
- `filter_reason`

For polymer/material rows, descriptor columns should refer to the parseable surrogate named in `oligomer_model_smiles`, `repeat_unit_smiles`, or `monomer_smiles`. Keep `surrogate_scope` explicit so later scoring does not confuse oligomer evidence with full-polymer evidence.

## ROUND_N_SYNTHESIS_FEASIBILITY.csv

Use this file after RDKit filtering and before promotion to xTB/final ranking.

Required columns:

- `candidate_id`
- `synthesis_gate_status`: `pass`, `warn`, `fail`, or `not_run`
- `make_or_buy_status`: `buy`, `make_on_demand`, `custom_synthesis`, `unknown`, or `not_applicable`
- `route_summary`
- `route_steps_estimate`
- `starting_materials_or_building_blocks`
- `route_risk`: `low`, `medium`, `high`, or `unknown`
- `synthesis_cost`: `low`, `medium`, `high`, or `very_high` — sortable cost/effort estimate (first-class Step 11 ranking axis)
- `time_to_first_sample`: `same_day`, `days`, `weeks`, or `months`
- `overall_yield_estimate`: `high` (>60%), `medium` (30-60%), `low` (<30%), or `unknown` — Step 11 practicality axis
- `hazard_toxicity_flag`: `none`, `standard_care`, `high_hazard`, or `unknown` — Step 11 practicality axis
- `synthesis_confidence`: `high`, `medium`, `low`, or `unknown`
- `synthesis_gate_reason`

Recommended columns:

- `route_alternatives`: `route_id | steps | cost | yield_estimate | hazard_flag` per route, `;`-separated; or `single_route_only`
- `retrosynthesis_tool`
- `route_reference`
- `vendor_or_library_hint`
- `forbidden_condition_hit`
- `protecting_group_burden`
- `purification_or_stability_risk`
- `stock_match_status`, `expected_byproducts_summary`, `purification_risk_flag`, `fraction_collection_rule` (derived by `scripts/synthesis_gate_helper.py`; feeds `ROUND_N_BENCH_HANDOFF.md`)
- `next_route_action`: `promote`, `revise`, `needs_route_work`, `buy`, or `kill`

Rules:

- SA score is descriptor evidence only; it is not a route.
- A `fail` synthesis gate blocks final promotion unless the user explicitly overrides it.
- A `warn` synthesis gate can remain in the design loop if the design hypothesis is strong and the route risk is stated.

## ROUND_N_CANDIDATE_GALLERY.html

Use a standalone HTML file rendered from `ROUND_N_FILTERED.csv`.

It should include:

- RDKit structure depictions for every candidate kept in the filtered CSV;
- `candidate_id`
- rendered or canonical SMILES
- `filter_decision`
- `filter_reason`
- design rationale fields such as `design_move`, `target_constraint`, and `rationale`
- polymer fields such as `target_type`, `repeat_unit_smiles`, `oligomer_model_smiles`, `end_group_model`, and `surrogate_scope` when present
- primary polymer view: `sru_bracket_schematic` must appear above RDKit/xTB surrogate structures for polymer/material rows
- polymer depiction packet fields: `rdkit_display_smiles`, `backbone_start_atom`, `backbone_end_atom`, `backbone_connection_points`, `backbone_path_atoms`, `backbone_only_smiles`, `side_chain_attachment_atoms`, `side_chain_fragment_smiles`, and `side_chain_descriptions`

This artifact is produced before xTB selection so the round can be visually inspected first.

## ROUND_N_XTB_APPROVAL.md

Use a short Markdown checkpoint written after gallery review and before any xTB run.

Required fields:

- `review_status`: `approved`, `approved_subset`, `blocked`, or `pending_user_reply`
- `reviewer`: usually the user
- `approved_candidate_ids`
- `blocked_candidate_ids`
- `structural_concerns`
- `next_step`

This artifact is mandatory. If it is not approved yet, xTB must not start.

## ROUND_N_XTB_RESULTS.csv

Written by `property_provider.py run --xtb-results`, never by hand
([property-provider-protocol.md](property-provider-protocol.md)). `xtb_status`
is `pass`, `warn` (values present but the topology check could not be made, or a
quantity was missing from the output), `fail` or `not_run`. The script also
writes `ROUND_N_PROPERTIES.csv`, one row per candidate × property with full
provenance; this table is the per-candidate view Step 9.5 reads.

Required columns:

- `candidate_id`
- `canonical_smiles`
- `xtb_status`
- `xtb_command`
- `charge`
- `multiplicity`
- `energy_hartree`
- `homo_ev`
- `lumo_ev`
- `gap_ev`
- `dipole_debye`
- `geometry_warning`
- `raw_output_dir`
- `notes`

For polymer/material rows, add these recommended columns:

- `model_type`: `monomer`, `repeat_unit_surrogate`, or `capped_oligomer`
- `oligomer_n`
- `end_group_model`
- `xtb_input_geometry_source`
- `polymer_xtb_preflight_status`
- `polymer_xtb_preflight_notes`
- `unsupported_polymer_claims`

## ROUND_N_EXPERIMENT_RESULTS.csv

Use this file only when real synthesis, assay, characterization, or material testing data are available.

Required columns:

- `candidate_id`
- `experiment_type`: `synthesis`, `purification`, `assay`, `spectroscopy`, `microscopy`, `electrochemistry`, `thermal`, `mechanical`, or `other`
- `condition_summary`
- `measured_endpoint`
- `measured_value`
- `unit`
- `success_status`: `pass`, `warn`, `fail`, or `inconclusive`
- `failure_mode`
- `data_quality`: `high`, `medium`, `low`, or `unknown`
- `notes`

Rules:

- Keep failed experiments; they are active-learning signal.
- Do not merge results from different conditions without preserving `condition_summary`.
- Experimental evidence outranks computational proxies for the same endpoint.

## ROUND_N_DECISION.md

Use one table:

| candidate_id | gemini_constraint_score | pareto_rank | shadow_rank_property_only | excluded_by_practicality | confidence | evidence_level | score_reason | pass_hard_constraints | synthesis_gate_status | xtb_status | decision | evidence | unsupported claims | uncertainty_reason | revision_hint | next action |
|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|---|

Required notes per row:

- `gemini_constraint_score`: `1-5`, assigned by Gemini against `DESIGN_SPEC_LOCKED.md`
- `pareto_rank`: integer rank among hard-gate-passing candidates, or `not_ranked`
- `shadow_rank_property_only`: integer rank on property fit alone — every practicality axis and the make/buy tiebreak ignored — or `not_ranked`. The ablation that makes the practicality constraint's effect visible.
- `excluded_by_practicality`: `no`, or the concrete values that pushed the candidate out of the top 3 relative to its shadow rank (e.g. `custom_synthesis, 8 steps, high_hazard`). A bare "practicality concerns" is not an acceptable entry.
- `confidence`: `high`, `medium`, or `low`
- `evidence_level`: `experimental`, `computed_proxy`, `literature_only`, or `hypothesis_only`. Must be `literature_only` or `hypothesis_only` when `claim_audit_flag: no_direct_evidence`.
- `score_reason`: short rationale tied to the design constraints
- `pass_hard_constraints`: `yes` or `no`
- `synthesis_gate_status`: `pass`, `warn`, `fail`, or `not_run`
- `synthesis_cost`: `low`, `medium`, `high`, or `very_high` — carried from the synthesis gate; a mandatory Pareto axis
- `time_to_first_sample`: `same_day`, `days`, `weeks`, or `months` — carried from the synthesis gate
- `overall_yield_estimate`: `high`, `medium`, `low`, or `unknown` — carried from the synthesis gate; a practicality axis
- `hazard_toxicity_flag`: `none`, `standard_care`, `high_hazard`, or `unknown` — carried from the synthesis gate; a practicality axis
- `practicality_dominance`: `non_dominated`, `dominated_by:<candidate_id>`, or `not_assessed` — a dominated candidate must not enter the top 3 of `pareto_rank`
- `xtb_status`: `pass`, `warn`, `fail`, or `not_run`
- `evidence`: may include RDKit and xTB evidence, but xTB is evidence only, not the scorer
- `uncertainty_reason`: why the confidence is limited or why additional evidence is needed
- polymer/material decisions must state whether evidence comes from a monomer, repeat-unit surrogate, or capped oligomer model

Allowed decisions:

- `keep`
- `revise`
- `kill`
- `control`
- `needs_higher_level_calc`
- `needs_route_work`

### Required round-level sections

Beyond the per-candidate table, `ROUND_N_DECISION.md` must carry two diagnostic sections every round (see [ranking-diagnostics-protocol.md](ranking-diagnostics-protocol.md)):

- **Axis Redundancy** — the Kendall τ-b matrix over the five ranking axes (or `not_assessed (n=<N>, below floor)` under 8 hard-constraint passers), any pair flagged `redundant` or `coupled`, and the `candidates_dominated / candidates_assessed` count. When nothing was dominated, state explicitly that the practicality axes did not constrain the ranking this round.
- **Practicality Ablation** — the property-only top 3 and the final top 3 side by side, each practicality exclusion named with its concrete values, and one sentence on what the constraint bought or cost. When the two rankings agree, say that plainly rather than omitting the section.

Both sections are written whether or not the result reflects well on the loop.
