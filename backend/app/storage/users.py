from __future__ import annotations

import asyncpg
from dataclasses import dataclass
from typing import Optional

@dataclass(frozen=True)
class UserRow:
    id: str          # UUID в str-форме (чтобы не трогать остальную систему)
    telegram_id: str

# Атомарный get-or-create (race-safe) через CTE:
_GET_OR_CREATE_SQL = """
WITH ins AS (
    INSERT INTO users (id, telegram_id, created_at)
    VALUES (gen_random_uuid(), $1, NOW())
    ON CONFLICT (telegram_id) DO NOTHING
    RETURNING id::text AS id, telegram_id
)
SELECT id, telegram_id FROM ins
UNION ALL
SELECT id::text AS id, telegram_id FROM users WHERE telegram_id = $1
LIMIT 1;
"""

_CREATE_WALLET_SQL = """
INSERT INTO wallets (user_id, balance, created_at)
VALUES ($1::uuid, 0, NOW())
ON CONFLICT (user_id) DO NOTHING;
"""

async def get_or_create_by_telegram(conn: asyncpg.Connection, telegram_id: str) -> UserRow:
    row = await conn.fetchrow(_GET_OR_CREATE_SQL, telegram_id)
    # row всегда должен быть
    user = UserRow(id=row["id"], telegram_id=row["telegram_id"])

    # wallet создаём “best-effort” в той же транзакции
    await conn.execute(_CREATE_WALLET_SQL, user.id)
    return user

async def get_by_user_id(conn: asyncpg.Connection, user_id: str) -> Optional[UserRow]:
    row = await conn.fetchrow(
        "SELECT id::text AS id, telegram_id FROM users WHERE id = $1::uuid",
        user_id,
    )
    if not row:
        return None
    return UserRow(id=row["id"], telegram_id=row["telegram_id"])
