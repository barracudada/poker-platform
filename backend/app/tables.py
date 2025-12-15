from __future__ import annotations

import asyncio
import random
from dataclasses import dataclass, field
from typing import Dict, Optional

from backend.app.protocol import make_server_message
from backend.app.connections import ConnectionManager

from engine.poker_engine.engine import PokerEngine
from engine.poker_engine.state import HandState, Seat, Street
from engine.poker_engine.variants import TexasHoldem
from engine.poker_engine.actions import PlayerAction, ActionType
import asyncpg


@dataclass
class TableCommand:
    type: str
    payload: dict


@dataclass
class TableActor:
    table_id: str
    connections: ConnectionManager
    registry: "TableRegistry"

    small_blind: int = 5
    big_blind: int = 10
    max_seats: int = 6

    idle_timeout_sec: int = 300
    reconnect_timeout_sec: int = 60

    queue: asyncio.Queue[TableCommand] = field(default_factory=asyncio.Queue)
    task: Optional[asyncio.Task] = None

    engine: PokerEngine = field(default_factory=lambda: PokerEngine(TexasHoldem()))
    state: Optional[HandState] = None

    seated: Dict[int, str] = field(default_factory=dict)
    disconnected_players: Dict[str, asyncio.Task] = field(default_factory=dict)
    leave_after_hand: set[str] = field(default_factory=set)

    idle_task: Optional[asyncio.Task] = None

    # ------------------------------------------------

    def start(self) -> None:
        if self.task is None or self.task.done():
            self.task = asyncio.create_task(self._run())

    async def stop(self) -> None:
        if self.task:
            self.task.cancel()

    async def send(self, cmd: TableCommand) -> None:
        await self.queue.put(cmd)

    # ------------------------------------------------
    # PERSIST

    async def _persist_stacks(self) -> None:
        assert self.state is not None
        pool = self.registry.pool

        rows = []
        for seat in self.state.seats.values():
            if seat.is_active and not seat.player_id.startswith("empty-"):
                rows.append((self.table_id, seat.player_id, int(seat.stack)))

        if not rows:
            return

        async with pool.acquire() as conn:
            await conn.executemany(
                """
                INSERT INTO table_balances (table_id, user_id, chips, updated_at)
                VALUES ($1, $2::uuid, $3, NOW())
                ON CONFLICT (table_id, user_id)
                DO UPDATE SET chips = EXCLUDED.chips,
                              updated_at = NOW()
                """,
                rows,
            )

    # ------------------------------------------------

    def _ensure_state(self) -> None:
        if self.state is not None:
            return

        seats = {}
        for sid in range(1, self.max_seats + 1):
            seats[sid] = Seat(seat_id=sid, player_id=f"empty-{sid}", stack=0)
            seats[sid].is_active = False

        self.state = HandState(
            table_id=self.table_id,
            small_blind=self.small_blind,
            big_blind=self.big_blind,
            dealer_button=1,
            seats=seats,

            # ✅ canonical initial state: "no hand in progress"
            street=Street.ENDED,
            action_on=None,
            deck=None,
        )

    def _find_free_seat(self) -> Optional[int]:
        for sid in range(1, self.max_seats + 1):
            if sid not in self.seated:
                return sid
        return None

    async def _broadcast_events(self, events) -> None:
        for ev in events:
            await self.connections.broadcast(
                self.table_id,
                make_server_message(ev.type, **ev.payload),
            )

    # ------------------------------------------------
    # IDLE

    def _cancel_idle_shutdown(self):
        if self.idle_task and not self.idle_task.done():
            self.idle_task.cancel()

    def _schedule_idle_shutdown_if_empty(self):
        if self.seated:
            return

        self.idle_task = asyncio.create_task(self._idle_shutdown())

    async def _idle_shutdown(self):
        await asyncio.sleep(self.idle_timeout_sec)

        if not self.seated:
            print(f"🔥 Table {self.table_id} removed (idle timeout)", flush=True)
            await self.registry.remove(self.table_id)

    # ------------------------------------------------
    # RECONNECT

    def _schedule_reconnect_timeout(self, player_id: str):
        if player_id in self.disconnected_players:
            return

        print(f"⚠️ Player {player_id} disconnected — waiting for reconnect", flush=True)

        task = asyncio.create_task(self._reconnect_timeout(player_id))
        self.disconnected_players[player_id] = task

    async def _reconnect_timeout(self, player_id: str):
        await asyncio.sleep(self.reconnect_timeout_sec)
        if player_id not in self.disconnected_players:
            return

        print(f"❌ Player {player_id} did not reconnect — removing", flush=True)

        await self.send(
            TableCommand(type="force_leave", payload={"player_id": player_id})
        )

    def _cancel_reconnect(self, player_id: str):
        task = self.disconnected_players.pop(player_id, None)
        if task:
            task.cancel()
            print(f"✅ Player {player_id} reconnected", flush=True)

    # ------------------------------------------------

    async def _run(self) -> None:
        self._ensure_state()
        assert self.state is not None

        while True:
            cmd = await self.queue.get()

            # ---------------- JOIN ----------------

            if cmd.type == "join":
                player_id = cmd.payload["player_id"]
                # reconnect safety
                self._cancel_reconnect(player_id)
                self._cancel_idle_shutdown()
                # 🔥 FIX: если игрок раньше нажал leave — разрешаем reconnect-seat restore
                self.leave_after_hand.discard(player_id)
                chips = int(cmd.payload.get("chips", 0))

                # already seated -> rebuy / reconnect
                for sid, pid in self.seated.items():
                    if pid == player_id:
                        seat = self.state.seats[sid]
                        seat.stack = chips

                        await self._persist_stacks()

                        await self.connections.broadcast(
                            self.table_id,
                            make_server_message(
                                "stack_synced",
                                player_id=player_id,
                                seat_id=sid,
                                stack=chips,
                            ),
                        )
                        break
                else:
                    seat_id = self._find_free_seat()
                    if seat_id is None:
                        continue

                    self.seated[seat_id] = player_id

                    seat = self.state.seats[seat_id]
                    seat.player_id = player_id
                    seat.is_active = True
                    seat.stack = chips

                    await self._persist_stacks()

                    await self.connections.broadcast(
                        self.table_id,
                        make_server_message(
                            "player_joined",
                            player_id=player_id,
                            seat_id=seat_id,
                            stack=seat.stack,
                        ),
                    )

                active = [s for s in self.state.seats.values() if s.is_active]

                # ✅ canonical "hand in progress" flag for MVP:
                # a hand is running iff street != ENDED
                if len(active) >= 2 and self.state.street == Street.ENDED:
                    events = self.engine.start_hand(
                        self.state,
                        seed=random.randint(1, 10_000_000),
                    )
                    await self._broadcast_events(events)
                    # 🔥 CRITICAL: blinds change stacks → must persist immediately
                    await self._persist_stacks()

            # ---------------- ACTION ----------------

            elif cmd.type == "action":
                seat_id = int(cmd.payload["seat_id"])
                action = cmd.payload["action"]
                amount = int(cmd.payload.get("amount", 0))

                at = ActionType(action)

                evs = self.engine.apply_action(
                    self.state,
                    PlayerAction(seat_id=seat_id, type=at, amount=amount),
                )

                await self._broadcast_events(evs)
                await self._persist_stacks()

                # если раздача закончилась — удаляем тех, кто просил уйти
                if self.state.street == Street.ENDED and self.leave_after_hand:
                    for pid in list(self.leave_after_hand):
                        await self.send(TableCommand(type="force_leave", payload={"player_id": pid}))
                    self.leave_after_hand.clear()


            # ---------------- DISCONNECT ----------------

            elif cmd.type == "disconnect":
                player_id = cmd.payload["player_id"]
                self._schedule_reconnect_timeout(player_id)

            # ---------------- LEAVE ----------------

            elif cmd.type == "leave":
                player_id = cmd.payload["player_id"]

                # если игрок не сидит за столом — игнор
                if player_id not in self.seated.values():
                    continue

                # если раздача не идёт — можно убрать сразу
                if self.state.street == Street.ENDED:
                    await self.send(TableCommand(type="force_leave", payload={"player_id": player_id}))
                    continue

                # раздача идёт — помечаем "уйти после раздачи"
                self.leave_after_hand.add(player_id)

                # (опционально) можно сообщить клиенту
                await self.connections.broadcast(
                    self.table_id,
                    make_server_message("leave_queued", player_id=player_id),
                )


            # ---------------- FORCE LEAVE ----------------

            elif cmd.type == "force_leave":
                player_id = cmd.payload["player_id"]
                # если он был в очереди "уйти после раздачи" — убрать оттуда
                self.leave_after_hand.discard(player_id)

                # если на него стоял reconnect timeout — отменить
                self._cancel_reconnect(player_id)

                seat_id = None
                for sid, pid in list(self.seated.items()):
                    if pid == player_id:
                        seat_id = sid
                        break

                if seat_id:
                    del self.seated[seat_id]
                    self.state.seats[seat_id].is_active = False

                    await self.connections.broadcast(
                        self.table_id,
                        make_server_message(
                            "player_left",
                            player_id=player_id,
                            seat_id=seat_id,
                        ),
                    )

                if not self.seated:
                    self._schedule_idle_shutdown_if_empty()

            #---------------- snapshot ----------------
            elif cmd.type == "snapshot":
                await self._send_snapshot(cmd.payload["player_id"])

    #--------------------------------
    async def _send_snapshot(self, player_id: str):
        ws_list = self.connections.get_connections(self.table_id, player_id)

        if not ws_list:
            return

        # --- seats ---
        seats_payload = []
        for seat in self.state.seats.values():
            occupied = not str(seat.player_id).startswith("empty")

            seats_payload.append({
                "seat_id": seat.seat_id,
                "player_id": None if not occupied else seat.player_id,
                "occupied": occupied,
                "stack": seat.stack,
                "active": getattr(seat, "active", False),
                "has_folded": getattr(seat, "has_folded", False),
                "is_all_in": getattr(seat, "is_all_in", False),
                "committed": getattr(seat, "committed", 0),
            })

        # --- pots ---
        pots_payload = []
        for pot in getattr(self.state, "pots", []):
            pots_payload.append({
                "amount": pot.amount,
                "eligible": list(getattr(pot, "eligible", [])),
            })

        # --- board ---
        board_payload = []
        for card in getattr(self.state, "board", []):
            board_payload.append(str(card))  # engine обычно умеет str(Card)

        # --- hole cards (только этому игроку) ---
        hole_cards = None
        for seat in self.state.seats.values():
            if seat.player_id == player_id:
                hole_cards = [str(c) for c in getattr(seat, "hole_cards", [])]
                break

        snapshot = {
            "type": "snapshot",
            "hand_id": getattr(self.state, "hand_id", None),
            "street": str(self.state.street),
            "dealer_button": getattr(self.state, "dealer_button", None),
            "action_on": getattr(self.state, "action_on", None),

            "current_bet": getattr(self.state, "current_bet", 0),
            "min_raise": getattr(self.state, "min_raise", 0),

            "board": board_payload,
            "pots": pots_payload,
            "seats": seats_payload,

            "hole_cards": hole_cards,
        }

        dead = []

        for ws in ws_list:
            try:
                await ws.send_json(snapshot)
            except Exception:
                dead.append(ws)

        # cleanup
        for ws in dead:
            self.connections.table_sockets.get(self.table_id, set()).discard(ws)


@dataclass
class TableRegistry:
    connections: ConnectionManager
    pool: asyncpg.Pool
    tables: Dict[str, TableActor] = field(default_factory=dict)

    def get(self, table_id: str) -> TableActor:
        if table_id not in self.tables:
            actor = TableActor(
                table_id=table_id,
                connections=self.connections,
                registry=self,
            )
            actor.start()
            self.tables[table_id] = actor
        return self.tables[table_id]

    async def remove(self, table_id: str) -> None:
        actor = self.tables.pop(table_id, None)
        if actor:
            await actor.stop()
