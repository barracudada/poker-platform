from __future__ import annotations

from pathlib import Path

BASE = Path("engine") / "poker_engine"

FILES: dict[str, str] = {}

FILES["engine/__init__.py"] = ""

FILES["engine/poker_engine/__init__.py"] = """
\"\"\"Poker engine package (domain layer).
Keep this independent from backend/websocket layer.
\"\"\"
"""

FILES["engine/poker_engine/cards.py"] = r"""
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
    \"\"\"Deck lives only inside HandState.
seed is important for reproducibility (debug/ML/tests).
\"\"\"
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
"""

FILES["engine/poker_engine/actions.py"] = r"""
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
"""

FILES["engine/poker_engine/events.py"] = r"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict


@dataclass(frozen=True, slots=True)
class Event:
    type: str
    payload: Dict[str, Any]


def e(type_: str, **payload: Any) -> Event:
    return Event(type_, payload)
"""

FILES["engine/poker_engine/state.py"] = r"""
from __future__ import annotations

from dataclasses import dataclass, field
from enum import Enum
from typing import Dict, List, Optional, Set

from .cards import Card, Deck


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

    def in_hand_seat_ids(self) -> List[int]:
        return [sid for sid, s in self.seats.items() if s.is_active and not s.has_folded]

    def reset_committed_round(self) -> None:
        for s in self.seats.values():
            s.committed = 0
        self.current_bet = 0
        self.min_raise = 0
        self.last_aggressor = None
"""

FILES["engine/poker_engine/evaluator.py"] = r"""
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
"""

FILES["engine/poker_engine/variants.py"] = r"""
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
"""

FILES["engine/poker_engine/engine.py"] = r"""
from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from .actions import ActionType, PlayerAction
from .cards import Deck
from .events import Event, e
from .state import HandState, Seat, Street
from .variants import Variant


@dataclass
class EngineConfig:
    pass


