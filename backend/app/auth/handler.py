import json
from fastapi import APIRouter, HTTPException, Depends
from backend.app.auth.telegram import verify_init_data, TelegramAuthError
from backend.app.auth.jwt import issue_token
from backend.app.settings import settings

router = APIRouter()


@router.post("/auth/telegram")
async def auth_telegram(init_data: str, app=Depends(lambda: None)):
    """
    MiniApp sends initData string.
    """

    try:
        data = verify_init_data(init_data, settings.bot_token)
    except TelegramAuthError:
        raise HTTPException(401, "invalid telegram auth")

    user_json = json.loads(data["user"])
    telegram_id = str(user_json["id"])

    users = app.state.users
    user = await users.get_or_create_by_telegram(telegram_id)

    token = issue_token(user.user_id)

    return {"token": token}
