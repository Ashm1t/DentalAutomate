"""Input/output data contracts for the engine.

The Chart shape is deliberately identical to the synthetic-data schema and to
the eventual production PMS-export shape (design doc 4.1). Keeping it stable is
what lets real claims be swapped in later without touching the engine.
"""

from __future__ import annotations

from typing import List, Optional

from pydantic import BaseModel, Field


class Chart(BaseModel):
    """A dental procedure record - the engine's only input."""

    patient_ref: str = Field(..., description="Opaque id, never PHI (e.g. MRFD-0001)")
    tooth: str = Field(..., description="Universal numbering, e.g. '14'")
    condition: str = Field(..., description="Clinical condition, e.g. 'recurrent caries, mesial'")
    procedure: str = Field(..., description="Planned procedure, e.g. 'crown'")
    radiographic_evidence: bool = False
    prior_treatment: Optional[str] = None
    attachments_present: List[str] = Field(default_factory=list)

    # Optional context fields present in synthetic/real records but not required
    # by the engine. Ignored by code selection; carried through for traceability.
    provider: Optional[str] = None
    payer: Optional[str] = None


class Flag(BaseModel):
    """A single completeness / likely-denial signal (the honesty layer, 4.5)."""

    severity: str = Field(..., description="'likely_denial' | 'warning' | 'human_review'")
    element: str = Field(..., description="What is missing or wrong")
    message: str


class Claim(BaseModel):
    """A payer-ready claim - the engine's output."""

    patient_ref: str
    codes: List[str] = Field(default_factory=list)
    code_descriptions: List[str] = Field(default_factory=list)
    narrative: str = ""
    required_attachments: List[str] = Field(default_factory=list)
    missing_attachments: List[str] = Field(default_factory=list)
    flags: List[Flag] = Field(default_factory=list)

    # Engine bookkeeping (not part of the payer submission itself).
    completeness_ok: bool = True
    likely_denial: bool = False
    needs_human_review: bool = False
    llm_calls: int = 0
    cache_hit: bool = False
    signature: str = ""
