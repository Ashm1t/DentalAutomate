"""Caching layer (design doc 4.6).

Most claims are not unique. Each chart is normalized to a coarse clinical
signature (procedure + condition-category + tooth-type). On a repeat signature
the cached claim is reused and the model is skipped entirely (0 LLM calls).

The signature must be coarse enough to hit often but fine enough never to serve
a wrong-but-plausible narrative. Tuning that boundary is exactly what the eval
harness exists to test, so the normalization rules live here in one place.
"""

from __future__ import annotations

import re
from typing import Dict, Optional

from .schemas import Chart, Claim

# --- tooth-type normalization (Universal numbering 1-32) ---
_MOLARS = {1, 2, 3, 14, 15, 16, 17, 18, 19, 30, 31, 32}
_PREMOLARS = {4, 5, 12, 13, 20, 21, 28, 29}
_ANTERIOR = {6, 7, 8, 9, 10, 11, 22, 23, 24, 25, 26, 27}


def tooth_type(tooth: str) -> str:
    m = re.search(r"\d+", tooth or "")
    if not m:
        return "unknown"
    n = int(m.group())
    if n in _MOLARS:
        return "molar"
    if n in _PREMOLARS:
        return "premolar"
    if n in _ANTERIOR:
        return "anterior"
    return "unknown"


def condition_category(condition: str) -> str:
    """Coarse bucket for the condition free-text."""
    c = (condition or "").lower()
    if "caries" in c or "decay" in c or "cavity" in c:
        return "caries"
    if "fracture" in c or "cracked" in c or "broken" in c or "cusp" in c:
        return "fracture"
    if "pulp" in c or "necro" in c or "abscess" in c:
        return "pulpal"
    if "perio" in c or "periodont" in c or "calculus" in c:
        return "periodontal"
    if "non-restorable" in c or "nonrestorable" in c:
        return "non_restorable"
    return "other"


def signature(chart: Chart) -> str:
    proc = (chart.procedure or "").lower().strip()
    return f"{proc}|{condition_category(chart.condition)}|{tooth_type(chart.tooth)}"


class ClaimCache:
    """Simple in-memory signature -> Claim store. No persistence in v1."""

    def __init__(self) -> None:
        self._store: Dict[str, Claim] = {}

    def get(self, sig: str) -> Optional[Claim]:
        return self._store.get(sig)

    def put(self, sig: str, claim: Claim) -> None:
        self._store[sig] = claim

    def clear(self) -> None:
        self._store.clear()

    def __len__(self) -> int:
        return len(self._store)
