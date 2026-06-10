"""End-to-end and unit tests for the claim engine.

These verify exactly what synthetic data CAN prove (guide section 7): the
pipeline runs, only valid CDT codes are emitted, completeness flags fire, and
the cache hits on repeated signatures. They prove nothing about real approval.
"""

from __future__ import annotations

import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

from app import eval_harness  # noqa: E402
from app.cache import ClaimCache, signature, tooth_type  # noqa: E402
from app.cdt import default_lookup  # noqa: E402
from app.engine import ClaimEngine  # noqa: E402
from app.llm import StubProvider  # noqa: E402
from app.schemas import Chart  # noqa: E402

DATA = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")


def make_engine() -> ClaimEngine:
    return ClaimEngine(provider=StubProvider(), cache=ClaimCache())


def test_crown_with_radiograph_is_clean():
    eng = make_engine()
    claim = eng.generate(
        Chart(
            patient_ref="T-1",
            tooth="14",
            condition="recurrent caries, mesial",
            procedure="crown",
            radiographic_evidence=True,
            prior_treatment="MOD amalgam placed 2019",
            attachments_present=["preop_radiograph"],
        )
    )
    assert claim.codes == ["D2740"]
    assert claim.completeness_ok
    assert not claim.likely_denial
    assert claim.llm_calls == 1
    assert "Tooth 14" in claim.narrative


def test_crown_missing_radiograph_is_flagged():
    eng = make_engine()
    claim = eng.generate(
        Chart(
            patient_ref="T-2",
            tooth="30",
            condition="fractured cusp",
            procedure="crown",
            radiographic_evidence=False,
            attachments_present=[],
        )
    )
    assert claim.likely_denial
    assert "preop_radiograph" in claim.missing_attachments
    assert any(f.severity == "likely_denial" for f in claim.flags)


def test_only_valid_cdt_codes_emitted():
    eng = make_engine()
    lookup = default_lookup()
    for proc in ["crown", "composite filling", "root canal", "perio scaling", "extraction"]:
        claim = eng.generate(
            Chart(
                patient_ref="T",
                tooth="19",
                condition="occlusal caries",
                procedure=proc,
                radiographic_evidence=True,
                attachments_present=["preop_radiograph", "perio_charting"],
            )
        )
        for code in claim.codes:
            assert lookup.exists(code), f"emitted non-real code {code}"


def test_invalid_code_routes_to_human_review():
    """A provider that proposes a hallucinated code must trigger review, not a
    second model call."""

    class BadProvider(StubProvider):
        def propose(self, chart, candidates):
            p = super().propose(chart, candidates)
            p.codes = ["D9999"]  # not in the lookup
            return p

    eng = ClaimEngine(provider=BadProvider(), cache=ClaimCache())
    claim = eng.generate(
        Chart(patient_ref="T-3", tooth="14", condition="caries", procedure="crown")
    )
    assert claim.needs_human_review
    assert claim.codes == []
    assert claim.llm_calls == 1  # still exactly one call


def test_cache_hit_skips_model():
    cache = ClaimCache()
    eng = ClaimEngine(provider=StubProvider(), cache=cache)
    chart = Chart(
        patient_ref="T-4",
        tooth="14",
        condition="recurrent caries, mesial",
        procedure="crown",
        radiographic_evidence=True,
        prior_treatment="amalgam",
        attachments_present=["preop_radiograph"],
    )
    first = eng.generate(chart)
    assert not first.cache_hit and first.llm_calls == 1

    # Same coarse signature (different patient, same proc/condition/tooth-type).
    chart2 = chart.model_copy(update={"patient_ref": "T-5", "tooth": "3"})
    second = eng.generate(chart2)
    assert second.cache_hit
    assert second.llm_calls == 0
    assert second.patient_ref == "T-5"  # patient_ref is re-stamped


def test_flagged_claims_are_not_cached():
    cache = ClaimCache()
    eng = ClaimEngine(provider=StubProvider(), cache=cache)
    eng.generate(
        Chart(patient_ref="T-6", tooth="30", condition="fractured cusp", procedure="crown")
    )
    assert len(cache) == 0  # likely-denial claim must not be cached


def test_signature_buckets():
    assert tooth_type("14") == "molar"
    assert tooth_type("8") == "anterior"
    assert tooth_type("5") == "premolar"
    sig = signature(
        Chart(patient_ref="x", tooth="3", condition="recurrent caries", procedure="crown")
    )
    assert sig == "crown|caries|molar"


def test_eval_harness_runs_on_synthetic():
    path = os.path.join(DATA, "synthetic_claims.json")
    records = eval_harness.load_claims(path)
    res = eval_harness.run(records, make_engine())
    s = res.summary()
    assert s["source"] == "synthetic"
    assert s["synthetic_warning"]  # the warning must be present
    assert s["total_claims"] == len(records)
    assert 0.0 <= s["code_match_rate"] <= 1.0
    assert s["avg_llm_calls_per_claim"] is not None
