"""Generate synthetic dental claims for the prototype.

Implements the synthetic_data_guide.md: Method B (combinatorial expansion) shaped
by section 5 (realistic distribution) and section 6 (honesty checklist).

What is real vs invented (guide section 1):
  * chart structure & CDT codes -> REAL (codes validated against the CDT lookup)
  * clinical scenario           -> plausible-invented
  * outcome + denial_reason     -> INVENTED (a rule of thumb, not payer behavior)

Every record carries source="synthetic" so it can never be mistaken for a real
outcome in the eval harness. NO approval-rate result from this data means
anything until real de-identified claims replace it.

Usage:
    python scripts/generate_synthetic.py [--n 250] [--seed 7] [--out data/synthetic_claims.json]
"""

from __future__ import annotations

import argparse
import json
import os
import random
import sys

# Make the app package importable when run as a script.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from app.cdt import CDTLookup  # noqa: E402

DATA_DIR = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "data")

# --- the fictional clinic (guide section 2) ---
PROVIDERS = ["Dr. Ortiz", "Dr. Whitlock"]
PAYERS = ["Northwind PPO", "Cascade Dental", "Evergreen Health"]

TEETH_MOLAR = ["2", "3", "14", "15", "18", "19", "30", "31"]
TEETH_PREMOLAR = ["4", "5", "12", "13", "20", "21", "28", "29"]
TEETH_ANTERIOR = ["6", "8", "9", "11", "22", "24", "25", "27"]

# (procedure, condition, cdt_code, needs_radiograph, tooth_pool, weight)
# Weight shapes the procedure mix: fillings most common, extractions least
# (guide section 5). Weights are relative.
SCENARIOS = [
    ("composite filling", "occlusal caries",                 "D2391", False, TEETH_MOLAR + TEETH_PREMOLAR, 32),
    ("composite filling", "mesial caries, two surfaces",      "D2392", False, TEETH_MOLAR + TEETH_PREMOLAR, 18),
    ("crown",             "recurrent caries, mesial surface", "D2740", True,  TEETH_MOLAR,                  16),
    ("crown",             "fractured cusp",                   "D2740", True,  TEETH_MOLAR + TEETH_PREMOLAR, 9),
    ("root canal",        "irreversible pulpitis",            "D3330", True,  TEETH_MOLAR,                  10),
    ("perio scaling",     "moderate chronic periodontitis",   "D4341", True,  TEETH_MOLAR + TEETH_PREMOLAR, 9),
    ("extraction",        "non-restorable tooth",             "D7140", True,  TEETH_MOLAR,                  6),
]

PRIOR_TREATMENTS = [
    "MOD amalgam placed 2019",
    "composite restoration placed 2021",
    "previous endodontic access",
    None,
    None,
]

# Denial causes clustered around real ones (guide section 5).
DENIAL_CAUSES = [
    "documentation insufficient to establish medical necessity",
    "procedure considered not medically necessary at this time",
    "missing prior treatment history",
]


def make_claim(i: int, scenario, lookup: CDTLookup) -> dict:
    proc, cond, code, needs_rad, pool, _weight = scenario
    assert lookup.exists(code), f"synthetic data tried to use unknown code {code}"

    tooth = random.choice(pool)
    has_rad = random.random() < 0.80  # 80% have a radiograph
    attachments = ["preop_radiograph"] if has_rad else []
    if proc == "perio scaling" and has_rad:
        attachments.append("perio_charting")

    prior = random.choice(PRIOR_TREATMENTS)

    # Invent an outcome with a RULE OF THUMB, not real payer behavior.
    if needs_rad and not has_rad:
        outcome, reason = "denied", "no radiographic evidence supporting necessity"
    elif proc == "crown" and prior is None and random.random() < 0.4:
        outcome, reason = "denied", "missing prior treatment history"
    elif random.random() < 0.18:  # baseline denial noise -> overall ~25-35%
        outcome, reason = "denied", random.choice(DENIAL_CAUSES)
    else:
        outcome, reason = "approved", None

    return {
        "source": "synthetic",
        "patient_ref": f"MRFD-{i:04d}",
        "provider": random.choice(PROVIDERS),
        "payer": random.choice(PAYERS),
        "tooth": tooth,
        "condition": cond,
        "procedure": proc,
        "radiographic_evidence": has_rad,
        "prior_treatment": prior,
        "attachments_present": attachments,
        "cdt_code_submitted": code,
        "outcome": outcome,
        "denial_reason": reason,
    }


def generate(n: int, lookup: CDTLookup) -> list:
    weights = [s[5] for s in SCENARIOS]
    claims = []
    for i in range(1, n + 1):
        scenario = random.choices(SCENARIOS, weights=weights, k=1)[0]
        claims.append(make_claim(i, scenario, lookup))
    random.shuffle(claims)
    return claims


def report(claims: list) -> None:
    n = len(claims)
    denied = sum(1 for c in claims if c["outcome"] == "denied")
    print(f"generated {n} synthetic claims")
    print(f"  denial rate: {denied}/{n} = {denied / n:.0%}")
    by_proc = {}
    for c in claims:
        by_proc[c["procedure"]] = by_proc.get(c["procedure"], 0) + 1
    print("  procedure mix:")
    for proc, cnt in sorted(by_proc.items(), key=lambda kv: -kv[1]):
        print(f"    {proc:18s} {cnt:4d}  ({cnt / n:.0%})")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--n", type=int, default=250)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--out", default=os.path.join(DATA_DIR, "synthetic_claims.json"))
    args = ap.parse_args()

    random.seed(args.seed)
    lookup = CDTLookup.from_file()
    claims = generate(args.n, lookup)

    # Honesty checklist (guide section 6): assert every code is real.
    bad = [c["cdt_code_submitted"] for c in claims if not lookup.exists(c["cdt_code_submitted"])]
    assert not bad, f"non-real CDT codes in synthetic data: {set(bad)}"

    with open(args.out, "w", encoding="utf-8") as f:
        json.dump(claims, f, indent=2)

    report(claims)
    print(f"  wrote {args.out}")


if __name__ == "__main__":
    main()
