from __future__ import annotations

from dataclasses import dataclass
from typing import Optional

import asyncpg


class InsufficientFunds(Exception):
    pass


@dataclass(frozen=True)
class Wallet:
    user_id: str
    balance: int


class WalletService:
    def __init__(self, pool: asyncpg.Pool):
        self.pool = pool

    async def get(self, user_id: str) -> Wallet:
        async with self.pool.acquire() as conn:
            row = await conn.fetchrow(
                "SELECT user_id, balance FROM wallets WHERE user_id = $1",
                user_id,
            )
            if not row:
                await conn.execute(
                    "INSERT INTO wallets (user_id, balance) VALUES ($1, 0) ON CONFLICT DO NOTHING",
                    user_id,
                )
                return Wallet(user_id=user_id, balance=0)

            return Wallet(user_id=row["user_id"], balance=row["balance"])

    # ✅ NEW — tx-aware method
    async def apply_delta_tx(
        self,
        conn: asyncpg.Connection,
        user_id: str,
        delta: int,
        reason: str,
        ref: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> tuple[int, bool]:
        """
        returns: (balance, applied)

        applied=False means:
        idempotency conflict -> operation already executed
        """

        result = await conn.execute(
            """
            INSERT INTO wallet_ledger (user_id, delta, reason, ref, idempotency_key)
            VALUES ($1, $2, $3, $4, $5)
            ON CONFLICT (idempotency_key) DO NOTHING
            """,
            user_id,
            delta,
            reason,
            ref,
            idempotency_key,
        )

        # retry detected
        if result.endswith("0"):
            bal = await conn.fetchval(
                "SELECT balance FROM wallets WHERE user_id = $1",
                user_id,
            )
            return int(bal), False

        # debit with overdraft protection
        if delta < 0:
            row = await conn.fetchrow(
                """
                UPDATE wallets
                SET balance = balance + $2
                WHERE user_id = $1
                AND balance + $2 >= 0
                RETURNING balance
                """,
                user_id,
                delta,
            )

            if not row:
                raise InsufficientFunds()

            return int(row["balance"]), True

        # credit
        row = await conn.fetchrow(
            """
            UPDATE wallets
            SET balance = balance + $2
            WHERE user_id = $1
            RETURNING balance
            """,
            user_id,
            delta,
        )

        return int(row["balance"]), True

    # wrapper for non-transactional callers
    async def apply_delta(
        self,
        user_id: str,
        delta: int,
        reason: str,
        ref: Optional[str] = None,
        idempotency_key: Optional[str] = None,
    ) -> int:
        async with self.pool.acquire() as conn:
            async with conn.transaction():
                bal, _ = await self.apply_delta_tx(
                    conn=conn,
                    user_id=user_id,
                    delta=delta,
                    reason=reason,
                    ref=ref,
                    idempotency_key=idempotency_key,
                )
                return bal
