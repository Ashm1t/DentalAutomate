"""Completeness / likely-denial check - the honesty layer (design doc 4.5).

Deterministic. Inspects the assembled claim and reports gaps instead of hiding
them: a required narrative element left empty, or a required attachment the
chart did not supply. This is what makes the tool trustworthy rather than
confidently wrong.
"""

from __future__ import annotations

from typing import Dict, List

from . import narrative
from .cdt import CDTLookup
from .schemas import Flag


def check(
    codes: List[str],
    slots: Dict[str, str],
    missing_attachments: List[str],
    lookup: CDTLookup,
) -> List[Flag]:
    flags: List[Flag] = []

    # 1. Required attachments the chart did not provide -> likely denial.
    for att in missing_attachments:
        flags.append(
            Flag(
                severity="likely_denial",
                element=att,
                message=(
                    f"This code requires '{att}' and none was supplied "
                    "- likely denial."
                ),
            )
        )

    # 2. Required narrative slots left empty -> likely denial.
    required_slots: List[str] = []
    for code in codes:
        entry = lookup.get(code)
        if entry:
            for slot in entry.narrative_requirements:
                if slot not in required_slots:
                    required_slots.append(slot)

    for slot in narrative.missing_required_slots(slots, required_slots):
        flags.append(
            Flag(
                severity="likely_denial",
                element=slot,
                message=(
                    f"Required narrative element '{slot}' is missing "
                    "- likely denial."
                ),
            )
        )

    return flags
