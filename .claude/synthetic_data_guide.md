# Generating Synthetic Claim Data — DentalClaim AI Prototype

> **Read this first.** Synthetic data exists to *build and debug the engine*. It can **never validate approval rates**, because you are inventing the outcomes. The moment real de-identified claims arrive, synthetic data is retired from the eval harness. Use it to make the pipeline run end-to-end while the real-data conversation happens in parallel.

---

## 1. What "synthetic" means here

A synthetic claim is a fabricated but clinically plausible record that has the **same shape** as a real chart, plus an **invented outcome** (approved / denied) and an **invented denial reason**. The shape must match real data exactly so that when you swap in real claims later, nothing in the engine changes.

Two things are real, two are fake:

| Element | Real or invented? | Why |
|---|---|---|
| Chart structure (fields, types) | Real | Must match the production input schema |
| CDT codes | Real | Pulled from the licensed CDT list — never make up codes |
| Clinical scenario (tooth, condition) | Plausible-invented | Drawn from standard textbook cases |
| Outcome + denial reason | **Invented** | This is the part that makes synthetic data useless for validation |

---

## 2. The fictional clinic

Everything below uses one running example so the data feels coherent.

**Maple Ridge Family Dental** — a fictional 3-chair general practice.
- **Providers:** Dr. Lena Ortiz (DDS), Dr. Sam Whitlock (DDS)
- **Patient base:** ~1,800 active patients, mostly families, mixed PPO insurance
- **Common procedures:** crowns, composite fillings, root canals, periodontal scaling, extractions
- **Top payers (fictional):** Northwind PPO, Cascade Dental, Evergreen Health

> None of these names, providers, or patients are real. Patient references in synthetic data are opaque tokens (`MRFD-0001`), never names — this keeps the habit correct for when real data shows up and PHI rules bite.

---

## 3. Field schema (must match the real input)

```json
{
  "patient_ref": "MRFD-0001",
  "provider": "Dr. Ortiz",
  "payer": "Northwind PPO",
  "tooth": "14",
  "condition": "recurrent caries, mesial surface",
  "procedure": "crown",
  "radiographic_evidence": true,
  "prior_treatment": "MOD amalgam placed 2019",
  "attachments_present": ["preop_radiograph"],
  "cdt_code_submitted": "D2740",
  "outcome": "approved",
  "denial_reason": null
}
```

For denied claims, `outcome` is `"denied"` and `denial_reason` carries a realistic cause:

```json
{
  "patient_ref": "MRFD-0014",
  "provider": "Dr. Whitlock",
  "payer": "Cascade Dental",
  "tooth": "30",
  "condition": "fractured cusp",
  "procedure": "crown",
  "radiographic_evidence": false,
  "prior_treatment": null,
  "attachments_present": [],
  "cdt_code_submitted": "D2740",
  "outcome": "denied",
  "denial_reason": "no radiographic evidence supporting necessity"
}
```

---

## 4. How to generate it — three methods, in order of effort

### Method A — Hand-write a seed set (do this first)
Write 15–20 claims by hand across your common procedures. This forces you to understand what a real claim contains and gives you a trustworthy gold reference. Cover crowns, fillings, root canals, perio, extractions. Deliberately include some denials.

### Method B — Combinatorial expansion (the workhorse)
Take small lists of realistic values per field and combine them. This generates volume fast and lets you control the distribution.

