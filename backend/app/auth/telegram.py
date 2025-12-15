import hashlib
import hmac
from urllib.parse import parse_qsl


class TelegramAuthError(Exception):
    pass


def verify_init_data(init_data: str, bot_token: str) -> dict:
    """
    Validates Telegram Mini App initData.

    Returns parsed dict if valid.
    Raises TelegramAuthError if invalid.
    """

    parsed = dict(parse_qsl(init_data, strict_parsing=True))

    received_hash = parsed.pop("hash", None)
    if not received_hash:
        raise TelegramAuthError("Missing hash")

    data_check_string = "\n".join(
        f"{k}={v}" for k, v in sorted(parsed.items())
    )

    secret_key = hashlib.sha256(bot_token.encode()).digest()

    calculated_hash = hmac.new(
        secret_key,
        data_check_string.encode(),
        hashlib.sha256,
    ).hexdigest()

    if not hmac.compare_digest(calculated_hash, received_hash):
        raise TelegramAuthError("Invalid hash")

    return parsed
