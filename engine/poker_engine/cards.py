from __future__ import annotations

from dataclasses import dataclass
from enum import Enum
from random import Random
from typing import Iterable, List


class Suit(str, Enum):
    CLUBS = "c"
    DIAMONDS = "d"
    HEARTS = "h"
    SPADES = "s"


class Rank(int, Enum):
    TWO = 2
    THREE = 3
    FOUR = 4
    FIVE = 5
    SIX = 6
    SEVEN = 7
    EIGHT = 8
    NINE = 9
    TEN = 10
    JACK = 11
    QUEEN = 12
    KING = 13
    ACE = 14


@dataclass(frozen=True, slots=True)
class Card:
    rank: Rank
    suit: Suit

    def __str__(self) -> str:
        rank_map = {
            Rank.TWO: "2", Rank.THREE: "3", Rank.FOUR: "4", Rank.FIVE: "5",
            Rank.SIX: "6", Rank.SEVEN: "7", Rank.EIGHT: "8", Rank.NINE: "9",
            Rank.TEN: "T", Rank.JACK: "J", Rank.QUEEN: "Q", Rank.KING: "K", Rank.ACE: "A"
        }
        return f"{rank_map[self.rank]}{self.suit.value}"


class Deck:
    """Deck lives only inside HandState.
seed is important for reproducibility (debug/ML/tests).
"""
    def __init__(self, seed: int | None = None):
        self._rng = Random(seed)
        self._cards: List[Card] = [Card(rank, suit) for suit in Suit for rank in Rank]
        self.shuffle()

    def shuffle(self) -> None:
        self._rng.shuffle(self._cards)

    def draw(self, n: int = 1) -> List[Card]:
        if n < 0:
            raise ValueError("n must be >= 0")
        if len(self._cards) < n:
            raise RuntimeError("Deck is out of cards")
        drawn = self._cards[:n]
        del self._cards[:n]
        return drawn

    def __len__(self) -> int:
        return len(self._cards)

    @staticmethod
    def from_cards(cards: Iterable[Card], seed: int | None = None) -> "Deck":
        d = Deck(seed=seed)
        d._cards = list(cards)
        return d
