# Example Polymer Design Spec — Thermoresponsive Amphiphilic Methacrylate Copolymer

## Goal

Design a series of water-processable poly(oligo(ethylene glycol) methyl ether methacrylate -co- hydrophobic methacrylate) copolymers (`DP ~ 40`, RAFT polymerisation) whose lower critical solution temperature (LCST / cloud point) can be tuned between 32 and 45 degC without adding reactive or hydrolytically labile side chains.

## Design Mode

- Requested mode: polymer
- Polymer design mode: mechanism_first

## Scientific Hypothesis

Tuning the hydrophilic-lipophilic balance (HLB) via the comonomer ratio and steric bulk of an uncharged alkyl/aryl methacrylate comonomer shifts the dehydration temperature smoothly, while keeping an amide-free ester/ether side-chain set avoids pH-dependent ionisation drift.

## Hard Constraints

- Allowed elements: C, H, N, O, F (no heavy metals, no halogens other than F, no permanently charged groups)
- Polymerization route: RAFT polymerisation (monomers must be compatible with radical chain growth — no unprotected phenols or nitro groups)
- Finite RDKit/xTB surrogate: H-capped or Me/S-capped short oligomer (`n = 3` or `4`) only; never extrapolate surrogate frontier orbitals or dipole moments to bulk Tg, Mn, dispersity, or cloud-point morphology

## Soft Preferences

- Commercially available or 1-step esterified methacrylate building blocks
- Clear single-variable comparison against an all-PEGMA homopolymer control

## Outputs & Evidence Limits

- Gallery: `ROUND_1_CANDIDATE_GALLERY.html` with topology bead bars, SRU `[ ]n` monomer cards, and optional `--polymer-3d`
- Un-evidenced objectives requiring Step 9.5 declaration: bulk cloud point (LCST), Mn / dispersity (`SEC`), and micellar/film morphology (`DLS` / `SAXS`)
