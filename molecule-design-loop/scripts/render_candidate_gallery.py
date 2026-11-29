#!/usr/bin/env python3
"""Render molecule-design candidate CSV rows into a standalone HTML gallery."""

from __future__ import annotations

import argparse
import csv
import html
import json
import random
import re
import zlib
from pathlib import Path

from rdkit import Chem, Geometry, RDLogger
from rdkit.Chem import AllChem, rdDepictor
from rdkit.Chem.Draw import rdMolDraw2D

RDLogger.DisableLog("rdApp.*")


BACKBONE_COLOR = (0.12, 0.44, 0.37)
SIDE_CHAIN_COLOR = (0.82, 0.46, 0.18)
CONNECTION_COLOR = (0.78, 0.12, 0.18)

# Fixed, colour-blind-safe monomer colours (Okabe-Ito). Unit A is always blue,
# unit B always orange, and so on, in the topology bar, the monomer cards and 3D.
MONOMER_COLORS = ["#0072B2", "#E69F00", "#009E73", "#CC79A7", "#56B4E9", "#D55E00"]
END_GROUP_COLOR = "#8a877c"
HETERO_COLORS = {"O": "#E03C31", "N": "#2F5BD3", "S": "#C9A400", "P": "#E08A00", "F": "#3FA34D", "Cl": "#3FA34D", "Br": "#8B3A2B", "I": "#6A2C91"}
TOPOLOGY_ALIASES = {
    "homo": "homopolymer", "homopolymer": "homopolymer",
    "random": "random", "statistical": "random", "stat": "random",
    "block": "block", "diblock": "block", "triblock": "block",
    "alternating": "alternating", "alt": "alternating",
    "gradient": "gradient", "tapered": "gradient",
    "graft": "graft", "brush": "graft", "comb": "graft",
}
THREE_D_CDN = "https://cdn.jsdelivr.net/npm/3dmol@2.4.0/build/3Dmol-min.js"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("input_csv", help="Candidate or filtered candidate CSV")
    parser.add_argument("output_html", help="Standalone HTML gallery output")
    parser.add_argument("--title", default="Molecule Design Candidate Gallery")
    parser.add_argument("--limit", type=int, default=None, help="Optional max rows to render")
    parser.add_argument(
        "--polymer-3d",
        action="store_true",
        help="Embed a 3Dmol.js viewer of a short display oligomer for polymer rows "
        "(loads 3Dmol.js from a CDN; the static 2D views work offline)",
    )
    parser.add_argument(
        "--oligomer-length",
        type=int,
        choices=(3, 5),
        default=3,
        help="Repeat units in the 3D display oligomer (trimer or pentamer)",
    )
    return parser.parse_args()


