"""The engine orchestrator: chart in, claim out (design doc 3 & 5).

Enforces the call budget:
  * cache hit               -> 0 LLM calls (reuse)
  * cache miss              -> exactly 1 structured LLM call
  * validation failure      -> 0 extra calls; flag for human review

Everything after the single call - code validation, attachment rules,
completeness - is deterministic.
"""

from __future__ import annotations

from typing import Optional

from . import attachments, completeness, narrative
from .cache import ClaimCache, signature
from .cdt import CDTLookup, default_lookup
from .llm import Provider, get_provider
from .schemas import Chart, Claim, Flag


class ClaimEngine:
    def __init__(
        self,
        lookup: Optional[CDTLookup] = None,
        provider: Optional[Provider] = None,
        cache: Optional[ClaimCache] = None,
        use_cache: bool = True,
    ):
        self.lookup = lookup or default_lookup()
        self.provider = provider or get_provider("auto")
        self.cache = cache or ClaimCache()
        self.use_cache = use_cache

    def generate(self, chart: Chart) -> Claim:
        sig = signature(chart)

        # --- cache check (0 LLM calls on hit) ---
        if self.use_cache:
            cached = self.cache.get(sig)
            if cached is not None:
                hit = cached.model_copy(deep=True)
                hit.patient_ref = chart.patient_ref
                hit.cache_hit = True
                hit.llm_calls = 0
                hit.signature = sig
                return hit

        # --- the single structured call ---
        candidates = self.lookup.candidates_for(chart.procedure)
        proposal = self.provider.propose(chart, candidates)

        # --- deterministic layer (no model from here on) ---
        valid_codes = [c for c in proposal.codes if self.lookup.exists(c)]
        invalid_codes = [c for c in proposal.codes if not self.lookup.exists(c)]

        flags: list[Flag] = []
        needs_review = False

        # Hallucinated / invalid code -> human review, never a second call.
        for bad in invalid_codes:
            needs_review = True
            flags.append(
                Flag(
                    severity="human_review",
                    element=bad,
                    message=f"Proposed code '{bad}' is not in the CDT list; sent for human review.",
                )
            )
        if not valid_codes:
            needs_review = True
            flags.append(
                Flag(
                    severity="human_review",
                    element="codes",
                    message="No valid CDT code could be selected; sent for human review.",
                )
            )

        required_atts, missing_atts = attachments.evaluate(
            valid_codes, chart.attachments_present, self.lookup
        )

        flags.extend(
            completeness.check(
                valid_codes, proposal.narrative_slots, missing_atts, self.lookup
            )
        )

        likely_denial = any(f.severity == "likely_denial" for f in flags)

        claim = Claim(
            patient_ref=chart.patient_ref,
            codes=valid_codes,
            code_descriptions=[
                self.lookup.get(c).description for c in valid_codes if self.lookup.get(c)
            ],
            narrative=narrative.render(proposal.narrative_slots),
            required_attachments=required_atts,
            missing_attachments=missing_atts,
            flags=flags,
            completeness_ok=not likely_denial and not needs_review,
            likely_denial=likely_denial,
            needs_human_review=needs_review,
            llm_calls=1,
            cache_hit=False,
            signature=sig,
        )

        # Only cache clean, reusable claims - never cache a flagged/review claim,
        # so the cache can never serve a wrong-but-plausible result.
        if self.use_cache and claim.completeness_ok:
            self.cache.put(sig, claim)

        return claim
