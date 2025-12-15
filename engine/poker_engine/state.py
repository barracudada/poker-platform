from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Set

from .cards import Card, Deck

from .events import Event


class Street(str, Enum):
    PREFLOP = "preflop"
    FLOP = "flop"
    TURN = "turn"
    RIVER = "river"
    SHOWDOWN = "showdown"
    ENDED = "ended"


@dataclass(slots=True)
class Seat:
    seat_id: int
    player_id: str
    stack: int

    is_active: bool = True
    has_folded: bool = False
    is_all_in: bool = False

    hole_cards: List[Card] = field(default_factory=list)

    committed: int = 0       # invested this betting round
    committed_total: int = 0 # invested for the whole hand (for side pots later)

    def reset_for_new_hand(self) -> None:
        self.is_active = True
        self.has_folded = False
        self.is_all_in = False
        self.hole_cards = []
        self.committed = 0
        self.committed_total = 0


@dataclass(slots=True)
class Pot:
    amount: int = 0
    eligible_seats: Set[int] = field(default_factory=set)

    def add(self, seat_id: int, chips: int):
        self.amount += chips
        self.eligible_seats.add(seat_id)


@dataclass(slots=True)
class HandState:
    table_id: str
    small_blind: int
    big_blind: int
    dealer_button: int
    seats: Dict[int, Seat]

    street: Street = Street.PREFLOP
    deck: Deck | None = None
    board: List[Card] = field(default_factory=list)

    # betting round state
    action_on: Optional[int] = None
    current_bet: int = 0
    min_raise: int = 0
    last_aggressor: Optional[int] = None

    pots: List[Pot] = field(default_factory=lambda: [Pot()])

    hand_id: int = 0
    hand_seed: int | None = None

    history: object | None = None

    def in_hand_seat_ids(self) -> List[int]:
        return [sid for sid, s in self.seats.items() if s.is_active and not s.has_folded]

    def reset_committed_round(self) -> None:
        for s in self.seats.values():
            s.committed = 0
        self.current_bet = 0
        self.min_raise = 0
        self.last_aggressor = None
