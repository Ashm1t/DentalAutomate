"""Attachment-requirement rules (design doc 4.4).

Pure deterministic lookup keyed by CDT code. No model is involved. The required
set comes from the CDT lookup itself (each code carries its requirements), so
the table grows simply by editing data/cdt_codes.json.
"""

from __future__ import annotations

from typing import List, Tuple

from .cdt import CDTLookup


def required_attachments(codes: List[str], lookup: CDTLookup) -> List[str]:
    """Union of attachments required by the given codes, order-stable."""
    seen: List[str] = []
    for code in codes:
        entry = lookup.get(code)
        if not entry:
            continue
        for att in entry.required_attachments:
            if att not in seen:
                seen.append(att)
    return seen


def evaluate(
    codes: List[str], attachments_present: List[str], lookup: CDTLookup
) -> Tuple[List[str], List[str]]:
    """Return (required, missing) attachment lists."""
    required = required_attachments(codes, lookup)
    present = set(attachments_present or [])
    missing = [a for a in required if a not in present]
    return required, missing
