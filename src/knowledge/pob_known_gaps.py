"""
Known Path of Building (PoE2) calculation gaps for newer ascendancies/mechanics.

Surfaced as informational notes in validation and calc outputs so players do not
get misled by false-positive CRITICAL warnings (for example, Infiltrator's
Runic Ward and ascendancy-granted persistent skills).
"""

from __future__ import annotations

from typing import Dict, List, Optional

ASCENDANCY_POB_GAPS: Dict[str, List[str]] = {
    "infiltrator": [
        "Runic Ward from 'Target: Cadigan's Forge' (+1 max Ward per 5 Armour/Evasion on Body Armour) "
        "and Remnants of Kalguur globes may appear as Ward: 0 in PoB's exported stats.",
        "Ascendancy-granted persistent skills (Scapegoat, Cadigan's Masterwork, "
        "AscendancyMetaRemnantsOfKalguurPlayer) can be double-listed or over-counted in PoB's "
        "Spirit reservation; verify Spirit in-game before dropping auras.",
        "'Perfect Crime' (20% of Hit damage taken from nearest Shade's Life) and 'Stolen Sight' "
        "(30% reduced enemy Crit Chance while Blinded) are not fully reflected in PoB MaxHit/TotalEHP.",
    ],
}


def get_pob_gaps(ascendancy: Optional[str]) -> List[str]:
    """Return known PoB calculation caveat strings for ``ascendancy``."""
    if not ascendancy:
        return []
    return list(ASCENDANCY_POB_GAPS.get(ascendancy.strip().lower(), ()))


def format_pob_gaps_markdown(ascendancy: Optional[str]) -> str:
    """Format known PoB gaps as a short markdown section (empty string if none)."""
    gaps = get_pob_gaps(ascendancy)
    if not gaps:
        return ""
    lines = [f"\n> **Known PoB gaps ({ascendancy}):**"]
    for g in gaps:
        lines.append(f"> - {g}")
    return "\n".join(lines)
