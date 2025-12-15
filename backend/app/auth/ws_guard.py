from __future__ import annotations

from fastapi import WebSocket

from backend.app.auth.jwt import decode_token


class WSAuthError(Exception):
    pass


async def require_user_id(ws: WebSocket) -> str:
    token = ws.query_params.get("token")
    if not token:
        raise WSAuthError("missing_token")

    try:
        payload = decode_token(token)
        user_id = payload.get("sub")
        if not user_id:
            raise WSAuthError("missing_sub")
        return user_id
    except Exception as e:
        raise WSAuthError("invalid_token") from e
