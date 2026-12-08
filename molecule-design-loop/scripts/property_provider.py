#!/usr/bin/env python3
"""Request candidate properties from providers, with a fidelity-checked cache.

Why this exists
---------------
Steps 8-9 were the only calculation with no script: the model ran xTB by hand,
copied numbers into ``ROUND_N_XTB_RESULTS.csv`` and wrote the evidence level
itself. That is where a failed job could enter the table as a number, where the
same fragment was recomputed every round, and where a geometry that had quietly
lost a proton during optimisation could be reported under the original name.

Here the caller names the properties and the candidates; a provider answers and
stamps its own method, parameters, tool version and evidence level. Providers
live in the ``property_providers`` package next to this script; see
references/property-provider-protocol.md for the rules they follow.

Outputs
-------
* ``--out``: one row per candidate x property, with full provenance
  (``ROUND_N_PROPERTIES.csv``).
* ``--xtb-results``: the xTB answers pivoted into the
  ``ROUND_N_XTB_RESULTS.csv`` layout that references/candidate_schema.md
  requires and Step 9.5 reads (one row per candidate, ``xtb_status`` in
  pass / warn / fail / not_run).

Subcommands
-----------
  list       Show providers, what they serve, what they need, their evidence level
  preflight  Before Step 7: unserved properties, missing inputs, impossible charge
             or spin, frozen proxies -> ROUND_N_PREFLIGHT.md
  run        Compute (or reuse) properties
  cache      Inspect or prune the result cache

Frozen proxies
--------------
With ``--state``, a property whose provider, method or name matches an
``invalidated_proxies`` entry with status ``frozen`` is refused, checked against
the current state on every request and before the cache, so a value cached
before the freeze cannot slip through. ``demoted`` entries still compute but the
value is marked in the ``gate`` column.

Usage
-----
  property_provider.py list
  property_provider.py preflight --candidates ROUND_1_FILTERED.csv \\
      --properties homo_lumo_gap,dipole --provider xtb \\
      --state molecule-design-stage/DESIGN_LOOP_STATE.json \\
      --out molecule-design-stage/ROUND_1_PREFLIGHT.md
  property_provider.py run --candidates ROUND_1_FILTERED.csv \\
      --properties total_energy,homo_lumo_gap,dipole,opt_status --provider xtb \\
      --state molecule-design-stage/DESIGN_LOOP_STATE.json \\
      --cache molecule-design-stage/property_cache.sqlite \\
      --jobs-dir molecule-design-stage/xtb_jobs \\
      --out molecule-design-stage/ROUND_1_PROPERTIES.csv \\
      --xtb-results molecule-design-stage/ROUND_1_XTB_RESULTS.csv
  property_provider.py cache --cache molecule-design-stage/property_cache.sqlite

Standard library plus RDKit (and the xtb binary for the xtb provider).
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from property_providers import PROVIDER_CLASSES  # noqa: E402
from property_providers.base import (STATUS_FAIL, STATUS_NOT_RUN, STATUS_OK,  # noqa: E402
                                     STATUS_UNKNOWN, ProviderError, canonical_identity,
                                     skill_version)
from property_providers.cache import ResultCache, cache_key, utc_now  # noqa: E402
from property_providers.state import gate, load_proxies  # noqa: E402

PROPERTY_COLUMNS = [
    "candidate_id", "canonical_smiles", "inchikey", "property", "value", "status",
    "provider", "method", "params_hash", "tool_version", "geometry_key",
    "evidence_level", "gate", "cache", "skill_version", "detail",
]

# ROUND_N_XTB_RESULTS.csv, as references/candidate_schema.md requires it.
XTB_RESULT_COLUMNS = [
    "candidate_id", "canonical_smiles", "xtb_status", "xtb_command", "charge",
    "multiplicity", "energy_hartree", "homo_ev", "lumo_ev", "gap_ev", "dipole_debye",
    "geometry_warning", "raw_output_dir", "notes",
    "xtb_input_geometry_source", "method", "tool_version", "geometry_key",
    "evidence_level", "cache",
]
XTB_VALUE_COLUMNS = {
    "total_energy": "energy_hartree", "homo": "homo_ev", "lumo": "lumo_ev",
    "homo_lumo_gap": "gap_ev", "dipole": "dipole_debye",
}
# Polymer columns the schema recommends, carried through from the candidate row.
POLYMER_PASSTHROUGH = [
    "model_type", "oligomer_n", "end_group_model", "polymer_xtb_preflight_status",
    "polymer_xtb_preflight_notes", "unsupported_polymer_claims",
]


def read_rows(path: str) -> list[dict]:
    with open(path, newline="", encoding="utf-8") as handle:
        rows = list(csv.DictReader(handle))
    if not rows:
        raise SystemExit(f"{path} has no rows")
    return rows


def split_list(text: str | None, default: str = "") -> list[str]:
    return [t.strip() for t in (text or default).split(",") if t.strip()]


def build_providers(args) -> dict:
    names = split_list(args.provider, "rdkit,xtb")
    providers = {}
    for name in names:
        if name not in PROVIDER_CLASSES:
            raise SystemExit(f"unknown provider {name!r}; known: {', '.join(sorted(PROVIDER_CLASSES))}")
        cls = PROVIDER_CLASSES[name]
        if cls.needs_opt_in and not getattr(args, "allow_stub", False):
            raise SystemExit(
                f"provider {name!r} fabricates numbers and is not evidence; pass --allow-stub "
                "to use it (tests and benchmarks only, never a design round)")
        if name == "fixture":
            if not getattr(args, "fixture", None):
                raise SystemExit("the fixture provider needs --fixture <table.csv>")
            try:
                providers[name] = cls(path=args.fixture)
            except ProviderError as exc:
                raise SystemExit(f"fixture table refused: {exc}")
            continue
        if name == "xtb":
            params = {"gfn": args.gfn, "opt": None if args.opt == "none" else args.opt,
                      "solvent": args.solvent or None, "embed_seed": args.embed_seed}
            providers[name] = cls(params, binary=args.xtb_binary, jobs_dir=args.jobs_dir,
                                  timeout=args.timeout)
        else:
            providers[name] = cls()
    return providers


def route(properties: list[str], providers: dict) -> tuple[dict, list[str]]:
    """Each property to the first listed provider that serves it."""
    assignments, unserved = {}, []
    for prop in properties:
        for name, inst in providers.items():
            if prop in inst.provides:
                assignments.setdefault(name, []).append(prop)
                break
        else:
            unserved.append(prop)
    return assignments, unserved


def property_row(cid, identity, inchikey, prop, inst, version, *, value="", status,
                 detail, cache, geometry_key="", evidence=None, tool_version=None, gate_label=""):
    return {
        "gate": gate_label,
        "candidate_id": cid, "canonical_smiles": identity, "inchikey": inchikey,
        "property": prop, "value": value if status == STATUS_OK else "", "status": status,
        "provider": inst.name, "method": inst.method, "params_hash": inst.params_hash,
        "tool_version": tool_version or inst.tool_version, "geometry_key": geometry_key,
        "evidence_level": evidence or inst.evidence_level, "cache": cache,
        "skill_version": version, "detail": detail,
    }


def gate_label(entry: dict | None) -> str:
    if not entry:
        return ""
    return f"{entry['status'].strip()}:{entry.get('proxy_id', entry['proxy_name'])}"


def run_candidates(rows, assignments, providers, cache, version, refresh=False, gates=None):
    """Yield (cid, row, property_rows, extras) for every candidate.

    `gates` maps (provider, property) -> invalidated_proxies entry. A frozen
    property is refused here, before the cache is consulted.
    """
    gates = gates or {}
    for row in rows:
        cid = row.get("candidate_id") or row.get("id") or ""
        out, extras = [], {}
        try:
            identity, inchikey = canonical_identity(row.get("smiles", ""))
        except ProviderError as exc:
            for name, props in assignments.items():
                for prop in props:
                    out.append(property_row(cid, "", "", prop, providers[name], version,
                                            status=STATUS_FAIL, detail=str(exc), cache="skipped"))
            yield cid, row, out, extras
            continue
        work_row = dict(row, _identity=identity)

        for name, all_props in assignments.items():
            inst = providers[name]
            props = []
            for prop in all_props:
                entry = gates.get((name, prop))
                if entry and entry["status"].strip() == "frozen":
                    out.append(property_row(
                        cid, identity, inchikey, prop, inst, version, status=STATUS_NOT_RUN,
                        cache="refused_frozen", gate_label=gate_label(entry),
                        detail=f"proxy frozen by experiment: {entry.get('reason', '')} "
                               f"({entry.get('evidence_ref', '')})"))
                else:
                    props.append(prop)
            if not props:
                continue
            missing = sorted(c for c in inst.requires if not (row.get(c) or "").strip())
            if missing:
                for prop in props:
                    out.append(property_row(cid, identity, inchikey, prop, inst, version,
                                            status=STATUS_NOT_RUN, cache="skipped",
                                            detail=f"missing required column(s): {', '.join(missing)}"))
                continue
            try:
                basis = inst.cache_basis(work_row)
            except ProviderError as exc:
                for prop in props:
                    out.append(property_row(cid, identity, inchikey, prop, inst, version,
                                            status=STATUS_FAIL, detail=str(exc), cache="skipped"))
                continue

            keys = {
                prop: cache_key(identity=identity, prop=prop, provider=name, method=inst.method,
                                params_hash=inst.params_hash, tool_version=inst.tool_version,
                                geometry_key=basis.get("geometry_key", ""),
                                charge=basis.get("charge", ""),
                                multiplicity=basis.get("multiplicity", ""))
                for prop in props
            }
            hits = {} if refresh else {p: cache.get(k) for p, k in keys.items()}
            hits = {p: h for p, h in hits.items() if h}
            if len(hits) == len(props):
                for prop in props:
                    hit = hits[prop]
                    out.append(property_row(cid, identity, inchikey, prop, inst, version,
                                            value=hit["value"], status=hit["status"],
                                            detail=hit["detail"], cache="hit",
                                            geometry_key=hit["geometry_key"],
                                            evidence=hit["evidence_level"],
                                            tool_version=hit["tool_version"],
                                            gate_label=gate_label(gates.get((name, prop)))))
                extras[name] = json.loads(next(iter(hits.values()))["extra_json"] or "{}")
                extras[name]["cache"] = "hit"
                continue

            try:
                answer = inst.answer(work_row, props)
            except ProviderError as exc:
                for prop in props:
                    out.append(property_row(cid, identity, inchikey, prop, inst, version,
                                            status=STATUS_FAIL, detail=str(exc), cache="skipped"))
                continue
            state = "miss" if (cache.enabled and answer.cacheable) else (
                "bypass_unverified" if cache.enabled else "off")
            for prop in props:
                value, status, detail = answer.values.get(
                    prop, ("", STATUS_UNKNOWN, "provider gave no answer"))
                record = property_row(cid, identity, inchikey, prop, inst, version, value=value,
                                      status=status, detail=detail, cache=state,
                                      geometry_key=answer.geometry_key,
                                      gate_label=gate_label(gates.get((name, prop))))
                out.append(record)
                if cache.enabled and answer.cacheable:
                    cache.put(keys[prop], {
                        **record, "identity": identity, "charge": answer.extra.get("charge", ""),
                        "multiplicity": answer.extra.get("multiplicity", ""),
                        "input_xyz": answer.input_xyz, "output_xyz": answer.output_xyz,
                        "extra_json": json.dumps(answer.extra, ensure_ascii=False),
                    })
            extras[name] = dict(answer.extra, cache=state)
        yield cid, row, out, extras


def xtb_status(rows: list[dict], extra: dict) -> str:
    statuses = {r["status"] for r in rows}
    if not rows or statuses == {STATUS_NOT_RUN}:
        return "not_run"
    if STATUS_FAIL in statuses or STATUS_NOT_RUN in statuses:
        return "fail"
    if STATUS_UNKNOWN in statuses or "topology_unverified" in (extra.get("geometry_warning") or ""):
        return "warn"
    return "pass"


def xtb_result_row(cid, candidate, rows, extra) -> dict:
    out = {c: "" for c in XTB_RESULT_COLUMNS}
    out.update(candidate_id=cid, canonical_smiles=rows[0]["canonical_smiles"] if rows else "")
    out["xtb_status"] = xtb_status(rows, extra)
    for key in ("xtb_command", "charge", "multiplicity", "geometry_warning", "raw_output_dir",
                "xtb_input_geometry_source"):
        out[key] = extra.get(key, "")
    if rows:
        out.update(method=rows[0]["method"], tool_version=rows[0]["tool_version"],
                   geometry_key=rows[0]["geometry_key"], evidence_level=rows[0]["evidence_level"],
                   cache=rows[0]["cache"])
    notes = []
    for r in rows:
        column = XTB_VALUE_COLUMNS.get(r["property"])
        if column and r["status"] == STATUS_OK:
            out[column] = r["value"]
        if r["status"] != STATUS_OK:
            notes.append(f"{r['property']}: {r['status']} ({r['detail']})")
        elif r.get("gate", "").startswith("demoted"):
            notes.append(f"{r['property']}: {r['gate']} (low confidence; cannot raise a score)")
    out["notes"] = "; ".join(dict.fromkeys(notes))
    for column in POLYMER_PASSTHROUGH:
        if candidate.get(column):
            out[column] = candidate[column]
    return out


def write_csv(path: str, columns: list[str], rows: list[dict]) -> None:
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    extra_cols = [c for r in rows for c in r if c not in columns]
    fieldnames = columns + list(dict.fromkeys(extra_cols))
    with open(path, "w", newline="", encoding="utf-8") as handle:
        writer = csv.DictWriter(handle, fieldnames=fieldnames, extrasaction="ignore")
        writer.writeheader()
        for row in rows:
            writer.writerow({k: row.get(k, "") for k in fieldnames})


# --------------------------------------------------------------------------


def cmd_list(args) -> int:
    for name in sorted(PROVIDER_CLASSES):
        cls = PROVIDER_CLASSES[name]
        print(name)
        provides = ", ".join(sorted(cls.provides)) or "whatever its --fixture table holds"
        print(f"  provides           : {provides}")
        print(f"  requires           : {', '.join(sorted(cls.requires))}")
        print(f"  evidence_level     : {cls.evidence_level}")
        print(f"  geometry_dependent : {'yes' if cls.geometry_dependent else 'no'}")
        print(f"  opt-in             : {'yes (--allow-stub)' if cls.needs_opt_in else 'no'}")
    return 0


def cmd_run(args) -> int:
    rows = read_rows(args.candidates)
    properties = split_list(args.properties)
    providers = build_providers(args)
    assignments, unserved = route(properties, providers)
    if unserved:
        raise SystemExit(f"no listed provider serves: {', '.join(unserved)} "
                         f"(providers: {', '.join(providers)}); see `list`")

    gates = resolve_gates(assignments, providers, load_proxies(args.state))
    frozen = sorted(f"{p} ({e.get('proxy_id', e['proxy_name'])})"
                    for (n, p), e in gates.items() if e["status"].strip() == "frozen")
    if frozen and not args.ignore_frozen:
        raise SystemExit(
            "refusing: these properties route to a proxy an experiment froze: "
            + ", ".join(frozen) + ". Route them to another provider, drop them, or pass "
            "--ignore-frozen to record them as refused rows. Run `preflight` for details.")

    cache = ResultCache(args.cache, reuse_failed=args.reuse_failed)
    version = skill_version(Path(__file__))
    all_rows, xtb_rows = [], []
    counts = {"hit": 0, "miss": 0, "bypass_unverified": 0, "off": 0, "skipped": 0,
              "refused_frozen": 0}
    for cid, candidate, prop_rows, extras in run_candidates(
            rows, assignments, providers, cache, version, refresh=args.refresh, gates=gates):
        all_rows.extend(prop_rows)
        for r in prop_rows:
            counts[r["cache"]] = counts.get(r["cache"], 0) + 1
        if "xtb" in assignments:
            xtb_props = [r for r in prop_rows if r["provider"] == "xtb"]
            xtb_rows.append(xtb_result_row(cid, candidate, xtb_props, extras.get("xtb", {})))
    cache.close()

    write_csv(args.out, PROPERTY_COLUMNS, all_rows)
    ok = sum(1 for r in all_rows if r["status"] == STATUS_OK)
    print(f"wrote {args.out}: {len(all_rows)} values, {ok} ok; "
          + ", ".join(f"{k}={v}" for k, v in counts.items() if v))
    if args.xtb_results:
        if "xtb" not in assignments:
            raise SystemExit("--xtb-results needs at least one property routed to the xtb provider")
        write_csv(args.xtb_results, XTB_RESULT_COLUMNS, xtb_rows)
        tally = {}
        for r in xtb_rows:
            tally[r["xtb_status"]] = tally.get(r["xtb_status"], 0) + 1
        print(f"wrote {args.xtb_results}: " + ", ".join(f"{k}={v}" for k, v in sorted(tally.items())))
    if args.runs_json:
        summary = {
            "skill_version": version, "recorded_at": utc_now(),
            "candidates": len(rows), "properties": properties,
            "routes": [
                {"property": p, "provider": n, "method": providers[n].method,
                 "tool_version": providers[n].tool_version,
                 "evidence_level": providers[n].evidence_level,
                 "cache_hits": sum(1 for r in all_rows if r["property"] == p and r["cache"] == "hit"),
                 "computed": sum(1 for r in all_rows if r["property"] == p
                                 and r["cache"] in ("miss", "bypass_unverified", "off")),
                 "failed": sum(1 for r in all_rows if r["property"] == p and r["status"] != STATUS_OK)}
                for n, ps in assignments.items() for p in ps
            ],
            "cache_path": str(args.cache) if args.cache else None,
        }
        Path(args.runs_json).parent.mkdir(parents=True, exist_ok=True)
        Path(args.runs_json).write_text(json.dumps(summary, indent=2, ensure_ascii=False) + "\n",
                                        encoding="utf-8")
        print(f"wrote {args.runs_json}")
    return 0


def resolve_gates(assignments, providers, proxies) -> dict:
    gates = {}
    for name, props in assignments.items():
        for prop in props:
            entry = gate(proxies, name, providers[name].method, prop)
            if entry:
                gates[(name, prop)] = entry
    return gates


def cmd_preflight(args) -> int:
    """Everything that would make Steps 8-9 fail or mislead, found before Step 7."""
    rows = read_rows(args.candidates)
    properties = split_list(args.properties)
    providers = build_providers(args)
    assignments, unserved = route(properties, providers)
    gates = resolve_gates(assignments, providers, load_proxies(args.state))

    lines = [
        "# Property preflight", "",
        f"- candidates: `{Path(args.candidates).name}` ({len(rows)} rows)",
        f"- requested properties: {', '.join(properties)}",
        f"- providers, in priority order: {', '.join(providers)}",
        f"- skill version: {skill_version(Path(__file__))}",
        f"- state: `{Path(args.state).name}`" if args.state else "- state: none given (frozen proxies not checked)",
        "", "## Routing", "",
        "| property | provider | method | tool version | evidence level | gate |",
        "|---|---|---|---|---|---|",
    ]
    for prop in properties:
        name = next((n for n, ps in assignments.items() if prop in ps), None)
        if name is None:
            lines.append(f"| {prop} | **none** | — | — | — | — |")
            continue
        inst = providers[name]
        lines.append(f"| {prop} | {name} | {inst.method} | {inst.tool_version} | "
                     f"{inst.evidence_level} | {gate_label(gates.get((name, prop))) or '—'} |")

    blockers, notes = [], []
    if unserved:
        blockers.append(f"**No provider** serves {', '.join(unserved)}. Add a provider or drop "
                        "the property; an objective nothing can evidence must be declared as "
                        "un-evidenced in DESIGN_REPORT.md.")
    for (name, prop), entry in sorted(gates.items()):
        text = (f"`{prop}` from `{name}` matches `invalidated_proxies` entry "
                f"`{entry.get('proxy_id', '?')}` ({entry['status'].strip()}). Reason: "
                f"{entry.get('reason', '')} Evidence: {entry.get('evidence_ref', '')}. "
                f"Replacement hypothesis: {entry.get('replacement_hypothesis', '')}")
        (blockers if entry["status"].strip() == "frozen" else notes).append(
            ("**Frozen source**: " if entry["status"].strip() == "frozen" else "Demoted source: ")
            + text)
    if "xtb" in assignments and providers["xtb"].tool_version == "unavailable":
        blockers.append("**xtb is not available** (no binary on PATH or at --xtb-binary): every "
                        "xTB property would be `not_run`.")

    per_candidate = []
    for row in rows:
        cid = row.get("candidate_id") or row.get("id") or "?"
        try:
            canonical_identity(row.get("smiles", ""))
        except ProviderError as exc:
            per_candidate.append((cid, "structure", str(exc)))
            continue
        for name in assignments:
            inst = providers[name]
            missing = sorted(c for c in inst.requires if not (row.get(c) or "").strip())
            if missing:
                per_candidate.append((cid, name, f"lacks {', '.join(missing)}"))
                continue
            try:
                inst.cache_basis(dict(row))
            except ProviderError as exc:
                per_candidate.append((cid, name, str(exc)))
    if per_candidate:
        blockers.append(f"**{len(per_candidate)} candidate problem(s)** a provider would refuse "
                        "(listed below). Fix the structure or the column before approval.")

    lines += ["", "## Blockers", ""]
    lines += [f"- {b}" for b in blockers] or ["None."]
    if notes:
        lines += ["", "## Notes", ""] + [f"- {n}" for n in notes]
    if per_candidate:
        lines += ["", "## Candidates", "", "| candidate | provider | problem |", "|---|---|---|"]
        for cid, name, problem in per_candidate[: args.max_rows]:
            lines.append(f"| {cid} | {name} | {problem} |")
        if len(per_candidate) > args.max_rows:
            lines.append(f"| … | | {len(per_candidate) - args.max_rows} more |")

    text = "\n".join(lines) + "\n"
    if args.out:
        Path(args.out).parent.mkdir(parents=True, exist_ok=True)
        Path(args.out).write_text(text, encoding="utf-8")
        print(f"wrote {args.out}: {len(blockers)} blocker(s), {len(notes)} note(s)")
    else:
        print(text, end="")
    return 2 if (blockers and args.strict) else 0


def cmd_cache(args) -> int:
    cache = ResultCache(args.cache)
    if args.purge or args.purge_status or args.purge_provider:
        print(f"removed {cache.purge(args.purge_provider, args.purge_status)} entries")
    else:
        print(json.dumps(cache.stats(), indent=2, ensure_ascii=False))
    cache.close()
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="cmd", required=True)
    sub.add_parser("list", help="show providers").set_defaults(func=cmd_list)

    pre = sub.add_parser("preflight", help="find blockers before Step 7")
    p = sub.add_parser("run", help="compute or reuse properties")
    for q in (pre, p):
        q.add_argument("--candidates", required=True, help="candidates or filtered CSV")
        q.add_argument("--properties", required=True, help="comma-separated property names")
        q.add_argument("--provider",
                       help="comma-separated providers in priority order (default rdkit,xtb)")
        q.add_argument("--allow-stub", action="store_true",
                       help="permit the fabricated stub provider")
        q.add_argument("--state", help="DESIGN_LOOP_STATE.json, to honour invalidated_proxies")
        q.add_argument("--fixture", help="cited value table for the fixture provider")
    pre.add_argument("--out", help="write ROUND_N_PREFLIGHT.md here (default: stdout)")
    pre.add_argument("--strict", action="store_true", help="exit 2 when there is a blocker")
    pre.add_argument("--max-rows", type=int, default=40, help="candidate problems listed")
    p.add_argument("--ignore-frozen", action="store_true",
                   help="record frozen-proxy properties as refused rows instead of stopping")
    p.add_argument("--cache", help="SQLite result cache; omit to disable reuse")
    p.add_argument("--refresh", action="store_true", help="recompute and overwrite cache entries")
    p.add_argument("--reuse-failed", action="store_true",
                   help="serve cached failures instead of retrying them")
    p.add_argument("--out", required=True, help="ROUND_N_PROPERTIES.csv (one row per value)")
    p.add_argument("--xtb-results", help="also write ROUND_N_XTB_RESULTS.csv in the schema layout")
    p.add_argument("--runs-json", help="also write a per-property run summary")
    for q in (pre, p):
        g = q.add_argument_group("xtb provider")
        g.add_argument("--xtb-binary", help="path to xtb (default: first on PATH)")
        g.add_argument("--jobs-dir", help="keep each job's input, output and geometry here")
        g.add_argument("--timeout", type=float, default=1800.0, help="seconds per molecule")
        g.add_argument("--gfn", type=int, default=2, choices=(0, 1, 2))
        g.add_argument("--opt", default="normal",
                       help="optimisation level (crude ... vtight), or 'none' for a single point")
        g.add_argument("--solvent", help="ALPB solvent name; omit for gas phase")
        g.add_argument("--embed-seed", type=int, default=61453,
                       help="ETKDG seed (part of the cache key)")
    pre.set_defaults(func=cmd_preflight)
    p.set_defaults(func=cmd_run)

    c = sub.add_parser("cache", help="inspect or prune the result cache")
    c.add_argument("--cache", required=True)
    c.add_argument("--purge", action="store_true", help="remove every entry")
    c.add_argument("--purge-provider")
    c.add_argument("--purge-status", help="e.g. fail, after fixing the environment")
    c.set_defaults(func=cmd_cache)
    return parser


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
