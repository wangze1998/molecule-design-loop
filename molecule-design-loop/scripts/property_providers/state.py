"""Read the parts of DESIGN_LOOP_STATE.json that gate property requests.

``invalidated_proxies[]`` lists computational proxies an experiment falsified.
A proxy whose status is ``frozen`` must not produce a value at all; one that is
``demoted`` may, but the value is marked so Step 11 cannot treat it as full
strength; ``reinstated`` lifts the restriction.

Why the check lives here and runs on every request, outside the cache
-------------------------------------------------------------------
A value cached in round 1, before the experiment that froze its proxy, is still
in the cache in round 3. If "not frozen" were decided once and stored with the
value, a cache hit would carry the round-1 verdict past the round-3 freeze.
So the freeze is looked up against the current state file every time a
property is requested, before the cache is consulted.

Matching is exact, never by substring: ``proxy_name`` matches a property name
(``dipole``), a provider (``xtb``), a method (``GFN2-xTB/opt-normal``) or a
provider-qualified property (``xtb:dipole`` or ``xtb_dipole``). A substring rule
would let a frozen ``gap`` also block ``homo_lumo_gap`` from an unrelated
provider, and nobody would see why.
"""

from __future__ import annotations

import json
from pathlib import Path

GATING_STATUSES = ("frozen", "demoted")


def load_proxies(state_path: str | None) -> list[dict]:
    """Every invalidated_proxies entry that still gates (frozen or demoted)."""
    if not state_path:
        return []
    path = Path(state_path)
    if not path.is_file():
        raise SystemExit(f"state file not found: {state_path}")
    data = json.loads(path.read_text("utf-8"))
    out = []
    for entry in data.get("invalidated_proxies") or []:
        status = (entry.get("status") or "").strip()
        if status in GATING_STATUSES and (entry.get("proxy_name") or "").strip():
            out.append(entry)
    return out


def names_for(provider: str, method: str, prop: str) -> set[str]:
    return {prop, provider, method, f"{provider}:{prop}", f"{provider}_{prop}"}


def gate(proxies: list[dict], provider: str, method: str, prop: str) -> dict | None:
    """The gating entry for this request, frozen before demoted, or None."""
    names = names_for(provider, method, prop)
    hits = [p for p in proxies if p["proxy_name"].strip() in names]
    if not hits:
        return None
    hits.sort(key=lambda p: GATING_STATUSES.index(p["status"].strip()))
    return hits[0]
