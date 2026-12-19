"""
Fast amulet anoint optimizer using the live/headless PoB bridge.

Swaps ``Allocates <Notable>`` onto the equipped Amulet one notable at a time,
measures CombinedDPS and TotalEHP via SkillMeasurer (using the single-RPC
``load_and_measure`` fast path when supported), and restores the original build.
"""

from __future__ import annotations

import json
import logging
import re
import time
import xml.etree.ElementTree as ET
from pathlib import Path
from typing import Any, Dict, List, Optional, Sequence, Set

try:
    from ..pob.attribution import BuildLoadTimeout, restore_build
    from .gear_upgrade import GearSearchError, SkillMeasurer, with_item
except ImportError:  # pragma: no cover - direct execution fallback
    from src.pob.attribution import BuildLoadTimeout, restore_build  # type: ignore
    from src.optimizer.gear_upgrade import (  # type: ignore
        GearSearchError,
        SkillMeasurer,
        with_item,
    )

logger = logging.getLogger(__name__)

_ALLOCATES_RE = re.compile(r"^\s*(?:\{[^}]*\})*\s*Allocates\s+.+$", re.IGNORECASE)
_REPO_ROOT = Path(__file__).resolve().parents[2]


def _default_tree_json() -> Path:
    return _REPO_ROOT / "data" / "game" / "passive_tree" / "tree.json"


def load_anointable_notables(
    tree_path: Optional[Path] = None,
    *,
    allocated_ids: Optional[Set[int]] = None,
    names_filter: Optional[Sequence[str]] = None,
    keywords: Optional[Sequence[str]] = None,
) -> List[Dict[str, Any]]:
    """Load non-ascendancy notables from canonical ``tree.json``."""
    path = tree_path or _default_tree_json()
    if not path.is_file():
        raise GearSearchError(f"Passive tree data not found: {path}")
    data = json.loads(path.read_text(encoding="utf-8"))
    nodes = data.get("nodes") or {}
    allocated = allocated_ids or set()
    wanted = {n.strip().lower() for n in names_filter} if names_filter else None
    kw = [k.strip().lower() for k in keywords if k.strip()] if keywords else None

    seen_names: Set[str] = set()
    result: List[Dict[str, Any]] = []
    for node in nodes.values():
        if not node.get("is_notable"):
            continue
        if node.get("ascendancy") or node.get("ascendancy_unused"):
            continue
        if not node.get("in_tree_graph", True):
            continue
        name = (node.get("name") or "").strip()
        if not name or name.lower() in seen_names:
            continue
        nid = node.get("node_id")
        if nid is not None and int(nid) in allocated:
            continue
        if wanted is not None and name.lower() not in wanted:
            continue
        stats = [str(s) for s in (node.get("stats") or [])]
        if kw is not None:
            haystack = (name + " " + " ".join(stats)).lower()
            if not any(k in haystack for k in kw):
                continue
        seen_names.add(name.lower())
        result.append({"node_id": nid, "name": name, "stats": stats})

    result.sort(key=lambda r: r["name"])
    return result


def _extract_allocated_ids(xml_text: str) -> Set[int]:
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return set()
    tree_el = root.find("Tree")
    if tree_el is None:
        return set()
    active = tree_el.get("activeSpec") or "1"
    specs = tree_el.findall("Spec")
    if not specs:
        return set()
    idx = max(0, min(int(active) - 1, len(specs) - 1)) if active.isdigit() else 0
    raw = specs[idx].get("nodes") or ""
    return {int(x) for x in raw.split(",") if x.strip().isdigit()}


def _extract_slot_item_text(xml_text: str, slot: str = "Amulet") -> Optional[str]:
    root = ET.fromstring(xml_text)
    items_el = root.find("Items")
    if items_el is None:
        return None
    item_id = None
    active_set = items_el.get("activeItemSet") or "1"
    for iset in items_el.findall("ItemSet"):
        if iset.get("id") == active_set or active_set == "1":
            for s in iset.findall("Slot"):
                if s.get("name") == slot:
                    item_id = s.get("itemId")
                    break
            if item_id:
                break
    if not item_id or item_id == "0":
        return None
    for item in items_el.findall("Item"):
        if item.get("id") == item_id:
            return (item.text or "").strip()
    return None


def with_anoint(item_text: str, notable_name: str) -> str:
    """Return ``item_text`` with any existing ``Allocates`` line replaced by ``notable_name``."""
    lines = [ln for ln in item_text.strip().splitlines() if not _ALLOCATES_RE.match(ln)]
    insert_at = len(lines)
    for i, ln in enumerate(lines):
        if ln.strip().startswith("Implicits:"):
            insert_at = i + 1
            break
    lines.insert(insert_at, f"{{enchant}}Allocates {notable_name}")
    # Update Implicits count header if present
    for i, ln in enumerate(lines):
        if ln.strip().startswith("Implicits:"):
            old_count = int(ln.split(":", 1)[1].strip() or "0")
            lines[i] = f"Implicits: {old_count + 1 if not any(_ALLOCATES_RE.match(x) for x in item_text.splitlines()) else old_count}"
            break
    return "\n".join(lines)


