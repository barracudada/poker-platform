from fastapi import WebSocket
from backend.app.auth.jwt import decode_token


async def ws_require_user(ws: WebSocket):
    token = ws.query_params.get("token")

    if not token:
        await ws.close(code=4401)
        return None

    try:
        payload = decode_token(token)
        return payload["sub"]
    except Exception:
        await ws.close(code=4401)
        return None
