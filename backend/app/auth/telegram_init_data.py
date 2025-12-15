from __future__ import annotations

import hmac
import hashlib
import json
import time
from dataclasses import dataclass
from typing import Any, Dict, Tuple
from urllib.parse import parse_qsl, unquote_plus


class TelegramAuthError(Exception):
    pass


@dataclass(frozen=True)
class TelegramUser:
    id: int
    username: str | None = None
    first_name: str | None = None
    last_name: str | None = None
    language_code: str | None = None
    is_premium: bool | None = None


def _normalize_init_data(init_data: str) -> str:
    """
    initData часто приходит уже urlencoded.
    Если ты прокидываешь его как query-param `?init_data=...`,
    то на клиенте он обычно будет закодирован второй раз.
    """
    # пробуем аккуратно "развернуть" один уровень кодирования
    # (если не было double-encoding — тоже не сломает)
    return unquote_plus(init_data)


def validate_init_data(init_data: str, bot_token: str, max_age_sec: int = 86400) -> Tuple[TelegramUser, Dict[str, Any]]:
    """
    Возвращает (TelegramUser, raw_fields)

    Алгоритм проверки подписи:
    1) парсим пары ключ=значение (кроме hash)
    2) сортируем по ключу
    3) secret_key = HMAC_SHA256(key="WebAppData", msg=bot_token)
    4) computed_hash = HMAC_SHA256(key=secret_key, msg=data_check_string).hex()
    5) сравниваем с hash
    :contentReference[oaicite:1]{index=1}
    """
    if not bot_token:
        raise TelegramAuthError("missing_bot_token")

    init_data = _normalize_init_data(init_data)

    pairs = parse_qsl(init_data, keep_blank_values=True)
    data: Dict[str, str] = dict(pairs)

    received_hash = data.get("hash")
    if not received_hash:
        raise TelegramAuthError("missing_hash")

    # возраст
    auth_date = data.get("auth_date")
    if not auth_date or not auth_date.isdigit():
        raise TelegramAuthError("missing_auth_date")

    age = int(time.time()) - int(auth_date)
    if age < 0 or age > max_age_sec:
        raise TelegramAuthError("init_data_expired")

    # data_check_string
    check_parts = []
    for k, v in data.items():
        if k == "hash":
            continue
        check_parts.append(f"{k}={v}")
    check_parts.sort()
    data_check_string = "\n".join(check_parts)

    # secret_key = HMAC_SHA256("WebAppData", bot_token)
    secret_key = hmac.new(b"WebAppData", bot_token.encode("utf-8"), hashlib.sha256).digest()
    computed_hash = hmac.new(secret_key, data_check_string.encode("utf-8"), hashlib.sha256).hexdigest()

    # constant-time compare
    if not hmac.compare_digest(computed_hash, received_hash):
        raise TelegramAuthError("bad_signature")

    # user
    user_raw = data.get("user")
    if not user_raw:
        raise TelegramAuthError("missing_user")

    try:
        user_obj = json.loads(user_raw)
    except Exception as e:
        raise TelegramAuthError("bad_user_json") from e

    if "id" not in user_obj:
        raise TelegramAuthError("missing_user_id")

    tg_user = TelegramUser(
        id=int(user_obj["id"]),
        username=user_obj.get("username"),
        first_name=user_obj.get("first_name"),
        last_name=user_obj.get("last_name"),
        language_code=user_obj.get("language_code"),
        is_premium=user_obj.get("is_premium"),
    )

    return tg_user, {"auth_date": int(auth_date), "query_id": data.get("query_id")}
