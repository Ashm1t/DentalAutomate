"""The single structured LLM call (design doc 2.1, 4.2, 4.3, 5).

All judgment-based work - reading the chart, choosing among candidate codes,
filling the narrative slots - collapses into ONE call that returns codes,
narrative slots, and self-reported flags together. Nothing after this call
touches the model.

The call is hidden behind the `Provider` interface so that, per design doc 9,
"the engine architecture does not change - only what sits behind the single
call." Two providers ship:

  * StubProvider     - deterministic, no network, no key. Default. Lets the
                       whole pipeline run and be tested offline, which is
                       exactly what synthetic data is for.
  * AnthropicProvider - real hosted-model adapter (used only if the `anthropic`
                       package and an API key are present).

Both return the same `Proposal`.
"""

from __future__ import annotations

import json
import os
from typing import Dict, List, Protocol

from pydantic import BaseModel

from .cdt import CDTCode
from .schemas import Chart


class Proposal(BaseModel):
    """The structured result of the single call."""

    codes: List[str]
    narrative_slots: Dict[str, str]
    self_reported_flags: List[str] = []


class Provider(Protocol):
    def propose(self, chart: Chart, candidates: List[CDTCode]) -> Proposal:
        ...


# --------------------------------------------------------------------------- #
# Deterministic stub                                                          #
# --------------------------------------------------------------------------- #
class StubProvider:
    """Mimics the structured call without a model.

    Selects the best-matching candidate by keyword overlap with the procedure,
    and fills narrative slots straight from the chart. It deliberately does NOT
    fabricate missing evidence - if the chart lacks radiographic evidence the
    slot is left empty so the deterministic completeness layer can flag it.
    """

    name = "stub"

    def propose(self, chart: Chart, candidates: List[CDTCode]) -> Proposal:
        code = self._pick_code(chart, candidates)
        slots = self._fill_slots(chart)
        return Proposal(codes=[code], narrative_slots=slots, self_reported_flags=[])

    @staticmethod
    def _pick_code(chart: Chart, candidates: List[CDTCode]) -> str:
        proc = (chart.procedure or "").lower()
        best, best_score = candidates[0], -1
        for c in candidates:
            score = sum(1 for kw in c.procedure_keywords if kw in proc or proc in kw)
            if score > best_score:
                best, best_score = c, score
        return best.code

    @staticmethod
    def _fill_slots(chart: Chart) -> Dict[str, str]:
        slots: Dict[str, str] = {
            "tooth": chart.tooth,
            "condition": chart.condition,
            "medical_necessity": (
                f"{chart.procedure} is required to restore form and function "
                f"of tooth {chart.tooth} given {chart.condition}."
            ),
        }
        if chart.radiographic_evidence:
            slots["radiographic_evidence"] = (
                "preoperative radiograph confirms the diagnosis"
            )
        if chart.prior_treatment:
            slots["prior_treatment"] = chart.prior_treatment
        return slots


# --------------------------------------------------------------------------- #
# Real hosted-model adapter (optional)                                        #
# --------------------------------------------------------------------------- #
_SYSTEM = (
    "You are a dental insurance claim assistant. You will be given a procedure "
    "chart and a closed list of valid CDT codes. Select the single most "
    "appropriate code FROM THE PROVIDED LIST ONLY - never invent a code. Then "
    "fill the narrative slots from the chart. Do not fabricate evidence: if the "
    "chart does not state radiographic evidence or prior treatment, leave that "
    "slot empty. Respond by calling the provided tool."
)

_TOOL = {
    "name": "emit_claim",
    "description": "Return the selected CDT code(s), narrative slots, and any flags.",
    "input_schema": {
        "type": "object",
        "properties": {
            "codes": {"type": "array", "items": {"type": "string"}},
            "narrative_slots": {
                "type": "object",
                "properties": {
                    "tooth": {"type": "string"},
                    "condition": {"type": "string"},
                    "radiographic_evidence": {"type": "string"},
                    "medical_necessity": {"type": "string"},
                    "prior_treatment": {"type": "string"},
                },
            },
            "self_reported_flags": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["codes", "narrative_slots"],
    },
}


class AnthropicProvider:
    """Single structured call against a hosted Claude model.

    Used only when explicitly selected and `anthropic` + a key are available.
    Swapping this for a self-hosted small model (design doc 9) means writing one
    more Provider - the engine does not change.
    """

    name = "anthropic"

    def __init__(self, model: str = "claude-sonnet-4-6"):
        import anthropic  # imported lazily so the package stays optional

        self._client = anthropic.Anthropic()
        self._model = model

    def propose(self, chart: Chart, candidates: List[CDTCode]) -> Proposal:
        candidate_lines = "\n".join(
            f"- {c.code}: {c.description}" for c in candidates
        )
        user = (
            f"Chart:\n{chart.model_dump_json(indent=2)}\n\n"
            f"Valid CDT codes to choose from:\n{candidate_lines}"
        )
        msg = self._client.messages.create(
            model=self._model,
            max_tokens=1024,
            system=_SYSTEM,
            tools=[_TOOL],
            tool_choice={"type": "tool", "name": "emit_claim"},
            messages=[{"role": "user", "content": user}],
        )
        for block in msg.content:
            if getattr(block, "type", None) == "tool_use":
                data = block.input
                return Proposal(
                    codes=list(data.get("codes", [])),
                    narrative_slots=dict(data.get("narrative_slots", {})),
                    self_reported_flags=list(data.get("self_reported_flags", [])),
                )
        raise RuntimeError("model returned no tool_use block")


# --------------------------------------------------------------------------- #
# Selection                                                                   #
# --------------------------------------------------------------------------- #
def get_provider(name: str = "auto") -> Provider:
    """Return a provider.

    'auto' uses Anthropic when a key + package are present, else the stub.
    'stub'/'anthropic' force a specific provider.
    """
    if name == "stub":
        return StubProvider()
    if name == "anthropic":
        return AnthropicProvider()

    # auto
    if os.environ.get("ANTHROPIC_API_KEY"):
        try:
            return AnthropicProvider()
        except Exception:
            return StubProvider()
    return StubProvider()
