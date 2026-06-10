"""Evaluation harness - the primary deliverable (design doc 6).

Runs the engine over historical chart inputs and scores its output against the
known submission + outcome. Works identically on synthetic data (smoke test)
and on real de-identified claims (the only thing that validates approval rate).

IMPORTANT: any approval-style metric computed over synthetic data proves only
that the pipeline runs - never a real approval rate (synthetic guide section 7).
"""

from __future__ import annotations

import json
from dataclasses import dataclass, field
from typing import Dict, List, Optional

from .engine import ClaimEngine
from .schemas import Chart


@dataclass
class EvalResult:
    total: int = 0
    source: str = "unknown"

    # Code match rate
    code_matches: int = 0
    code_comparable: int = 0

    # Approval-alignment (historically approved -> engine emits an approvable claim)
    approved_total: int = 0
    approval_aligned: int = 0

    # Denial-repair / detection (historically denied -> engine flags likely denial)
    denied_total: int = 0
    denial_flagged: int = 0

    # Flag precision (engine flagged likely_denial -> historically denied)
    flagged_total: int = 0
    flagged_and_denied: int = 0

    # Cache + cost
    cache_hits: int = 0
    llm_calls: int = 0
    human_review: int = 0

    per_procedure: Dict[str, Dict[str, int]] = field(default_factory=dict)

    def _rate(self, num: int, den: int) -> Optional[float]:
        return round(num / den, 4) if den else None

    def summary(self) -> Dict[str, object]:
        return {
            "source": self.source,
            "synthetic_warning": (
                "Outcomes are INVENTED. No approval-rate number here means "
                "anything until real de-identified claims replace this set."
                if self.source == "synthetic"
                else None
            ),
            "total_claims": self.total,
            "code_match_rate": self._rate(self.code_matches, self.code_comparable),
            "approval_alignment": self._rate(self.approval_aligned, self.approved_total),
            "denial_detection_rate": self._rate(self.denial_flagged, self.denied_total),
            "flag_precision": self._rate(self.flagged_and_denied, self.flagged_total),
            "cache_hit_rate": self._rate(self.cache_hits, self.total),
            "total_llm_calls": self.llm_calls,
            "avg_llm_calls_per_claim": self._rate(self.llm_calls, self.total),
            "human_review_count": self.human_review,
            "per_procedure": self.per_procedure,
        }


def load_claims(path: str) -> List[dict]:
    with open(path, "r", encoding="utf-8") as f:
        return json.load(f)


def _chart_from_record(rec: dict) -> Chart:
    """Build the engine input from a historical record, dropping the answer
    fields (submitted code, outcome, denial reason) the engine must not see."""
    return Chart(
        patient_ref=rec["patient_ref"],
        tooth=rec["tooth"],
        condition=rec["condition"],
        procedure=rec["procedure"],
        radiographic_evidence=rec.get("radiographic_evidence", False),
        prior_treatment=rec.get("prior_treatment"),
        attachments_present=rec.get("attachments_present", []),
        provider=rec.get("provider"),
        payer=rec.get("payer"),
    )


def run(records: List[dict], engine: Optional[ClaimEngine] = None) -> EvalResult:
    engine = engine or ClaimEngine()
    res = EvalResult(total=len(records))

    # Detect source label (synthetic data should carry source="synthetic").
    sources = {r.get("source") for r in records if r.get("source")}
    if sources == {"synthetic"}:
        res.source = "synthetic"
    elif sources:
        res.source = ",".join(sorted(s for s in sources if s))

    for rec in records:
        chart = _chart_from_record(rec)
        claim = engine.generate(chart)

        proc = rec.get("procedure", "unknown")
        pp = res.per_procedure.setdefault(
            proc, {"total": 0, "code_match": 0, "denied": 0, "denial_flagged": 0}
        )
        pp["total"] += 1

        res.llm_calls += claim.llm_calls
        if claim.cache_hit:
            res.cache_hits += 1
        if claim.needs_human_review:
            res.human_review += 1

        # --- code match ---
        submitted = rec.get("cdt_code_submitted")
        if submitted:
            res.code_comparable += 1
            if submitted in claim.codes:
                res.code_matches += 1
                pp["code_match"] += 1

        outcome = rec.get("outcome")
        if outcome == "approved":
            res.approved_total += 1
            # Approvable = engine produced a clean, no-likely-denial claim.
            if claim.completeness_ok:
                res.approval_aligned += 1
        elif outcome == "denied":
            res.denied_total += 1
            pp["denied"] += 1
            if claim.likely_denial:
                res.denial_flagged += 1
                pp["denial_flagged"] += 1

        # --- flag precision ---
        if claim.likely_denial:
            res.flagged_total += 1
            if outcome == "denied":
                res.flagged_and_denied += 1

    return res