def find_best_anoint(
    client: Any,
    *,
    xml_text: Optional[str] = None,
    names: Optional[Sequence[str]] = None,
    keywords: Optional[Sequence[str]] = None,
    limit: int = 40,
    top_n: int = 10,
    restore: bool = True,
    load_timeout: float = 45.0,
    time_budget_s: Optional[float] = 150.0,
    measurer: Optional[SkillMeasurer] = None,
    tree_path: Optional[Path] = None,
) -> Dict[str, Any]:
    """Measure amulet anoint candidates on a live/headless PoB bridge."""
    started = time.monotonic()
    original_xml = original_name = None
    if xml_text is None or restore:
        cur = client.get_build("xml") or {}
        original_xml = cur.get("xml")
        original_name = cur.get("name")
        if xml_text is None:
            xml_text = original_xml
    if not xml_text:
        raise GearSearchError("No build XML available (open a build in PoB or pass xml_text)")

    amulet_text = _extract_slot_item_text(xml_text, "Amulet")
    if not amulet_text:
        raise GearSearchError("No equipped Amulet found in the active item set")

    allocated = _extract_allocated_ids(xml_text)
    notables = load_anointable_notables(
        tree_path=tree_path,
        allocated_ids=allocated,
        names_filter=names,
        keywords=keywords,
    )
    if limit > 0:
        notables = notables[:limit]
    if not notables:
        raise GearSearchError("No matching unallocated notables found for anoint search")

    m = measurer or SkillMeasurer(client, load_timeout=load_timeout)
    report: Dict[str, Any] = {}
    timed_out = False
    try:
        first_out = m.measure(xml_text)
        base_out = m.measure(xml_text)
        first_dps = first_out.get("CombinedDPS") or 0
        base_dps = base_out.get("CombinedDPS") or 0
        base_ehp = base_out.get("TotalEHP") or 0
        noise_floor_pct = (
            round(abs(base_dps - first_dps) / max(base_dps, 1) * 100, 2)
            if first_dps and base_dps
            else 0.0
        )
        if not base_dps and not base_ehp:
            raise GearSearchError("Build shows neither DPS nor EHP in PoB")

        rows: List[Dict[str, Any]] = []
        deadline = (started + time_budget_s) if time_budget_s and time_budget_s > 0 else None
        truncated = False
        for n in notables:
            if deadline is not None and time.monotonic() >= deadline:
                truncated = True
                logger.info(
                    "find_best_anoint hit time_budget_s=%.1fs after %d/%d notables",
                    time_budget_s,
                    len(rows),
                    len(notables),
                )
                break
            swapped = with_item(xml_text, "Amulet", with_anoint(amulet_text, n["name"]))
            out = m.measure(swapped)
            dps = out.get("CombinedDPS") or 0
            ehp = out.get("TotalEHP") or 0
            rows.append(
                {
                    "name": n["name"],
                    "stats": n["stats"],
                    "dps": round(dps),
                    "ehp": round(ehp),
                    "dps_change_pct": round((dps / base_dps - 1) * 100, 2) if base_dps else 0.0,
                    "ehp_change_pct": round((ehp / base_ehp - 1) * 100, 2) if base_ehp else 0.0,
                }
            )

        by_dps = sorted(rows, key=lambda r: -(r["dps_change_pct"]))[:top_n]
        by_ehp = sorted(rows, key=lambda r: -(r["ehp_change_pct"]))[:top_n]
        report.update(
            {
                "skill": m.skill,
                "base": {"dps": round(base_dps), "ehp": round(base_ehp)},
                "noise_floor_pct": noise_floor_pct,
                "tried": len(rows),
                "total_candidates": len(notables),
                "truncated": truncated,
                "top_dps": by_dps,
                "top_ehp": by_ehp,
            }
        )
    except BuildLoadTimeout:
        timed_out = True
        raise
    finally:
        if restore:
            restore_build(client, original_xml, original_name, report, skip=timed_out)

    report["loads"] = m.loads
    report["seconds"] = round(time.monotonic() - started, 1)
    return report


def format_anoint_report(report: Dict[str, Any]) -> str:
    """Markdown summary of ``find_best_anoint()`` results."""
    base = report["base"]
    trunc = (
        f" *(stopped early at time budget: {report['tried']}/{report.get('total_candidates', report['tried'])})*"
        if report.get("truncated")
        else ""
    )
    lines = [
        f"# Amulet Anoint Search: {report.get('skill') or 'main skill'}{trunc}",
        "",
        f"Base: **{base['dps']:,} DPS** | **{(base['ehp']):,} EHP** | "
        f"Tried: {report['tried']} | Loads: {report['loads']} | Time: {report['seconds']}s",
    ]
    noise = report.get("noise_floor_pct") or 0.0
    if noise >= 1.0:
        lines.append(
            f"\n> **Warning:** PoB reload variance on this build is **±{noise:.1f}% DPS** "
            "(identical XML gave different DPS on consecutive loads). Treat DPS Δ within this range as noise."
        )
    lines += [
        "",
        "## Top DPS",
        "| Notable | DPS | DPS Δ | EHP Δ | Stats |",
        "|---|---:|---:|---:|---|",
    ]
    for r in report.get("top_dps", []):
        st = "; ".join(r["stats"])[:120]
        lines.append(
            f"| **{r['name']}** | {r['dps']:,} | {r['dps_change_pct']:+.2f}% | "
            f"{r['ehp_change_pct']:+.2f}% | {st} |"
        )
    lines += [
        "",
        "## Top EHP",
        "| Notable | EHP | EHP Δ | DPS Δ | Stats |",
        "|---|---:|---:|---:|---|",
    ]
    for r in report.get("top_ehp", []):
        st = "; ".join(r["stats"])[:120]
        lines.append(
            f"| **{r['name']}** | {r['ehp']:,} | {r['ehp_change_pct']:+.2f}% | "
            f"{r['dps_change_pct']:+.2f}% | {st} |"
        )
    return "\n".join(lines)
