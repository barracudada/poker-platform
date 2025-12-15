from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Dict, Literal, Optional, TypedDict

# --- Client -> Server ---

class ClientMessage(TypedDict, total=False):
    type: str
    player_id: str
    seat_id: int
    action: str
    amount: int


# --- Server -> Client ---
class ServerMessage(TypedDict):
    type: str
    payload: Dict[str, Any]


def make_server_message(type_: str, **payload: Any) -> ServerMessage:
    return {"type": type_, "payload": payload}
