from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict


@dataclass(frozen=True, slots=True)
class Event:
    type: str
    payload: Dict[str, Any]


def e(type_: str, **payload: Any) -> Event:
    return Event(type_, payload)
