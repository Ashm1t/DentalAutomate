"""Narrative generation - skeleton with slots (design doc 4.3).

The model does not write free-form prose. It supplies values for a fixed set of
slots; this module renders them into a boring, complete, formulaic narrative -
the kind payers approve. Rendering is deterministic so the same slots always
produce the same text.
"""

from __future__ import annotations

from typing import Dict, List

# Canonical slot order. Which slots a given claim *must* fill is driven by the
# CDT code's narrative_requirements, not by this list.
SLOT_ORDER = [
    "tooth",
    "condition",
    "radiographic_evidence",
    "medical_necessity",
    "prior_treatment",
]

_SENTENCE = {
    "tooth": "Tooth {tooth} is the subject of this claim.",
    "condition": "Clinical examination identified {condition}.",
    "radiographic_evidence": "Radiographic evidence supporting necessity: {radiographic_evidence}.",
    "medical_necessity": "Medical necessity: {medical_necessity}.",
    "prior_treatment": "Relevant prior treatment: {prior_treatment}.",
}


def render(slots: Dict[str, str]) -> str:
    """Render filled slots into the fixed narrative. Empty slots are skipped;
    the completeness layer is responsible for flagging required-but-empty slots.
    """
    lines: List[str] = []
    for slot in SLOT_ORDER:
        value = slots.get(slot)
        if value is None or str(value).strip() == "":
            continue
        lines.append(_SENTENCE[slot].format(**{slot: value}))
    return " ".join(lines)


def missing_required_slots(slots: Dict[str, str], required: List[str]) -> List[str]:
    """Required slots that were not filled (used by the completeness check)."""
    out: List[str] = []
    for slot in required:
        value = slots.get(slot)
        if value is None or str(value).strip() == "":
            out.append(slot)
    return out
