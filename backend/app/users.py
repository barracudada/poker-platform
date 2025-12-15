from dataclasses import dataclass
import asyncpg


@dataclass
class User:
    user_id: str
    telegram_id: str


class UserRegistry:
    def __init__(self, pool: asyncpg.Pool):
        self.pool = pool

    async def get_or_create_by_telegram(self, telegram_id: str) -> User:
        print(">>> USER REGISTRY HIT", telegram_id, flush=True)
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                """
                INSERT INTO users (id, telegram_id, created_at)
                VALUES (gen_random_uuid(), $1, NOW())
                ON CONFLICT (telegram_id)
                DO UPDATE SET telegram_id = users.telegram_id
                RETURNING id;
                """,
                telegram_id,
            )

            print("UPSERT RETURNED:", row["id"], flush=True)

            await conn.execute(
                """
                INSERT INTO wallets (user_id, balance, created_at)
                VALUES ($1, 0, NOW())
                ON CONFLICT (user_id) DO NOTHING;
                """,
                row["id"],
            )

            if row is None:
                row = await conn.fetchrow(
                    """
                    SELECT id
                    FROM users
                    WHERE telegram_id = $1;
                    """,
                    telegram_id,
                )

            return User(
                user_id=str(row["id"]),
                telegram_id=telegram_id
            )
