from __future__ import annotations

import asyncio
from dataclasses import dataclass, field
from typing import Dict, Set

from fastapi import WebSocket


@dataclass
class ConnectionManager:
    # table_id -> set(ws)
    table_sockets: Dict[str, Set[WebSocket]] = field(default_factory=dict)

    ws_to_user: Dict[WebSocket, str] = field(default_factory=dict)
    user_to_ws: Dict[str, Set[WebSocket]] = field(default_factory=dict)

    async def connect(self, table_id: str, ws: WebSocket, user_id: str) -> None:
        await ws.accept()

        self.table_sockets.setdefault(table_id, set()).add(ws)

        self.ws_to_user[ws] = user_id
        self.user_to_ws.setdefault(user_id, set()).add(ws)

    def _drop_socket(self, table_id: str, ws: WebSocket) -> tuple[str | None, int]:
        """
        Полностью удаляет сокет из всех структур.
        Возвращает (user_id, remaining_connections_for_user)
        """

        # remove from table
        if table_id in self.table_sockets:
            self.table_sockets[table_id].discard(ws)
            if not self.table_sockets[table_id]:
                del self.table_sockets[table_id]

        user_id = self.ws_to_user.pop(ws, None)

        if not user_id:
            return None, 0

        conns = self.user_to_ws.get(user_id)

        if not conns:
            return user_id, 0

        conns.discard(ws)

        remaining = len(conns)

        if remaining == 0:
            self.user_to_ws.pop(user_id, None)

        return user_id, remaining

    def disconnect(self, table_id: str, ws: WebSocket) -> tuple[str | None, int]:
        return self._drop_socket(table_id, ws)

    async def broadcast(self, table_id: str, message: dict):
        conns = list(self.table_sockets.get(table_id, set()))

        dead = []

        for ws in conns:
            try:
                await ws.send_json(message)
            except Exception:
                dead.append(ws)

        # cleanup мёртвых соединений
        for ws in dead:
            self._drop_socket(table_id, ws)

    def get_connections(self, table_id: str, player_id: str):
        """
        Возвращает все websocket'ы игрока за конкретным столом.
        Нужен для snapshot / reconnect.
        """
        result = []

        for ws in self.table_sockets.get(table_id, set()):
            if getattr(ws, "player_id", None) == player_id:
                result.append(ws)

        return result
