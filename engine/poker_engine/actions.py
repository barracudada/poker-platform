from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class ActionType(str, Enum):
    FOLD = "fold"
    CHECK = "check"
    CALL = "call"
    BET = "bet"
    RAISE = "raise"
    ALL_IN = "all_in"


@dataclass(frozen=True, slots=True)
class PlayerAction:
    seat_id: int
    type: ActionType
    amount: int = 0  # for bet/raise/all_in (chips)

    def __post_init__(self):
        if self.amount < 0:
            raise ValueError("amount must be >= 0")
