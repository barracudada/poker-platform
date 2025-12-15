from __future__ import annotations

from dataclasses import dataclass
from typing import List, Optional

from .actions import ActionType, PlayerAction
from .cards import Deck
from .events import Event, e
from .hand_history import HandHistory
from .pot_manager import build_side_pots
from .state import HandState, Seat, Street
from .variants import Variant


@dataclass
class EngineConfig:
    pass


class PokerEngine:
    def __init__(self, variant: Variant, config: EngineConfig | None = None):
        self.variant = variant
        self.config = config or EngineConfig()

    def _emit(self, state: HandState, events: List[Event]) -> List[Event]:
        if state.history is not None and events:
            state.history.record(events)
        return events

    def start_hand(self, state: HandState, seed: int | None = None) -> List[Event]:
        events: List[Event] = []

        state.hand_seed = seed
        state.hand_id += 1
        state.street = Street.PREFLOP
        state.board = []
        state.deck = Deck(seed=seed)

        # reset pots
        from .state import Pot
        state.pots = [Pot()]

        # reset seats
        for seat in state.seats.values():
            seat.reset_for_new_hand()

        events.append(e("hand_started", hand_id=state.hand_id, variant=self.variant.name, seed=seed))

        events += self._post_blinds(state)
        events += self._deal_hole_cards(state)

        # first to act preflop: after BB
        state.action_on = self._next_occupied_seat(state, self._big_blind_seat_id(state))
        events.append(e("action_on", seat_id=state.action_on, street=state.street.value))

        state.history = HandHistory(hand_id=state.hand_id)
        return self._emit(state, events)

    def apply_action(self, state: HandState, action: PlayerAction) -> List[Event]:
        # terminal guards
        if state.street == Street.ENDED:
            raise RuntimeError("Hand already ended")
        if state.street == Street.SHOWDOWN:
            raise RuntimeError("Hand is not in betting state")

        # turn guard
        if state.action_on != action.seat_id:
            raise ValueError(f"Not seat {action.seat_id}'s turn")

        seat = state.seats[action.seat_id]
        if seat.has_folded or seat.is_all_in or seat.stack <= 0:
            raise ValueError("Seat cannot act")

        events: List[Event] = []
        needed = max(0, state.current_bet - seat.committed)

        # -------- apply action --------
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
            # ALL_IN means "commit everything available this round"
            if action.type == ActionType.ALL_IN:
                bet_amount = seat.stack + seat.committed

            if bet_amount <= seat.committed:
                raise ValueError("Bet/Raise must increase your committed amount this round")

            if state.current_bet == 0:
                # BET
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
                # RAISE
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

        # -------- terminal condition: only one left (uncontested) --------
        if len(state.in_hand_seat_ids()) == 1:
            winner = state.in_hand_seat_ids()[0]
            events += self._award_entire_pot_and_end(state, winner)
            return self._emit(state, events)

        # -------- advance state (next player / next street / runout / showdown) --------
        events += self._advance_after_action(state)
        return self._emit(state, events)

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
        # if nobody can act (all-in everywhere), run out board to showdown
        active_players = [
            s for s in state.seats.values()
            if s.is_active and not s.has_folded and not s.is_all_in
        ]
        if len(active_players) == 0:
            return self._runout_board(state)

        events: List[Event] = []
        if self._betting_round_complete(state):
            events += self._end_betting_round(state)
            return events

        state.action_on = self._next_to_act(state, from_seat=state.action_on or 0)
        events.append(e("action_on", seat_id=state.action_on, street=state.street.value))
        return events

    def _runout_board(self, state: HandState) -> List[Event]:
        events: List[Event] = []

        while state.street not in (Street.SHOWDOWN, Street.ENDED):
            next_street = self._next_street(state.street)
            if next_street is None:
                break

            state.street = next_street

            if state.street in (Street.FLOP, Street.TURN, Street.RIVER):
                cards = self.variant.deal_board_for_street(state, state.street)
                state.board.extend(cards)
                events.append(
                    e(
                        "street_dealt",
                        street=state.street.value,
                        cards=[str(c) for c in cards],
                        board=[str(c) for c in state.board],
                    )
                )

            if state.street == Street.SHOWDOWN:
                events += self._showdown_and_end(state)
                return events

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
                e(
                    "street_dealt",
                    street=state.street.value,
                    cards=[str(c) for c in cards],
                    board=[str(c) for c in state.board],
                )
            )

            # postflop: first to act is seat after dealer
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

        contenders_ids = state.in_hand_seat_ids()
        contenders = [state.seats[sid] for sid in contenders_ids]
        if not contenders:
            state.street = Street.ENDED
            events.append(e("hand_ended", hand_id=state.hand_id))
            return events

        # main/side pots from committed_total
        state.pots = build_side_pots(list(state.seats.values()))

        events.append(
            e(
                "showdown",
                contenders=[s.seat_id for s in contenders],
                pots=[{"amount": p.amount, "eligible": sorted(list(p.eligible_seats))} for p in state.pots],
            )
        )

        for pot in state.pots:
            pot_contenders = [
                s
                for s in state.seats.values()
                if (s.seat_id in pot.eligible_seats) and (not s.has_folded) and s.is_active
            ]
            if not pot_contenders:
                continue

            ranked = [(self.variant.best_hand_rank(s.hole_cards, state.board), s) for s in pot_contenders]
            ranked.sort(reverse=True, key=lambda x: x[0])

            best_rank = ranked[0][0]
            winners = [s for r, s in ranked if r == best_rank]

            share = pot.amount // len(winners)
            remainder = pot.amount % len(winners)

            for i, winner in enumerate(winners):
                win = share + (1 if i < remainder else 0)
                winner.stack += win
                events.append(e("pot_awarded", seat_id=winner.seat_id, amount=win))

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
