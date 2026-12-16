"""Common result format for all QC tests."""
from __future__ import annotations

from dataclasses import asdict, dataclass, field
from typing import Any

import numpy as np

PASS, FAIL, WARN, INFO = "PASS", "FAIL", "WARN", "INFO"


@dataclass
class QCResult:
    id: str                       # catalogue id, e.g. "D4"
    name: str
    status: str                   # PASS / FAIL / WARN / INFO
    value: float | str | None     # the measured quantity
    limit: str                    # the criterion in words, e.g. ">= 95 % within TVU"
    summary: str                  # one line a surveyor would write in the QC note
    details: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return _jsonable(asdict(self))


def _jsonable(o):
    if isinstance(o, dict):
        return {k: _jsonable(v) for k, v in o.items()}
    if isinstance(o, (list, tuple)):
        return [_jsonable(v) for v in o]
    if isinstance(o, np.ndarray):
        return o.tolist()
    if isinstance(o, np.generic):
        return o.item()
    if isinstance(o, float) and not np.isfinite(o):
        return None
    return o
