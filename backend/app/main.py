"""FastAPI surface - a single process, a few endpoints (design doc 7).

  POST /generate       chart in -> claim out (the engine)
  POST /eval           run the eval harness over an uploaded claim set
  GET  /eval/synthetic run the harness over the bundled synthetic set
  GET  /codes          inspect the loaded CDT lookup
  GET  /health         liveness + which LLM provider is active
"""

from __future__ import annotations

import os
from typing import List, Optional

from fastapi import FastAPI, HTTPException
from pydantic import BaseModel

from . import eval_harness
from .cache import ClaimCache
from .cdt import default_lookup
from .engine import ClaimEngine
from .llm import get_provider
from .schemas import Chart, Claim

app = FastAPI(
    title="DentalClaim AI - Claim Generation Engine",
    version="0.1.0",
    description="v1 prototype: chart in, claim out. Approval is the only metric.",
)

# One shared engine/cache per process (design doc 3: single process, no DB).
_PROVIDER_NAME = os.environ.get("DENTALCLAIM_PROVIDER", "auto")
_engine = ClaimEngine(provider=get_provider(_PROVIDER_NAME), cache=ClaimCache())

_SYNTHETIC_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "data", "synthetic_claims.json"
)


@app.get("/health")
def health() -> dict:
    return {
        "status": "ok",
        "provider": _engine.provider.name,
        "cdt_codes_loaded": len(default_lookup().all()),
        "cache_size": len(_engine.cache),
    }


@app.get("/codes")
def codes() -> dict:
    return {"codes": [c.model_dump() for c in default_lookup().all()]}


@app.post("/generate", response_model=Claim)
def generate(chart: Chart) -> Claim:
    return _engine.generate(chart)


class EvalRequest(BaseModel):
    claims: List[dict]
    use_cache: bool = True


@app.post("/eval")
def run_eval(req: EvalRequest) -> dict:
    if not req.claims:
        raise HTTPException(status_code=400, detail="no claims provided")
    engine = ClaimEngine(provider=_engine.provider, use_cache=req.use_cache)
    return eval_harness.run(req.claims, engine).summary()


@app.get("/eval/synthetic")
def run_eval_synthetic() -> dict:
    if not os.path.exists(_SYNTHETIC_PATH):
        raise HTTPException(
            status_code=404,
            detail="synthetic_claims.json not found - run scripts/generate_synthetic.py",
        )
    records = eval_harness.load_claims(_SYNTHETIC_PATH)
    engine = ClaimEngine(provider=_engine.provider, use_cache=True)
    return eval_harness.run(records, engine).summary()
