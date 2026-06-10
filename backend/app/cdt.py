"""CDT code lookup and validation (design doc 4.2).

This is the closed, deterministic layer that constrains the model. The model
never invents codes that survive: every proposed code is checked against this
loaded set, and the candidate list handed to the model is drawn from here.
"""

from __future__ import annotations

import json
import os
from functools import lru_cache
from typing import Dict, List, Optional

from pydantic import BaseModel

_DEFAULT_PATH = os.path.join(
    os.path.dirname(os.path.dirname(__file__)), "data", "cdt_codes.json"
)


class CDTCode(BaseModel):
    code: str
    description: str
    category: str
    procedure_keywords: List[str] = []
    required_attachments: List[str] = []
    narrative_requirements: List[str] = []


class CDTLookup:
    """In-memory closed CDT set. Cheap to query; never calls a model."""

    def __init__(self, codes: List[CDTCode]):
        self._by_code: Dict[str, CDTCode] = {c.code: c for c in codes}

    @classmethod
    def from_file(cls, path: str = _DEFAULT_PATH) -> "CDTLookup":
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        return cls([CDTCode(**c) for c in raw["codes"]])

    def exists(self, code: str) -> bool:
        return code in self._by_code

    def get(self, code: str) -> Optional[CDTCode]:
        return self._by_code.get(code)

    def all(self) -> List[CDTCode]:
        return list(self._by_code.values())

    def candidates_for(self, procedure: str) -> List[CDTCode]:
        """Retrieval step: real codes whose keywords match the procedure text.

        This is what is injected into the prompt so the model selects from real
        codes rather than generating freely (design doc 4.2). Falls back to the
        full set when nothing matches, so the model still picks from real codes.
        """
        proc = (procedure or "").lower().strip()
        matches = [
            c
            for c in self._by_code.values()
            if any(kw in proc or proc in kw for kw in c.procedure_keywords)
        ]
        return matches or self.all()


@lru_cache(maxsize=1)
def default_lookup() -> CDTLookup:
    return CDTLookup.from_file()
