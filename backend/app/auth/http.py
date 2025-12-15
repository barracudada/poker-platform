from __future__ import annotations

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel

from backend.app.auth.jwt import issue_token
from backend.app.settings import settings


router = APIRouter()


class TelegramAuthIn(BaseModel):
    init_data: str


@router.post("/auth/telegram")
async def auth_telegram(payload: TelegramAuthIn, request: Request):

    # ✅ DEV MODE — никакого Telegram пока
    telegram_id = payload.init_data.strip()

    users = request.app.state.users
    user = await users.get_or_create_by_telegram(telegram_id)

    token = issue_token(user.user_id)

    return {
        "token": token,
        "user_id": user.user_id
    }
