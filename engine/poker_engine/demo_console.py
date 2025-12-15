from __future__ import annotations

from .actions import ActionType, PlayerAction
from .engine import PokerEngine
from .state import HandState, Seat, Street
from .variants import TexasHoldem


def main():
    seats = {
        1: Seat(seat_id=1, player_id="p1", stack=100),
        2: Seat(seat_id=2, player_id="p2", stack=500),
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

        # Всегда пушим стек — forcing side pots
        return PlayerAction(
            seat_id=sid,
            type=ActionType.ALL_IN,
            amount=seat.stack
        )

    # autoplay: call/check until hand ends
    safety = 0
    while safety < 500:

        safety += 1

        if state.street == Street.ENDED:
            break

        action = act_auto()

        evs = engine.apply_action(state, action)

        for ev in evs:
            print(ev.type, ev.payload)

            # 🔥 вот ключевая защита
            if ev.type == "hand_ended":
                break

        if state.street == Street.ENDED:
            break

    print("Final stacks:", {sid: s.stack for sid, s in state.seats.items()})

    if state.history is not None:
        state.history.dump()


if __name__ == "__main__":
    main()
