from __future__ import annotations

from fastapi import Header, HTTPException

from backend.app.auth.jwt import decode_token


def require_user_id_from_auth_header(authorization: str | None = Header(default=None)) -> str:
    """
    Authorization: Bearer <JWT>
    Возвращает user_id (sub) или 401.
    """
    if not authorization:
        raise HTTPException(status_code=401, detail="missing Authorization header")

    parts = authorization.split(" ", 1)
    if len(parts) != 2 or parts[0].lower() != "bearer":
        raise HTTPException(status_code=401, detail="invalid Authorization header")

    token = parts[1].strip()
    try:
        payload = decode_token(token)
        user_id = payload.get("sub")
        if not user_id:
            raise HTTPException(status_code=401, detail="invalid token payload")
        return user_id
    except Exception:
        raise HTTPException(status_code=401, detail="invalid token")
