from __future__ import annotations

from abc import ABC, abstractmethod
from typing import List

from .cards import Card
from .state import HandState, Street


class Variant(ABC):
    name: str

    @abstractmethod
    def hole_cards_per_player(self) -> int:
        ...

    @abstractmethod
    def street_order(self) -> List[Street]:
        ...

    @abstractmethod
    def deal_board_for_street(self, state: HandState, street: Street) -> List[Card]:
        ...

    @abstractmethod
    def best_hand_rank(self, hole: List[Card], board: List[Card]):
        ...


class TexasHoldem(Variant):
    name = "texas_holdem"

    def hole_cards_per_player(self) -> int:
        return 2

    def street_order(self) -> List[Street]:
        return [Street.PREFLOP, Street.FLOP, Street.TURN, Street.RIVER, Street.SHOWDOWN]

    def deal_board_for_street(self, state: HandState, street: Street) -> List[Card]:
        assert state.deck is not None
        if street == Street.FLOP:
            return state.deck.draw(3)
        if street in (Street.TURN, Street.RIVER):
            return state.deck.draw(1)
        return []

    def best_hand_rank(self, hole: List[Card], board: List[Card]):
        from .evaluator import best_of_7
        return best_of_7(hole + board)