class PokerEngine:
    def __init__(self, variant: Variant, config: EngineConfig | None = None):
        self.variant = variant
        self.config = config or EngineConfig()

    def start_hand(self, state: HandState, seed: int | None = None) -> List[Event]:
        events: List[Event] = []
        state.hand_seed = seed
        state.hand_id += 1
        state.street = Street.PREFLOP
        state.board = []
        state.deck = Deck(seed=seed)
        state.pots = state.pots or []  # keep list object
        state.pots = [type(state.pots[0])()] if state.pots else []  # ensure fresh pot list
        if not state.pots:
            from .state import Pot
            state.pots = [Pot()]

        for seat in state.seats.values():
            seat.reset_for_new_hand()

        events.append(e("hand_started", hand_id=state.hand_id, variant=self.variant.name, seed=seed))

        events += self._post_blinds(state)
        events += self._deal_hole_cards(state)

        # first to act preflop: after BB
        state.action_on = self._next_occupied_seat(state, self._big_blind_seat_id(state))
        events.append(e("action_on", seat_id=state.action_on, street=state.street.value))
        return events

    def apply_action(self, state: HandState, action: PlayerAction) -> List[Event]:
        if state.street in (Street.SHOWDOWN, Street.ENDED):
            raise RuntimeError("Hand is not in betting state")
        if state.action_on != action.seat_id:
            raise ValueError(f"Not seat {action.seat_id}'s turn")

        seat = state.seats[action.seat_id]
        if seat.has_folded or seat.is_all_in or seat.stack < 0:
            raise ValueError("Seat cannot act")

        events: List[Event] = []
        needed = max(0, state.current_bet - seat.committed)

        if action.type == ActionType.FOLD:
            seat.has_folded = True
            events.append(e("action_taken", seat_id=seat.seat_id, type="fold"))

        elif action.type == ActionType.CHECK:
            if needed != 0:
                raise ValueError("Cannot check when facing a bet")
            events.append(e("action_taken", seat_id=seat.seat_id, type="check"))

        elif action.type == ActionType.CALL:
            if needed == 0:
                raise ValueError("Nothing to call; use check")
            paid = self._take_from_stack(seat, needed)
            seat.committed += paid
            seat.committed_total += paid
            self._pot_add(state, paid, seat_id=seat.seat_id)
            events.append(e("action_taken", seat_id=seat.seat_id, type="call", amount=paid))
            if seat.stack == 0:
                seat.is_all_in = True
                events.append(e("seat_all_in", seat_id=seat.seat_id))

        elif action.type in (ActionType.BET, ActionType.RAISE, ActionType.ALL_IN):
            bet_amount = action.amount
            if action.type == ActionType.ALL_IN:
                bet_amount = seat.stack + seat.committed

            if bet_amount <= seat.committed:
                raise ValueError("Bet/Raise must increase your committed amount this round")

            if state.current_bet == 0:
                to_put = bet_amount - seat.committed
                paid = self._take_from_stack(seat, to_put)
                seat.committed += paid
                seat.committed_total += paid
                self._pot_add(state, paid, seat_id=seat.seat_id)
                state.current_bet = seat.committed
                state.min_raise = state.big_blind
                state.last_aggressor = seat.seat_id
                events.append(e("action_taken", seat_id=seat.seat_id, type="bet", amount=paid))
            else:
                if bet_amount < state.current_bet + max(state.min_raise, 1):
                    raise ValueError("Raise too small")
                to_put = bet_amount - seat.committed
                paid = self._take_from_stack(seat, to_put)
                seat.committed += paid
                seat.committed_total += paid
                self._pot_add(state, paid, seat_id=seat.seat_id)

                raise_size = seat.committed - state.current_bet
                state.min_raise = max(state.min_raise, raise_size)
                state.current_bet = seat.committed
                state.last_aggressor = seat.seat_id
                events.append(e("action_taken", seat_id=seat.seat_id, type="raise", amount=paid))

            if seat.stack == 0:
                seat.is_all_in = True
                events.append(e("seat_all_in", seat_id=seat.seat_id))
        else:
            raise ValueError("Unknown action")

        # if only one remains
        if len(state.in_hand_seat_ids()) == 1:
            winner = state.in_hand_seat_ids()[0]
            events += self._award_entire_pot_and_end(state, winner)
            return events

        events += self._advance_after_action(state)
        return events

    # --- internals ---
    def _post_blinds(self, state: HandState) -> List[Event]:
        events: List[Event] = []
        sb = self._small_blind_seat_id(state)
        bb = self._big_blind_seat_id(state)

        state.reset_committed_round()

        events += self._post_blind(state, sb, state.small_blind, blind_type="small_blind")
        events += self._post_blind(state, bb, state.big_blind, blind_type="big_blind")

        state.current_bet = state.big_blind
        state.min_raise = state.big_blind
        state.last_aggressor = bb
        return events

    def _post_blind(self, state: HandState, seat_id: int, amount: int, blind_type: str) -> List[Event]:
        seat = state.seats[seat_id]
        paid = self._take_from_stack(seat, amount)
        seat.committed += paid
        seat.committed_total += paid
        self._pot_add(state, paid, seat_id=seat_id)
        ev = [e("blind_posted", seat_id=seat_id, type=blind_type, amount=paid)]
        if seat.stack == 0:
            seat.is_all_in = True
            ev.append(e("seat_all_in", seat_id=seat_id))
        return ev

    def _deal_hole_cards(self, state: HandState) -> List[Event]:
        assert state.deck is not None
        n = self.variant.hole_cards_per_player()
        events: List[Event] = []

        start = self._small_blind_seat_id(state)
        order = self._seating_order(state, start_from=start)

        for _ in range(n):
            for sid in order:
                seat = state.seats[sid]
                if not seat.is_active:
                    continue
                card = state.deck.draw(1)[0]
                seat.hole_cards.append(card)
                # NOTE: in production, hole cards are private; for demo we emit them.
                events.append(e("hole_dealt", seat_id=sid, card=str(card)))
        return events

    def _advance_after_action(self, state: HandState) -> List[Event]:
        events: List[Event] = []
        if self._betting_round_complete(state):
            events += self._end_betting_round(state)
            return events

        state.action_on = self._next_to_act(state, from_seat=state.action_on or 0)
        events.append(e("action_on", seat_id=state.action_on, street=state.street.value))
        return events

    def _betting_round_complete(self, state: HandState) -> bool:
        for seat in state.seats.values():
            if not seat.is_active or seat.has_folded or seat.is_all_in:
                continue
            if seat.committed != state.current_bet:
                return False
        return True

    def _end_betting_round(self, state: HandState) -> List[Event]:
        events: List[Event] = []

        next_street = self._next_street(state.street)
        state.street = next_street if next_street is not None else Street.SHOWDOWN

        for seat in state.seats.values():
            seat.committed = 0
        state.current_bet = 0
        state.min_raise = state.big_blind
        state.last_aggressor = None

        if state.street in (Street.FLOP, Street.TURN, Street.RIVER):
            cards = self.variant.deal_board_for_street(state, state.street)
            state.board.extend(cards)
            events.append(
                e("street_dealt",
                  street=state.street.value,
                  cards=[str(c) for c in cards],
                  board=[str(c) for c in state.board])
            )

            # postflop: first to act is seat after dealer (SB side)
            first = self._next_occupied_seat(state, state.dealer_button)
            state.action_on = self._next_to_act(state, from_seat=first - 1)
            events.append(e("action_on", seat_id=state.action_on, street=state.street.value))
            return events

        if state.street == Street.SHOWDOWN:
            events += self._showdown_and_end(state)
            return events

        return events

    def _showdown_and_end(self, state: HandState) -> List[Event]:
        events: List[Event] = []
        contenders = [state.seats[sid] for sid in state.in_hand_seat_ids()]
        if not contenders:
            state.street = Street.ENDED
            events.append(e("hand_ended", hand_id=state.hand_id))
            return events

        ranks = []
        for s in contenders:
            r = self.variant.best_hand_rank(s.hole_cards, state.board)
            ranks.append((r, s.seat_id))

        ranks.sort(reverse=True, key=lambda x: x[0])
        best_rank = ranks[0][0]
        winners = [sid for r, sid in ranks if r == best_rank]

        events.append(e("showdown", contenders=[s.seat_id for s in contenders], winners=winners))

        total = sum(p.amount for p in state.pots)
        share = total // len(winners)
        remainder = total - share * len(winners)

        for i, sid in enumerate(winners):
            win = share + (1 if i < remainder else 0)
            state.seats[sid].stack += win
            events.append(e("pot_awarded", seat_id=sid, amount=win))

        state.street = Street.ENDED
        events.append(e("hand_ended", hand_id=state.hand_id))
        return events

    def _award_entire_pot_and_end(self, state: HandState, winner_seat_id: int) -> List[Event]:
        events: List[Event] = []
        total = sum(p.amount for p in state.pots)
        state.seats[winner_seat_id].stack += total
        events.append(e("hand_won_uncontested", seat_id=winner_seat_id, amount=total))
        state.street = Street.ENDED
        events.append(e("hand_ended", hand_id=state.hand_id))
        return events

    def _pot_add(self, state: HandState, amount: int, seat_id: int) -> None:
        pot = state.pots[0]
        pot.amount += amount
        pot.eligible_seats.add(seat_id)

    def _take_from_stack(self, seat: Seat, amount: int) -> int:
        paid = min(seat.stack, amount)
        seat.stack -= paid
        return paid

    def _next_street(self, street: Street) -> Optional[Street]:
        order = self.variant.street_order()
        if street not in order:
            return None
        idx = order.index(street)
        if idx + 1 >= len(order):
            return None
        return order[idx + 1]

    # --- seating helpers ---
    def _seating_order(self, state: HandState, start_from: int) -> List[int]:
        ids = sorted(state.seats.keys())
        if start_from not in ids:
            raise ValueError("start_from seat not at table")
        i = ids.index(start_from)
        return ids[i:] + ids[:i]

    def _next_occupied_seat(self, state: HandState, seat_id: int) -> int:
        ids = self._seating_order(state, start_from=seat_id)
        for sid in ids[1:] + ids[:1]:
            if state.seats[sid].is_active:
                return sid
        return seat_id

    def _next_to_act(self, state: HandState, from_seat: int) -> int:
        ids = self._seating_order(state, start_from=from_seat)
        for sid in ids[1:] + ids[:1]:
            s = state.seats[sid]
            if s.is_active and (not s.has_folded) and (not s.is_all_in):
                return sid
        return from_seat

    def _small_blind_seat_id(self, state: HandState) -> int:
        return self._next_occupied_seat(state, state.dealer_button)

    def _big_blind_seat_id(self, state: HandState) -> int:
        sb = self._small_blind_seat_id(state)
        return self._next_occupied_seat(state, sb)