```python
import json, random, itertools

teeth_molar   = ["3", "14", "19", "30"]
teeth_anterior = ["8", "9", "24", "25"]

scenarios = [
    # (procedure, condition, cdt_code, needs_radiograph)
    ("crown",            "recurrent caries, mesial",      "D2740", True),
    ("composite filling","occlusal caries",               "D2391", False),
    ("root canal",       "irreversible pulpitis",         "D3330", True),
    ("perio scaling",    "moderate chronic periodontitis","D4341", True),
    ("extraction",       "non-restorable tooth",          "D7140", True),
]

payers    = ["Northwind PPO", "Cascade Dental", "Evergreen Health"]
providers = ["Dr. Ortiz", "Dr. Whitlock"]

def make_claim(i, scenario, tooth):
    proc, cond, code, needs_rad = scenario
    has_rad = random.random() < 0.8          # 80% have the radiograph
    attachments = ["preop_radiograph"] if has_rad else []

    # Invent an outcome with a *rule of thumb*, not real payer behavior:
    if needs_rad and not has_rad:
        outcome, reason = "denied", "no radiographic evidence supporting necessity"
    elif random.random() < 0.15:             # baseline ~15% denial noise
        outcome, reason = "denied", random.choice([
            "documentation insufficient to establish medical necessity",
            "procedure considered not medically necessary at this time",
            "missing prior treatment history",
        ])
    else:
        outcome, reason = "approved", None

    return {
        "patient_ref": f"MRFD-{i:04d}",
        "provider": random.choice(providers),
        "payer": random.choice(payers),
        "tooth": tooth,
        "condition": cond,
        "procedure": proc,
        "radiographic_evidence": has_rad,
        "prior_treatment": None,
        "attachments_present": attachments,
        "cdt_code_submitted": code,
        "outcome": outcome,
        "denial_reason": reason,
    }

claims, i = [], 1
for scenario in scenarios:
    pool = teeth_anterior if scenario[0] == "composite filling" else teeth_molar
    for tooth in pool:
        for _ in range(10):                  # 10 variants per (scenario, tooth)
            claims.append(make_claim(i, scenario, tooth)); i += 1

random.shuffle(claims)
with open("synthetic_claims.json", "w") as f:
    json.dump(claims, f, indent=2)

print(f"generated {len(claims)} synthetic claims")
```

### Method C — LLM-generated scenarios (for variety, with a guardrail)
Ask a model to invent *clinical scenarios only* (tooth + condition + plausible history), then attach the CDT code and outcome yourself using the real code list and your rules. **Never let the model assign CDT codes in synthetic generation** — it will hallucinate codes, and you want your synthetic data to contain only real ones so it doesn't mask engine bugs later.

---

## 5. Distribution: make it realistic on purpose

Random uniform data trains nothing useful. Shape it like a real clinic:

- **Procedure mix:** fillings most common, then crowns, then root canals / perio, extractions least. Not equal.
- **Denial rate:** target roughly 25–35% overall — this matches the real pain point and gives the eval harness enough failures to learn the boundary.
- **Over-sample denials for the eval set.** Denials reveal the failure boundary and are more informative than approvals. A set that's 90% approvals teaches the engine almost nothing about what gets rejected.
- **Cluster denial causes** around real ones: missing radiograph, thin necessity narrative, wrong/mismatched code, missing prior-treatment history.

---

## 6. The honesty checklist (before you use it)

- [ ] Every CDT code in the file exists in the real licensed CDT list.
- [ ] No real patient names, DOBs, or identifiers anywhere — only opaque `MRFD-####` tokens.
- [ ] Outcomes are clearly marked as synthetic (e.g. a top-level `"source": "synthetic"` field) so they can never be confused with real outcomes in the eval harness.
- [ ] The denial rate and procedure mix look like a clinic, not a random number generator.
- [ ] You have written down, somewhere visible, that **no approval-rate result from this data means anything** until real claims replace it.

---

## 7. What synthetic data CAN and CANNOT tell you

| Synthetic data **can** prove | Synthetic data **cannot** prove |
|---|---|
| The pipeline runs end-to-end | That real payers approve the claims |
| The engine emits only valid CDT codes | The real-world approval rate |
| The completeness flags fire correctly | That a narrative beats the human's |
| The cache hits on repeated signatures | Anything about real denial patterns |
| The eval harness loads and scores | The actual business case |

When the real, de-identified, outcome-bearing claims arrive, swap them into the eval harness. The synthetic set stays only as a fast smoke-test for the pipeline — never again as evidence of quality.
