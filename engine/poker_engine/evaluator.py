from __future__ import annotations

from dataclasses import dataclass
from itertools import combinations
from typing import Iterable, List, Tuple

from .cards import Card


@dataclass(frozen=True, slots=True)
class HandRank:
    category: int
    tiebreak: Tuple[int, ...]

    def __lt__(self, other: "HandRank") -> bool:
        return (self.category, self.tiebreak) < (other.category, other.tiebreak)


def best_of_7(cards7: Iterable[Card]) -> HandRank:
    cards = list(cards7)
    if len(cards) != 7:
        raise ValueError("Need exactly 7 cards")
    best = None
    for combo in combinations(cards, 5):
        r = rank_5(list(combo))
        if best is None or best < r:
            best = r
    assert best is not None
    return best


def rank_5(cards5: List[Card]) -> HandRank:
    # categories:
    # 0 high card
    # 1 one pair
    # 2 two pair
    # 3 trips
    # 4 straight
    # 5 flush
    # 6 full house
    # 7 quads
    # 8 straight flush

    ranks = sorted((int(c.rank) for c in cards5), reverse=True)
    suits = [c.suit for c in cards5]

    is_flush = len(set(suits)) == 1
    straight_high = _straight_high(ranks)

    counts = {}
    for r in ranks:
        counts[r] = counts.get(r, 0) + 1

    # groups sorted by (count desc, rank desc)
    groups = sorted(counts.items(), key=lambda x: (x[1], x[0]), reverse=True)
    counts_sorted = sorted(counts.values(), reverse=True)

    if is_flush and straight_high is not None:
        return HandRank(8, (straight_high,))
    if counts_sorted == [4, 1]:
        quad = groups[0][0]
        kicker = max(r for r in ranks if r != quad)
        return HandRank(7, (quad, kicker))
    if counts_sorted == [3, 2]:
        trips = groups[0][0]
        pair = groups[1][0]
        return HandRank(6, (trips, pair))
    if is_flush:
        return HandRank(5, tuple(ranks))
    if straight_high is not None:
        return HandRank(4, (straight_high,))
    if counts_sorted == [3, 1, 1]:
        trips = groups[0][0]
        kickers = sorted((r for r in ranks if r != trips), reverse=True)
        return HandRank(3, (trips, *kickers))
    if counts_sorted == [2, 2, 1]:
        pair1 = groups[0][0]
        pair2 = groups[1][0]
        kicker = max(r for r in ranks if r != pair1 and r != pair2)
        hi, lo = max(pair1, pair2), min(pair1, pair2)
        return HandRank(2, (hi, lo, kicker))
    if counts_sorted == [2, 1, 1, 1]:
        pair = groups[0][0]
        kickers = sorted((r for r in ranks if r != pair), reverse=True)
        return HandRank(1, (pair, *kickers))
    return HandRank(0, tuple(ranks))


def _straight_high(ranks_desc: List[int]) -> int | None:
    uniq = sorted(set(ranks_desc), reverse=True)
    if len(uniq) < 5:
        return None

    for i in range(len(uniq) - 4):
        window = uniq[i:i+5]
        if window[0] - window[4] == 4:
            return window[0]

    # wheel A-2-3-4-5
    if set([14, 5, 4, 3, 2]).issubset(set(uniq)):
        return 5
    return None