def read_rows(path: Path) -> list[dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as handle:
        return list(csv.DictReader(handle))


def choose_smiles(row: dict[str, str]) -> str:
    for key in (
        "rdkit_display_smiles",
        "oligomer_model_smiles",
        "rdkit_input_smiles",
        "canonical_smiles",
        "smiles",
    ):
        value = (row.get(key) or "").strip()
        if value:
            return value
    return ""


def choose_repeat_unit_smiles(row: dict[str, str]) -> str:
    for key in ("repeat_unit_display_smiles", "repeat_unit_smiles"):
        value = (row.get(key) or "").strip()
        if value:
            return value
    return ""


def parse_atom_indices(value: str, atom_count: int | None = None) -> list[int]:
    raw = [int(match) for match in re.findall(r"\d+", value or "")]
    if not raw:
        return []
    zero_based = [idx for idx in raw if atom_count is None or 0 <= idx < atom_count]
    if zero_based:
        return list(dict.fromkeys(zero_based))
    one_based = [idx - 1 for idx in raw if atom_count is None or 1 <= idx <= atom_count]
    return list(dict.fromkeys(one_based))


def parse_side_chain_fragments(value: str) -> list[tuple[str, str]]:
    fragments: list[tuple[str, str]] = []
    for index, chunk in enumerate(re.split(r"[;|]", value or ""), start=1):
        chunk = chunk.strip()
        if not chunk:
            continue
        if ":" in chunk:
            label, smiles = chunk.split(":", 1)
            fragments.append((label.strip() or f"side_chain_{index}", smiles.strip()))
        else:
            fragments.append((f"side_chain_{index}", chunk))
    return fragments


def parse_path_tokens(value: str, start: str = "", end: str = "") -> list[str]:
    tokens = [
        token.strip()
        for token in re.split(r"\s*(?:->|=>|,|;|\|)\s*", value or "")
        if token.strip()
    ]
    if not tokens:
        tokens = [token for token in (start.strip(), end.strip()) if token]
    if start.strip() and (not tokens or tokens[0] != start.strip()):
        tokens.insert(0, start.strip())
    if end.strip() and (not tokens or tokens[-1] != end.strip()):
        tokens.append(end.strip())
    return tokens


def parse_callout_tokens(value: str) -> list[str]:
    return [
        token.strip()
        for token in re.split(r"\s*(?:;|\|)\s*", value or "")
        if token.strip()
    ]


def path_bonds(mol: Chem.Mol, atom_indices: list[int]) -> list[int]:
    bonds: list[int] = []
    for begin, end in zip(atom_indices, atom_indices[1:]):
        bond = mol.GetBondBetweenAtoms(begin, end)
        if bond is not None:
            bonds.append(bond.GetIdx())
    return bonds


def molecule_svg(
    smiles: str,
    width: int = 320,
    height: int = 220,
    add_atom_indices: bool = False,
    show_repeat_handles: bool = False,
    highlight_atoms: dict[int, tuple[float, float, float]] | None = None,
    highlight_bonds: dict[int, tuple[float, float, float]] | None = None,
) -> str:
    mol = Chem.MolFromSmiles(smiles) if smiles else None
    if mol is None:
        return '<div class="invalid-mol">Invalid SMILES</div>'

    drawer = rdMolDraw2D.MolDraw2DSVG(width, height)
    options = drawer.drawOptions()
    options.padding = 0.05
    options.addAtomIndices = add_atom_indices
    if show_repeat_handles:
        for atom in mol.GetAtoms():
            if atom.GetAtomicNum() == 0 and atom.GetAtomMapNum():
                options.atomLabels[atom.GetIdx()] = f"*:{atom.GetAtomMapNum()}"
    rdMolDraw2D.PrepareAndDrawMolecule(
        drawer,
        mol,
        highlightAtoms=list((highlight_atoms or {}).keys()),
        highlightBonds=list((highlight_bonds or {}).keys()),
        highlightAtomColors=highlight_atoms or {},
        highlightBondColors=highlight_bonds or {},
    )
    drawer.FinishDrawing()
    return drawer.GetDrawingText().replace("svg:", "")


def backbone_svg(smiles: str, backbone_atoms: list[int], backbone_only_smiles: str = "") -> str:
    if backbone_only_smiles.strip():
        return molecule_svg(backbone_only_smiles.strip(), width=300, height=180, add_atom_indices=True)
    mol = Chem.MolFromSmiles(smiles) if smiles else None
    if mol is None or len(backbone_atoms) < 2:
        return '<div class="invalid-mol">Backbone path unavailable</div>'
    bonds = path_bonds(mol, backbone_atoms)
    if not bonds:
        return '<div class="invalid-mol">Backbone bonds unavailable</div>'
    submol = Chem.PathToSubmol(mol, bonds)
    backbone_smiles = Chem.MolToSmiles(submol)
    return molecule_svg(backbone_smiles, width=300, height=180, add_atom_indices=True)


def badge(label: str, value: str) -> str:
    safe_label = html.escape(label)
    safe_value = html.escape(value or "n/a")
    return f'<span class="badge"><strong>{safe_label}:</strong> {safe_value}</span>'


def metadata_rows(row: dict[str, str]) -> str:
    skip = {"smiles", "canonical_smiles", "rdkit_display_smiles"}
    lines: list[str] = []
    for key, value in row.items():
        if key is None:
            continue
        if key in skip or not value:
            continue
        lines.append(
            "<tr>"
            f"<th>{html.escape(key)}</th>"
            f"<td>{html.escape(value)}</td>"
            "</tr>"
        )
    return "".join(lines)


def polymer_guide(row: dict[str, str]) -> str:
    fields = [
        ("sru_bracket_schematic", "SRU schematic"),
        ("repeat_unit_handles_explanation", "repeat-unit handles"),
        ("polymer_notation", "polymer"),
        ("rdkit_display_smiles", "display"),
        ("monomer_smiles", "monomer"),
        ("repeat_unit_smiles", "repeat unit"),
        ("oligomer_model_smiles", "oligomer model"),
        ("backbone_start_atom", "backbone start"),
        ("backbone_end_atom", "backbone end"),
        ("backbone_connection_points", "connection points"),
        ("backbone_direction_label", "backbone direction"),
        ("backbone_path_atoms", "backbone path"),
        ("side_chain_attachment_atoms", "side-chain atoms"),
        ("side_chain_fragment_smiles", "side-chain fragments"),
        ("side_chain_descriptions", "side chains"),
        ("end_group_model", "end groups"),
        ("surrogate_scope", "scope"),
    ]
    items = []
    for key, label in fields:
        value = (row.get(key) or "").strip()
        if value:
            items.append(f"<dt>{html.escape(label)}</dt><dd>{html.escape(value)}</dd>")
    if not items:
        return ""
    return '<section class="polymer-guide"><h3>Polymer map</h3><dl>' + "".join(items) + "</dl></section>"


def sru_bracket_view(row: dict[str, str], show_figure: bool = True) -> str:
    schematic = (row.get("sru_bracket_schematic") or "").strip()
    handles = (row.get("repeat_unit_handles_explanation") or "").strip()
    repeat_smiles = choose_repeat_unit_smiles(row)
    if not schematic and not handles and not repeat_smiles:
        return ""
    candidate_id = row.get("candidate_id") or "candidate"
    side_text = (row.get("side_chain_descriptions") or "").strip()
    side_html = f'<p class="sru-side">{html.escape(side_text)}</p>' if side_text else ""
    schematic_html = f'<div class="sru-schematic">{html.escape(schematic)}</div>' if schematic else ""
    caption = (row.get("repeat_unit_caption") or "").strip()
    if not caption:
        caption_lines = [
            f"{candidate_id} intended repeat unit",
            "[*:1] and [*:2] = polymer chain extension",
        ]
        if side_text:
            caption_lines.append(side_text)
        caption = "\n".join(caption_lines)
    repeat_unit_html = ""
    if not show_figure:
        if not schematic and not handles:
            return ""
        repeat_smiles = ""
    if repeat_smiles:
        repeat_unit_html = (
            '<figure class="repeat-unit-figure">'
            f"{molecule_svg(repeat_smiles, width=760, height=360, show_repeat_handles=True)}"
            f"<figcaption>{html.escape(caption)}</figcaption>"
            "</figure>"
        )
    handles_html = f'<pre class="handles-explanation">{html.escape(handles)}</pre>' if handles else ""
    return (
        '<section class="sru-view">'
        "<h3>Primary polymer view</h3>"
        f"{repeat_unit_html}"
        f"{schematic_html}"
        f"{handles_html}"
        f"{side_html}"
        "</section>"
    )


def backbone_direction_schematic(row: dict[str, str]) -> str:
    start = row.get("backbone_start_atom") or "START"
    end = row.get("backbone_end_atom") or "END"
    path_value = row.get("backbone_direction_label") or row.get("backbone_path_atoms") or ""
    tokens = parse_path_tokens(path_value, start, end)
    if len(tokens) < 2:
        return ""

    nodes = []
    for index, token in enumerate(tokens):
        node_class = "chain-node"
        label = html.escape(token)
        if index == 0:
            node_class += " chain-start"
            label = f"<strong>START</strong><span>{label}</span>"
        elif index == len(tokens) - 1:
            node_class += " chain-end"
            label = f"<strong>END</strong><span>{label}</span>"
        else:
            label = f"<span>{label}</span>"
        nodes.append(f'<span class="{node_class}">{label}</span>')
        if index != len(tokens) - 1:
            nodes.append('<span class="chain-arrow">-&gt;</span>')

    side_descriptions = parse_callout_tokens(row.get("side_chain_descriptions") or "")
    side_attachments = parse_callout_tokens(row.get("side_chain_attachment_atoms") or "")
    side_fragments = parse_side_chain_fragments(row.get("side_chain_fragment_smiles") or "")
    callouts = []
    for index, description in enumerate(side_descriptions):
        attachment = side_attachments[index] if index < len(side_attachments) else ""
        prefix = f"{attachment}: " if attachment else ""
        callouts.append(f"<li>{html.escape(prefix + description)}</li>")
    for label, smiles in side_fragments:
        callouts.append(f"<li>{html.escape(label)}: <code>{html.escape(smiles)}</code></li>")

    callout_html = ""
    if callouts:
        callout_html = '<ul class="side-callouts">' + "".join(callouts) + "</ul>"

    return (
        '<section class="backbone-direction">'
        "<h4>Backbone direction</h4>"
        '<div class="chain-track">'
        + "".join(nodes)
        + "</div>"
        + callout_html
        + "</section>"
    )


def polymer_depiction_packet(row: dict[str, str], smiles: str) -> str:
    if not has_polymer_map(row):
        return ""
    mol = Chem.MolFromSmiles(smiles) if smiles else None
    atom_count = mol.GetNumAtoms() if mol is not None else None
    backbone_atoms = parse_atom_indices(row.get("backbone_path_atoms") or "", atom_count)
    side_atoms = parse_atom_indices(row.get("side_chain_attachment_atoms") or "", atom_count)
    connection_atoms = parse_atom_indices(
        " ".join(
            [
                row.get("connection_point_atoms") or "",
                row.get("backbone_start_atom") or "",
                row.get("backbone_end_atom") or "",
                row.get("backbone_connection_points") or "",
            ]
        ),
        atom_count,
    )
    highlight_atoms = {idx: BACKBONE_COLOR for idx in backbone_atoms}
    highlight_atoms.update({idx: SIDE_CHAIN_COLOR for idx in side_atoms})
    highlight_atoms.update({idx: CONNECTION_COLOR for idx in connection_atoms})
    highlight_bonds = {}
    if mol is not None:
        highlight_bonds = {idx: BACKBONE_COLOR for idx in path_bonds(mol, backbone_atoms)}

    full = molecule_svg(
        smiles,
        add_atom_indices=True,
        highlight_atoms=highlight_atoms,
        highlight_bonds=highlight_bonds,
    )
    backbone = backbone_svg(smiles, backbone_atoms, row.get("backbone_only_smiles") or "")
    side_fragments = parse_side_chain_fragments(row.get("side_chain_fragment_smiles") or "")
    side_cards = []
    for label, fragment_smiles in side_fragments:
        side_cards.append(
            '<div class="side-fragment">'
            f"<h4>{html.escape(label)}</h4>"
            f"{molecule_svg(fragment_smiles, width=220, height=150, add_atom_indices=True)}"
            f'<p class="smiles">{html.escape(fragment_smiles)}</p>'
            "</div>"
        )
    if not side_cards:
        side_cards.append(
            '<div class="side-fragment text-only">'
            f"<p>{html.escape(row.get('side_chain_descriptions') or 'No side-chain fragments provided.')}</p>"
            "</div>"
        )

    return (
        '<section class="polymer-packet">'
        "<h3>Polymer depiction packet</h3>"
        f"{backbone_direction_schematic(row)}"
        '<div class="packet-grid">'
        f'<div><h4>Full oligomer</h4>{full}</div>'
        f'<div><h4>Backbone only</h4>{backbone}</div>'
        f'<div><h4>Side chains</h4>{"".join(side_cards)}</div>'
        "</div>"
        '<p class="legend"><span class="legend-backbone">main chain</span> '
        '<span class="legend-side">side-chain attachments</span> '
        '<span class="legend-connection">extension points</span></p>'
        "</section>"
    )


# --------------------------------------------------------------------------
# Polymer overview: repeat units + metadata instead of one long-chain drawing.
# --------------------------------------------------------------------------


def _first(row: dict[str, str], *keys: str) -> str:
    for key in keys:
        value = (row.get(key) or "").strip()
        if value:
            return value
    return ""


def normalise_topology(value: str) -> str:
    key = re.sub(r"[^a-z]", "", (value or "").lower())
    return TOPOLOGY_ALIASES.get(key, key)


def parse_repeat_units(value) -> list[dict[str, str]]:
    """Accept a JSON list of {label, smiles, name, role} or `A:SMILES;B:SMILES`."""
    units: list[dict[str, str]] = []
    if isinstance(value, list):
        for index, item in enumerate(value):
            if isinstance(item, str):
                item = {"smiles": item}
            if not isinstance(item, dict) or not str(item.get("smiles", "")).strip():
                continue
            units.append(
                {
                    "label": str(item.get("label") or chr(ord("A") + index)),
                    "smiles": str(item["smiles"]).strip(),
                    "name": str(item.get("name") or ""),
                    "role": str(item.get("role") or ""),
                }
            )
        return units
    for index, (label, smiles) in enumerate(parse_side_chain_fragments(value or "")):
        if label.startswith("side_chain_"):
            label = chr(ord("A") + index)
        name = ""
        if "=" in label:
            label, name = (part.strip() for part in label.split("=", 1))
        units.append({"label": label, "smiles": smiles, "name": name, "role": ""})
    return units


def parse_ratio(value, count: int) -> tuple[list[float], str]:
    """`1:1`, `A:B = 70:30`, `[3, 1]` -> normalised weights plus display text."""
    if isinstance(value, (list, tuple)):
        numbers = [float(x) for x in value]
        text = ":".join(f"{x:g}" for x in numbers)
    else:
        text = str(value or "").strip()
        numeric_part = text.split("=", 1)[1] if "=" in text else text
        numbers = [float(x) for x in re.findall(r"\d+(?:\.\d+)?", numeric_part)]
    if count <= 0:
        return [], text
    if len(numbers) != count or sum(numbers) <= 0:
        return [1.0 / count] * count, text
    total = sum(numbers)
    return [x / total for x in numbers], text


def parse_end_groups(value) -> dict[str, str]:
    if isinstance(value, dict):
        return {
            "alpha": str(value.get("alpha") or value.get("start") or value.get("head") or ""),
            "omega": str(value.get("omega") or value.get("end") or value.get("tail") or ""),
        }
    text = str(value or "").strip()
    if not text:
        return {"alpha": "", "omega": ""}
    parts = [part.strip() for part in re.split(r"\s*(?:;|\||/)\s*", text) if part.strip()]
    found = {"alpha": "", "omega": ""}
    for part in parts:
        match = re.match(r"(?i)(alpha|α|start|head|omega|ω|end|tail)\s*[:=]\s*(.+)", part)
        if match:
            slot = "alpha" if match.group(1).lower() in {"alpha", "α", "start", "head"} else "omega"
            found[slot] = match.group(2).strip()
    if found["alpha"] or found["omega"]:
        return found
    if len(parts) >= 2:
        return {"alpha": parts[0], "omega": parts[1]}
    return {"alpha": "", "omega": parts[0]}


def polymer_spec(row: dict[str, str]) -> dict | None:
    """Structured polymer description from `polymer_spec_json` or flat columns.

    Returns None when the row carries no repeat unit, so small-molecule rows and
    legacy polymer rows without unit data keep their old layout.
    """
    data: dict = {}
    raw_json = (row.get("polymer_spec_json") or "").strip()
    if raw_json:
        try:
            loaded = json.loads(raw_json)
            if isinstance(loaded, dict):
                data = loaded
        except json.JSONDecodeError:
            data = {"_json_error": "polymer_spec_json does not parse as JSON"}

    units = parse_repeat_units(data.get("repeat_units") or _first(row, "repeat_units"))
    if not units:
        fallback = choose_repeat_unit_smiles(row)
        if fallback:
            units = [{"label": "A", "smiles": fallback, "name": "", "role": ""}]
    if not units:
        return None
    for index, unit in enumerate(units):
        unit["color"] = MONOMER_COLORS[index % len(MONOMER_COLORS)]

    topology_raw = str(data.get("topology") or _first(row, "polymer_topology") or "")
    topology = normalise_topology(topology_raw) or ("homopolymer" if len(units) == 1 else "random")
    weights, ratio_text = parse_ratio(
        data.get("ratio") if data.get("ratio") not in (None, "") else _first(row, "monomer_ratio", "comonomer_ratio"),
        len(units),
    )
    dp = str(data.get("dp") or data.get("DP") or _first(row, "degree_of_polymerization", "dp") or "")
    end_groups = parse_end_groups(data.get("end_groups") or _first(row, "end_groups", "end_group_model"))
    bigsmiles = str(data.get("bigsmiles") or _first(row, "bigsmiles") or "")
    if not bigsmiles and (row.get("polymer_notation") or "").strip().startswith("{"):
        bigsmiles = row["polymer_notation"].strip()
    graft_every = data.get("graft_every") or _first(row, "graft_every")
    return {
        "units": units,
        "topology": topology,
        "topology_raw": topology_raw,
        "weights": weights,
        "ratio_text": ratio_text,
        "dp": dp,
        "end_groups": end_groups,
        "bigsmiles": bigsmiles,
        "graft_every": int(graft_every) if str(graft_every or "").isdigit() else 0,
        "seed": zlib.crc32((row.get("candidate_id") or "").encode("utf-8")),
        "warning": data.get("_json_error", ""),
    }


def _counts(weights: list[float], total: int) -> list[int]:
    raw = [w * total for w in weights]
    counts = [max(1, int(round(x))) if w > 0 else 0 for x, w in zip(raw, weights)]
    while sum(counts) > total:
        counts[counts.index(max(counts))] -= 1
    while sum(counts) < total:
        counts[counts.index(min(counts))] += 1
    return counts


def topology_sequence(spec: dict, length: int = 12) -> list[int]:
    """Representative unit order for the schematic (not a simulated chain)."""
    n_units = len(spec["units"])
    topology = spec["topology"]
    if n_units == 1 or topology == "homopolymer":
        return [0] * length
    if topology == "alternating":
        return [i % n_units for i in range(length)]
    counts = _counts(spec["weights"], length)
    ordered = [index for index, count in enumerate(counts) for _ in range(count)]
    rng = random.Random(spec["seed"])
    if topology == "block":
        return ordered
    if topology == "gradient":
        keyed = [(pos + rng.uniform(-length / 4, length / 4), unit) for pos, unit in enumerate(ordered)]
        return [unit for _, unit in sorted(keyed)]
    rng.shuffle(ordered)
    return ordered


def _svg_text(x: float, y: float, text: str, anchor: str = "middle", size: int = 11) -> str:
    return (
        f'<text x="{x:.1f}" y="{y:.1f}" text-anchor="{anchor}" font-size="{size}" '
        f'fill="currentColor">{html.escape(text)}</text>'
    )


def topology_bar_svg(spec: dict) -> str:
    """Minimal bead schematic whose colours match the monomer cards below it."""
    units = spec["units"]
    bead, gap = 20, 4
    alpha = spec["end_groups"]["alpha"]
    omega = spec["end_groups"]["omega"]
    parts: list[str] = []

    if spec["topology"] == "graft" and len(units) >= 2:
        n_backbone = 10
        every = spec["graft_every"] or 3
        x0, y0 = 40, 14
        width = x0 * 2 + n_backbone * (bead + gap)
        height = y0 + bead + 3 * (bead + gap) + 18
        parts.append(
            f'<line x1="{x0 - 10}" y1="{y0 + bead / 2}" x2="{x0 + n_backbone * (bead + gap)}" '
            f'y2="{y0 + bead / 2}" stroke="{units[0]["color"]}" stroke-width="3"/>'
        )
        for i in range(n_backbone):
            x = x0 + i * (bead + gap)
            if i % every == 1:
                cx = x + bead / 2
                parts.append(
                    f'<line x1="{cx}" y1="{y0 + bead}" x2="{cx}" y2="{y0 + bead + 3 * (bead + gap)}" '
                    f'stroke="{units[1]["color"]}" stroke-width="3"/>'
                )
                for k in range(3):
                    parts.append(
                        f'<rect x="{x + 3}" y="{y0 + bead + gap + k * (bead + gap)}" width="{bead - 6}" '
                        f'height="{bead - 6}" rx="4" fill="{units[1]["color"]}"/>'
                    )
            parts.append(
                f'<rect x="{x}" y="{y0}" width="{bead}" height="{bead}" rx="5" fill="{units[0]["color"]}"/>'
            )
        caption = f"{units[0]['label']} backbone, {units[1]['label']} grafts"
        parts.append(_svg_text(width / 2, height - 4, caption))
        return (
            f'<svg class="topology-bar" viewBox="0 0 {width} {height}" role="img" '
            f'aria-label="graft topology schematic">{"".join(parts)}</svg>'
        )

    sequence = topology_sequence(spec)
    x = 8
    y = 12
    if alpha:
        parts.append(f'<circle cx="{x + 8}" cy="{y + bead / 2}" r="8" fill="{END_GROUP_COLOR}"/>')
        parts.append(_svg_text(2, y + bead + 16, f"α {alpha}"[:24], anchor="start", size=10))
        x += 22
    previous = None
    for unit_index in sequence:
        if spec["topology"] == "block" and previous is not None and unit_index != previous:
            parts.append(
                f'<line x1="{x}" y1="{y + bead / 2}" x2="{x + 10}" y2="{y + bead / 2}" '
                f'stroke="currentColor" stroke-width="2"/>'
            )
            x += 14
        parts.append(
            f'<rect x="{x}" y="{y}" width="{bead}" height="{bead}" rx="5" '
            f'fill="{units[unit_index]["color"]}"><title>{html.escape(units[unit_index]["label"])}</title></rect>'
        )
        x += bead + gap
        previous = unit_index
    omega_x = None
    if omega:
        parts.append(f'<circle cx="{x + 8}" cy="{y + bead / 2}" r="8" fill="{END_GROUP_COLOR}"/>')
        x += 22
        omega_x = x
    width = x + 8
    if omega_x is not None:
        parts.append(_svg_text(width - 2, y + bead + 16, f"ω {omega}"[:24], anchor="end", size=10))
    height = y + bead + (22 if (alpha or omega) else 8)
    return (
        f'<svg class="topology-bar" viewBox="0 0 {width} {height}" role="img" '
        f'aria-label="{html.escape(spec["topology"])} topology schematic">{"".join(parts)}</svg>'
    )


def sru_bracket_svg(smiles: str, width: int = 300, height: int = 210) -> str:
    """Draw one repeat unit with RDKit SRU brackets ( [ ... ]n ) across its handles."""
    mol = Chem.MolFromSmiles(smiles) if smiles else None
    if mol is None:
        return '<div class="invalid-mol">Invalid repeat-unit SMILES</div>'
    dummies = [atom.GetIdx() for atom in mol.GetAtoms() if atom.GetAtomicNum() == 0]
    if not dummies:
        return molecule_svg(smiles, width=width, height=height)
    rdDepictor.Compute2DCoords(mol)
    conf = mol.GetConformer()
    sgroup = Chem.CreateMolSubstanceGroup(mol, "SRU")
    for atom in mol.GetAtoms():
        if atom.GetAtomicNum() != 0:
            sgroup.AddAtomWithIdx(atom.GetIdx())
    for bond in mol.GetBonds():
        begin, end = bond.GetBeginAtomIdx(), bond.GetEndAtomIdx()
        if (begin in dummies) == (end in dummies):
            continue
        sgroup.AddBondWithIdx(bond.GetIdx())
        p, q = conf.GetAtomPosition(begin), conf.GetAtomPosition(end)
        mx, my = (p.x + q.x) / 2, (p.y + q.y) / 2
        dx, dy = q.x - p.x, q.y - p.y
        length = (dx * dx + dy * dy) ** 0.5 or 1.0
        nx, ny = -dy / length * 0.55, dx / length * 0.55
        sgroup.AddBracket(
            [
                Geometry.Point3D(mx + nx, my + ny, 0),
                Geometry.Point3D(mx - nx, my - ny, 0),
                Geometry.Point3D(0, 0, 0),
            ]
        )
    sgroup.SetProp("LABEL", "n")
    drawer = rdMolDraw2D.MolDraw2DSVG(width, height)
    options = drawer.drawOptions()
    options.padding = 0.12
    options.clearBackground = False
    options.annotationFontScale = 1.0
    for idx in dummies:
        options.atomLabels[idx] = " "
    rdMolDraw2D.PrepareAndDrawMolecule(drawer, mol)
    drawer.FinishDrawing()
    return drawer.GetDrawingText().replace("svg:", "")


def polymer_badges(spec: dict) -> str:
    topology = spec["topology"] or "unspecified"
    items = [("Topology", topology.capitalize())]
    if spec["dp"]:
        items.append(("DP", spec["dp"]))
    if len(spec["units"]) > 1:
        labels = ":".join(unit["label"] for unit in spec["units"])
        ratio = spec["ratio_text"].split("=", 1)[-1].strip() if spec["ratio_text"] else "not given"
        items.append((labels, ratio))
    ends = spec["end_groups"]
    if ends["alpha"] or ends["omega"]:
        items.append(("End groups", f"α {ends['alpha'] or '?'} / ω {ends['omega'] or '?'}"))
    chips = "".join(
        f'<span class="pbadge"><b>{html.escape(label)}</b> {html.escape(value)}</span>' for label, value in items
    )
    if spec["bigsmiles"]:
        chips += f'<span class="pbadge mono"><b>BigSMILES</b> {html.escape(spec["bigsmiles"])}</span>'
    return f'<div class="pbadges">{chips}</div>'


def monomer_cards(spec: dict) -> str:
    cards = []
    for unit in spec["units"]:
        mol = Chem.MolFromSmiles(unit["smiles"])
        wide = mol is not None and mol.GetNumHeavyAtoms() > 35
        title = unit["label"] + (f" · {unit['name']}" if unit["name"] else "")
        role = f'<span class="unit-role">{html.escape(unit["role"])}</span>' if unit["role"] else ""
        cards.append(
            f'<figure class="unit-card{" wide" if wide else ""}" style="--unit:{unit["color"]}">'
            f'<figcaption><span class="unit-chip"></span>{html.escape(title)}{role}</figcaption>'
            f"{sru_bracket_svg(unit['smiles'], *((620, 360) if wide else (300, 210)))}"
            f'<p class="smiles">{html.escape(unit["smiles"])}</p>'
            "</figure>"
        )
    return '<div class="unit-grid">' + "".join(cards) + "</div>"


def polymer_overview(row: dict[str, str], spec: dict, viewer_html: str = "") -> str:
    warning = f'<p class="spec-warning">{html.escape(spec["warning"])}</p>' if spec["warning"] else ""
    return (
        '<section class="polymer-overview">'
        "<h3>Polymer at a glance</h3>"
        f"{warning}"
        f'<div class="topology-wrap">{topology_bar_svg(spec)}</div>'
        f"{polymer_badges(spec)}"
        f"{monomer_cards(spec)}"
        f"{viewer_html}"
        '<p class="overview-note">Bead order is a schematic of the topology and ratio, not a '
        "simulated sequence. Each card shows one repeat unit; [ ]n brackets mark where it joins "
        "the next unit.</p>"
        "</section>"
    )


# ---------------------------- 3D display oligomer ----------------------------


def _tint(hex_color: str, amount: float = 0.55) -> str:
    r, g, b = (int(hex_color[i : i + 2], 16) for i in (1, 3, 5))
    mix = [round(c + (255 - c) * amount) for c in (r, g, b)]
    return "#" + "".join(f"{c:02x}" for c in mix)


def build_display_oligomer(spec: dict, length: int) -> dict | None:
    """H-capped oligomer of `length` units joined [*:2] -> [*:1], with a 3D embed.

    Display only: the computational surrogate for RDKit/xTB stays the approved
    `oligomer_model_smiles`, which may use real end groups.
    """
    units = spec["units"]
    if spec["topology"] == "graft":
        sequence = [0] * length  # backbone only; grafts are shown in the 2D schematic
    else:
        sequence = topology_sequence(spec, length=max(length, 12))
        if spec["topology"] == "block" and len(units) > 1:
            middle = len(sequence) // 2
            start = max(0, middle - length // 2)
            sequence = sequence[start : start + length]
        else:
            sequence = sequence[:length]
    pieces = []
    for position, unit_index in enumerate(sequence):
        mol = Chem.MolFromSmiles(units[unit_index]["smiles"])
        if mol is None:
            return None
        maps = sorted({a.GetAtomMapNum() for a in mol.GetAtoms() if a.GetAtomicNum() == 0})
        dummies = [a for a in mol.GetAtoms() if a.GetAtomicNum() == 0]
        if len(dummies) != 2:
            return None
        head, tail = (dummies if maps != [1, 2] else sorted(dummies, key=lambda a: a.GetAtomMapNum()))
        head.SetAtomMapNum(1000 + position)
        tail.SetAtomMapNum(1000 + position + 1)
        for atom in mol.GetAtoms():
            atom.SetIntProp("unit_index", unit_index)
            atom.SetIntProp("position", position)
        pieces.append(mol)
    combined = pieces[0]
    for piece in pieces[1:]:
        combined = Chem.CombineMols(combined, piece)
    params = Chem.MolzipParams()
    params.label = Chem.MolzipLabel.AtomMapNumber
    zipped = Chem.RWMol(Chem.molzip(combined, params))
    ends = []
    for atom in zipped.GetAtoms():
        if atom.GetAtomicNum() == 0:
            ends.append(atom.GetNeighbors()[0].GetIdx())
            atom.SetAtomicNum(1)
            atom.SetAtomMapNum(0)
            atom.SetIsotope(0)
    if len(ends) != 2:
        return None
    for idx in ends:
        zipped.GetAtomWithIdx(idx).SetIntProp("chain_end", 1)
    mol = Chem.RemoveHs(zipped.GetMol())
    try:
        Chem.SanitizeMol(mol)
    except Exception:  # noqa: BLE001 - any sanitisation failure means no 3D view
        return None
    end_atoms = [a.GetIdx() for a in mol.GetAtoms() if a.HasProp("chain_end")]
    if len(end_atoms) == 2 and end_atoms[0] != end_atoms[1]:
        backbone = list(Chem.GetShortestPath(mol, end_atoms[0], end_atoms[1]))
    else:
        backbone = end_atoms
    molh = Chem.AddHs(mol)
    # Long flexible oligomers with stereocentres often fail ETKDG's first try;
    # random starting coordinates and a few seeds fix almost all of them.
    embedded = False
    for seed, random_coords in ((0xF00D, False), (0xF00D, True), (7, True), (42, True)):
        params3d = AllChem.ETKDGv3()
        params3d.randomSeed = seed
        params3d.useRandomCoords = random_coords
        params3d.maxIterations = 2000
        if AllChem.EmbedMolecule(molh, params3d) == 0:
            embedded = True
            break
    if not embedded:
        return None
    try:
        AllChem.MMFFOptimizeMolecule(molh, maxIters=500)
    except Exception:  # noqa: BLE001 - keep the ETKDG geometry
        pass
    heavy = Chem.RemoveHs(molh)
    backbone_set = set(backbone)
    # A carbonyl O (or =N, =S) double-bonded to a main-chain atom belongs to the
    # main-chain drawing, e.g. the amide C=O of a polypeptide backbone.
    for idx in list(backbone_set):
        for bond in heavy.GetAtomWithIdx(idx).GetBonds():
            other = bond.GetOtherAtom(heavy.GetAtomWithIdx(idx))
            if bond.GetBondType() == Chem.BondType.DOUBLE and other.GetDegree() == 1:
                backbone_set.add(other.GetIdx())
    colors = []
    for atom in heavy.GetAtoms():
        # Carbons carry the monomer colour; heteroatoms keep element colours so
        # O, N and S stay recognisable (the "colour carbons by chain" convention).
        if atom.GetSymbol() in HETERO_COLORS:
            color = HETERO_COLORS[atom.GetSymbol()]
        elif atom.HasProp("unit_index"):
            color = units[atom.GetIntProp("unit_index")]["color"]
        else:
            color = END_GROUP_COLOR
        colors.append(color if atom.GetIdx() in backbone_set else _tint(color, 0.35))
    return {
        "molblock": Chem.MolToMolBlock(heavy),
        "backbone": sorted(backbone_set),
        "colors": colors,
        "sequence": "-".join(units[i]["label"] for i in sequence),
        "length": len(sequence),
    }


def viewer_block(candidate_id: str, oligomer: dict | None, length: int) -> str:
    if oligomer is None:
        return (
            '<p class="overview-note">3D display oligomer not built: each repeat unit needs '
            "exactly two handles ([*:1], [*:2]) and an embeddable geometry.</p>"
        )
    payload = json.dumps(
        {"molblock": oligomer["molblock"], "backbone": oligomer["backbone"], "colors": oligomer["colors"]}
    ).replace("</", "<\\/")
    safe_id = re.sub(r"[^A-Za-z0-9_-]", "_", candidate_id)
    return (
        '<div class="viewer-wrap">'
        f'<h4>3D display {"trimer" if length == 3 else "pentamer"} '
        f'<span class="mono">{html.escape(oligomer["sequence"])}</span></h4>'
        f'<div class="mol3d" id="mol3d_{safe_id}"><span class="mol3d-fallback">3D viewer needs '
        "3Dmol.js (online). The 2D views above are complete without it.</span></div>"
        f'<script type="application/json" class="mol3d-data" data-target="mol3d_{safe_id}">{payload}</script>'
        '<p class="overview-note">Thick sticks = main chain (with its C=O); thin pale sticks = side chains; '
        "carbon colours follow the monomer cards, O red, N blue, S yellow. H-capped ETKDG/MMFF display geometry only, not the "
        "approved RDKit/xTB surrogate.</p>"
        "</div>"
    )


VIEWER_SCRIPT = """
<script src="%s"></script>
<script>
(function () {
  if (typeof $3Dmol === "undefined") { return; }
  document.querySelectorAll("script.mol3d-data").forEach(function (node) {
    var data = JSON.parse(node.textContent);
    var target = document.getElementById(node.dataset.target);
    if (!target) { return; }
    target.innerHTML = "";
    var viewer = $3Dmol.createViewer(target, {backgroundColor: "white"});
    viewer.addModel(data.molblock, "sdf");
    var colour = function (atom) { return data.colors[atom.index] || "#999999"; };
    viewer.setStyle({}, {stick: {radius: 0.09, colorfunc: colour}});
    if (data.backbone.length) {
      viewer.setStyle({index: data.backbone}, {stick: {radius: 0.32, colorfunc: colour}});
    }
    viewer.zoomTo();
    viewer.render();
  });
})();
</script>
""" % THREE_D_CDN


def has_polymer_map(row: dict[str, str]) -> bool:
    keys = {
        "polymer_notation",
        "sru_bracket_schematic",
        "repeat_unit_handles_explanation",
        "repeat_unit_display_smiles",
        "repeat_unit_caption",
        "rdkit_display_smiles",
        "backbone_start_atom",
        "backbone_end_atom",
        "backbone_connection_points",
        "backbone_direction_label",
        "backbone_path_atoms",
        "side_chain_attachment_atoms",
        "side_chain_fragment_smiles",
        "side_chain_descriptions",
        "polymer_spec_json",
        "repeat_units",
        "polymer_topology",
        "bigsmiles",
    }
    return any((row.get(key) or "").strip() for key in keys)


def candidate_card(row: dict[str, str], polymer_3d: bool = False, oligomer_length: int = 3) -> str:
    candidate_id = row.get("candidate_id") or "unknown_candidate"
    smiles = choose_smiles(row)
    decision = row.get("filter_decision") or "unreviewed"
    reason = row.get("filter_reason") or "n/a"
    target_constraint = row.get("target_constraint") or "n/a"
    design_move = row.get("design_move") or "n/a"
    rationale = row.get("rationale") or "n/a"
    is_polymer = has_polymer_map(row)
    top_mol = "" if is_polymer else f'<div class="mol">{molecule_svg(smiles)}</div>'
    spec = polymer_spec(row) if is_polymer else None
    overview = ""
    surrogate = polymer_depiction_packet(row, smiles)
    if spec is not None:
        viewer = ""
        if polymer_3d:
            viewer = viewer_block(candidate_id, build_display_oligomer(spec, oligomer_length), oligomer_length)
        overview = polymer_overview(row, spec, viewer)
        if surrogate:
            # The long-chain drawing is a checking view, not the human explanation.
            surrogate = (
                '<details class="surrogate"><summary>Finite surrogate (RDKit/xTB check view)</summary>'
                f"{surrogate}</details>"
            )

    smiles_line = (
        ""
        if spec is not None and not smiles
        else f'<p class="smiles">{html.escape(smiles or "missing_smiles")}</p>'
    )
    return (
        '<article class="card">'
        f"{top_mol}"
        '<div class="card-body">'
        f"<h2>{html.escape(candidate_id)}</h2>"
        f"{overview}"
        f"{sru_bracket_view(row, show_figure=spec is None)}"
        f"{smiles_line}"
        '<div class="badges">'
        f"{badge('filter_decision', decision)}"
        f"{badge('target_constraint', target_constraint)}"
        f"{badge('design_move', design_move)}"
        "</div>"
        f"<p><strong>Filter reason:</strong> {html.escape(reason)}</p>"
        f"<p><strong>Rationale:</strong> {html.escape(rationale)}</p>"
        f"{surrogate}"
        f"{polymer_guide(row)}"
        '<details><summary>All metadata</summary>'
        '<table class="meta-table"><tbody>'
        f"{metadata_rows(row)}"
        "</tbody></table></details>"
        "</div>"
        "</article>"
    )


def render_html(
    rows: list[dict[str, str]],
    title: str,
    polymer_3d: bool = False,
    oligomer_length: int = 3,
) -> str:
    total = len(rows)
    passed = sum(1 for row in rows if (row.get("filter_decision") or "") == "pass")
    rejected = sum(1 for row in rows if (row.get("filter_decision") or "") == "reject")
    cards = "".join(candidate_card(row, polymer_3d, oligomer_length) for row in rows)
    viewer_script = VIEWER_SCRIPT if polymer_3d and "mol3d-data" in cards else ""

    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>{html.escape(title)}</title>
  <style>
    :root {{
      --bg: #f7f7f3;
      --panel: #fffdf7;
      --ink: #1f1f1a;
      --muted: #6d6a5f;
      --line: #d9d4c7;
      --accent: #1f6f5f;
      --warn: #9f4d1f;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      font-family: "Iowan Old Style", "Palatino Linotype", serif;
      background: linear-gradient(180deg, #faf8f1 0%, var(--bg) 100%);
      color: var(--ink);
    }}
    main {{
      max-width: 1360px;
      margin: 0 auto;
      padding: 32px 20px 48px;
    }}
    header {{
      margin-bottom: 24px;
      padding: 24px;
      border: 1px solid var(--line);
      border-radius: 20px;
      background: rgba(255, 253, 247, 0.9);
    }}
    h1 {{
      margin: 0 0 12px;
      font-size: clamp(28px, 4vw, 44px);
      line-height: 1.05;
    }}
    .summary {{
      display: flex;
      gap: 10px;
      flex-wrap: wrap;
      color: var(--muted);
    }}
    .summary strong {{ color: var(--ink); }}
    .grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(340px, 1fr));
      gap: 18px;
    }}
    .card {{
      border: 1px solid var(--line);
      border-radius: 22px;
      overflow: hidden;
      background: var(--panel);
      box-shadow: 0 12px 30px rgba(0, 0, 0, 0.05);
    }}
    .mol {{
      padding: 14px;
      border-bottom: 1px solid var(--line);
      background:
        radial-gradient(circle at top left, rgba(31, 111, 95, 0.10), transparent 35%),
        linear-gradient(180deg, #fffefa 0%, #f6f1e5 100%);
      min-height: 240px;
      display: flex;
      align-items: center;
      justify-content: center;
    }}
    .mol svg {{
      width: 100%;
      height: auto;
      max-height: 220px;
    }}
    .invalid-mol {{
      color: var(--warn);
      font-weight: 700;
      letter-spacing: 0.02em;
    }}
    .card-body {{
      padding: 18px;
    }}
    .card-body h2 {{
      margin: 0 0 8px;
      font-size: 22px;
    }}
    .smiles {{
      margin: 0 0 12px;
      color: var(--muted);
      font-family: "SFMono-Regular", "Menlo", monospace;
      word-break: break-all;
    }}
    .badges {{
      display: flex;
      gap: 8px;
      flex-wrap: wrap;
      margin-bottom: 12px;
    }}
    .badge {{
      display: inline-flex;
      gap: 4px;
      padding: 6px 10px;
      border-radius: 999px;
      border: 1px solid var(--line);
      background: #f5f1e5;
      font-size: 13px;
    }}
    .polymer-overview {{
      margin: 0 0 14px;
      padding: 14px;
      border: 2px solid var(--accent);
      border-radius: 8px;
      background: #fbfdfb;
    }}
    .polymer-overview h3 {{
      margin: 0 0 10px;
      font-size: 15px;
      color: var(--accent);
    }}
    .topology-wrap {{
      overflow-x: auto;
      color: var(--ink);
    }}
    .topology-bar {{
      display: block;
      max-width: 100%;
      height: auto;
      min-height: 40px;
    }}
    .pbadges {{
      display: flex;
      flex-wrap: wrap;
      gap: 6px;
      margin: 10px 0 12px;
    }}
    .pbadge {{
      padding: 4px 10px;
      border: 1px solid var(--line);
      border-radius: 999px;
      background: #fff;
      font-size: 13px;
      word-break: break-all;
    }}
    .pbadge b {{
      margin-right: 4px;
      color: var(--muted);
      font-weight: 700;
    }}
    .mono, .pbadge.mono {{
      font-family: "SFMono-Regular", "Menlo", monospace;
    }}
    .unit-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(200px, 1fr));
      gap: 10px;
    }}
    .unit-card {{
      margin: 0;
      padding: 8px;
      border: 3px solid var(--unit);
      border-radius: 8px;
      background: #fff;
    }}
    .unit-card.wide {{
      grid-column: 1 / -1;
    }}
    .unit-card figcaption {{
      display: flex;
      align-items: center;
      gap: 6px;
      font-weight: 700;
      font-size: 14px;
    }}
    .unit-chip {{
      width: 12px;
      height: 12px;
      border-radius: 3px;
      background: var(--unit);
      flex: 0 0 auto;
    }}
    .unit-role {{
      margin-left: auto;
      color: var(--muted);
      font-weight: 400;
      font-size: 12px;
    }}
    .unit-card svg {{
      width: 100%;
      height: auto;
    }}
    .unit-card .smiles {{
      margin: 4px 0 0;
      font-size: 11px;
    }}
    .overview-note {{
      margin: 8px 0 0;
      color: var(--muted);
      font-size: 12px;
    }}
    .spec-warning {{
      color: var(--warn);
      font-weight: 700;
    }}
    .viewer-wrap h4 {{
      margin: 12px 0 6px;
      font-size: 14px;
    }}
    .mol3d {{
      position: relative;
      width: 100%;
      height: 320px;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: #fff;
    }}
    .mol3d-fallback {{
      display: block;
      padding: 12px;
      color: var(--muted);
      font-size: 13px;
    }}
    details.surrogate > summary {{
      margin: 10px 0 0;
    }}
    .sru-view {{
      margin: 0 0 14px;
      padding: 14px;
      border: 2px solid var(--accent);
      border-radius: 8px;
      background: #f1faf6;
    }}
    .sru-view h3 {{
      margin: 0 0 8px;
      font-size: 15px;
      color: var(--accent);
    }}
    .sru-schematic {{
      font-family: "SFMono-Regular", "Menlo", monospace;
      font-size: 18px;
      font-weight: 800;
      line-height: 1.5;
      word-break: break-word;
      color: var(--ink);
    }}
    .repeat-unit-figure {{
      margin: 0;
      text-align: center;
      background: #fff;
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 12px;
    }}
    .repeat-unit-figure svg {{
      width: 100%;
      max-width: 760px;
      height: auto;
    }}
    .repeat-unit-figure figcaption {{
      margin-top: 8px;
      white-space: pre-wrap;
      font-family: "SFMono-Regular", "Menlo", monospace;
      font-size: 13px;
      line-height: 1.35;
      color: var(--ink);
    }}
    .sru-side {{
      margin: 8px 0 0;
      color: var(--muted);
    }}
    .handles-explanation {{
      margin: 10px 0 0;
      padding: 10px;
      border: 1px solid var(--line);
      border-radius: 6px;
      background: #fffef8;
      white-space: pre-wrap;
      font-family: "SFMono-Regular", "Menlo", monospace;
      font-size: 14px;
      line-height: 1.45;
    }}
    .polymer-packet {{
      margin: 14px 0;
      padding: 12px;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: #fffaf0;
    }}
    .polymer-packet h3 {{
      margin: 0 0 10px;
      font-size: 15px;
      color: var(--accent);
    }}
    .backbone-direction {{
      margin: 10px 0 14px;
      padding: 12px;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: #f4faf5;
    }}
    .backbone-direction h4 {{
      margin: 0 0 10px;
      font-size: 14px;
      color: var(--accent);
    }}
    .chain-track {{
      display: flex;
      align-items: stretch;
      gap: 8px;
      overflow-x: auto;
      padding-bottom: 4px;
    }}
    .chain-node {{
      min-width: 96px;
      max-width: 220px;
      padding: 8px 10px;
      border: 2px solid #8bb8a8;
      border-radius: 8px;
      background: #ffffff;
      font-size: 13px;
      line-height: 1.25;
      word-break: break-word;
    }}
    .chain-node strong {{
      display: block;
      margin-bottom: 4px;
      font-size: 12px;
      letter-spacing: 0.06em;
    }}
    .chain-start {{
      border-color: #c71f2d;
      background: #fff1f1;
    }}
    .chain-end {{
      border-color: #245fd4;
      background: #eef4ff;
    }}
    .chain-arrow {{
      display: inline-flex;
      align-items: center;
      color: var(--accent);
      font-weight: 800;
      font-size: 20px;
      flex: 0 0 auto;
    }}
    .side-callouts {{
      margin: 10px 0 0;
      padding-left: 20px;
      color: var(--muted);
      font-size: 14px;
    }}
    .side-callouts code {{
      font-family: "SFMono-Regular", "Menlo", monospace;
      color: var(--ink);
    }}
    .packet-grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(180px, 1fr));
      gap: 12px;
    }}
    .packet-grid h4,
    .side-fragment h4 {{
      margin: 0 0 6px;
      font-size: 13px;
      color: var(--muted);
    }}
    .packet-grid svg,
    .side-fragment svg {{
      max-width: 100%;
      height: auto;
      background: #fffef8;
      border: 1px solid var(--line);
      border-radius: 6px;
    }}
    .side-fragment {{
      margin-bottom: 8px;
    }}
    .legend {{
      display: flex;
      flex-wrap: wrap;
      gap: 8px;
      margin: 8px 0 0;
      font-size: 13px;
    }}
    .legend span::before {{
      content: "";
      display: inline-block;
      width: 10px;
      height: 10px;
      margin-right: 5px;
      border-radius: 50%;
    }}
    .legend-backbone::before {{ background: #1f6f5f; }}
    .legend-side::before {{ background: #d1752e; }}
    .legend-connection::before {{ background: #c71f2d; }}
    .polymer-guide {{
      margin: 14px 0;
      padding: 12px;
      border: 1px solid var(--line);
      border-radius: 8px;
      background: #fbf7ed;
    }}
    .polymer-guide h3 {{
      margin: 0 0 8px;
      font-size: 15px;
      color: var(--accent);
    }}
    .polymer-guide dl {{
      display: grid;
      grid-template-columns: minmax(100px, 34%) 1fr;
      gap: 6px 10px;
      margin: 0;
      font-size: 14px;
    }}
    .polymer-guide dt {{
      color: var(--muted);
      font-weight: 700;
    }}
    .polymer-guide dd {{
      margin: 0;
      word-break: break-word;
      font-family: "SFMono-Regular", "Menlo", monospace;
    }}
    p {{
      margin: 0 0 10px;
      line-height: 1.45;
    }}
    details {{
      margin-top: 12px;
    }}
    summary {{
      cursor: pointer;
      color: var(--accent);
      font-weight: 700;
    }}
    .meta-table {{
      width: 100%;
      border-collapse: collapse;
      margin-top: 12px;
      font-size: 14px;
    }}
    .meta-table th,
    .meta-table td {{
      text-align: left;
      vertical-align: top;
      padding: 8px 10px;
      border-top: 1px solid var(--line);
    }}
    .meta-table th {{
      width: 36%;
      color: var(--muted);
      font-weight: 600;
    }}
  </style>
</head>
<body>
  <main>
    <header>
      <h1>{html.escape(title)}</h1>
      <div class="summary">
        <span><strong>Total:</strong> {total}</span>
        <span><strong>Pass:</strong> {passed}</span>
        <span><strong>Reject:</strong> {rejected}</span>
      </div>
    </header>
    <section class="grid">
      {cards}
    </section>
  </main>
  {viewer_script}
</body>
</html>
"""


def main() -> int:
    args = parse_args()
    input_path = Path(args.input_csv)
    output_path = Path(args.output_html)

    rows = read_rows(input_path)
    if args.limit is not None:
        rows = rows[: args.limit]

    if not rows:
        raise SystemExit(f"No rows found in {input_path}")

    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(
        render_html(rows, args.title, polymer_3d=args.polymer_3d, oligomer_length=args.oligomer_length),
        encoding="utf-8",
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
