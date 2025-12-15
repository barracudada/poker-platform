from __future__ import annotations

from typing import List

from .state import Seat, Pot


def build_side_pots(seats: List[Seat]) -> List[Pot]:
    """
    Строит main pot + side pots из committed_total.
    Берём всех, кто что-то вложил (committed_total > 0).
    """
    contributions = {
        s.seat_id: s.committed_total
        for s in seats
        if s.committed_total > 0
    }

    pots: List[Pot] = []

    while contributions:
        min_commit = min(contributions.values())
        eligible = set(contributions.keys())
        pot_amount = min_commit * len(eligible)

        pots.append(Pot(amount=pot_amount, eligible_seats=set(eligible)))

        # уменьшаем вклад каждого на min_commit
        new_contrib = {}
        for sid, amt in contributions.items():
            rem = amt - min_commit
            if rem > 0:
                new_contrib[sid] = rem

        contributions = new_contrib

    return pots