"""

FILES["engine/poker_engine/demo_console.py"] = r"""
from __future__ import annotations

from poker_engine.actions import ActionType, PlayerAction
from poker_engine.engine import PokerEngine
from poker_engine.state import HandState, Seat, Street
from poker_engine.variants import TexasHoldem


def main():
    seats = {
        1: Seat(seat_id=1, player_id="p1", stack=1000),
        2: Seat(seat_id=2, player_id="p2", stack=1000),
        3: Seat(seat_id=3, player_id="p3", stack=1000),
    }

    state = HandState(
        table_id="t1",
        small_blind=5,
        big_blind=10,
        dealer_button=1,
        seats=seats,
    )

    engine = PokerEngine(variant=TexasHoldem())

    events = engine.start_hand(state, seed=42)
    for ev in events:
        print(ev.type, ev.payload)

    def act_auto():
        sid = state.action_on
        seat = state.seats[sid]
        needed = max(0, state.current_bet - seat.committed)
        if needed > 0:
            return PlayerAction(seat_id=sid, type=ActionType.CALL)
        return PlayerAction(seat_id=sid, type=ActionType.CHECK)

    # autoplay: call/check until hand ends
    safety = 0
    while state.street != Street.ENDED and safety < 500:
        safety += 1
        action = act_auto()
        evs = engine.apply_action(state, action)
        for ev in evs:
            print(ev.type, ev.payload)

    print("Final stacks:", {sid: s.stack for sid, s in state.seats.items()})


if __name__ == "__main__":
    main()
"""

def write_files():
    for rel_path, content in FILES.items():
        path = Path(rel_path)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content.strip() + "\n", encoding="utf-8")

if __name__ == "__main__":
    write_files()
    print("✅ Engine files generated.")
    print("Run:")
    print("  python -m engine.poker_engine.demo_console")
