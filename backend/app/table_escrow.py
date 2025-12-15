from __future__ import annotations

from dataclasses import dataclass
import asyncpg

from backend.app.wallets import WalletService, InsufficientFunds


class InsufficientTableChips(Exception):
    pass


@dataclass(frozen=True)
class EscrowResult:
    table_chips: int
    wallet_balance: int | None = None


class TableEscrowService:
    def __init__(self, pool: asyncpg.Pool, wallets: WalletService):
        self.pool = pool
        self.wallets = wallets

    async def get_table_chips(self, table_id: str, user_id: str) -> int:
        async with self.pool.acquire() as conn:
            chips = await conn.fetchval(
                "SELECT chips FROM table_balances WHERE table_id=$1 AND user_id=$2::uuid",
                table_id, user_id,
            )
            return int(chips or 0)

    async def buyin(self, table_id: str, user_id: str, amount: int, idem: str) -> EscrowResult:
        """
        Atomic:
          table_ledger gate (buyin)
          wallet debit
          table credit
        Idempotent: both ledgers get deterministic derived keys.
        """
        table_idem = f"{idem}:table"
        wallet_idem = f"{idem}:wallet"

        async with self.pool.acquire() as conn:
            async with conn.transaction():
                # 1) table ledger gate
                res = await conn.execute(
                    """
                    INSERT INTO table_ledger (table_id, user_id, delta, reason, ref, idempotency_key)
                    VALUES ($1, $2::uuid, $3, 'buyin', $4, $5)
                    ON CONFLICT (idempotency_key) DO NOTHING
                    """,
                    table_id, user_id, amount, f"table:{table_id}", table_idem,
                )

                if res.endswith("0"):
                    # already applied -> return current table chips (and wallet bal optional)
                    chips = await conn.fetchval(
                        "SELECT chips FROM table_balances WHERE table_id=$1 AND user_id=$2::uuid",
                        table_id, user_id,
                    )
                    wb = await conn.fetchval("SELECT balance FROM wallets WHERE user_id=$1", user_id)
                    return EscrowResult(table_chips=int(chips or 0), wallet_balance=int(wb or 0))

                # 2) wallet debit
                wallet_balance, _ = await self.wallets.apply_delta_tx(
                    conn=conn,
                    user_id=user_id,
                    delta=-amount,
                    reason="buyin",
                    ref=f"table:{table_id}",
                    idempotency_key=wallet_idem,
                )

                # 3) table credit
                await conn.execute(
                    """
                    INSERT INTO table_balances (table_id, user_id, chips, updated_at)
                    VALUES ($1, $2::uuid, $3, NOW())
                    ON CONFLICT (table_id, user_id)
                    DO UPDATE SET chips = table_balances.chips + EXCLUDED.chips,
                                  updated_at = NOW()
                    """,
                    table_id, user_id, amount,
                )

                chips = await conn.fetchval(
                    "SELECT chips FROM table_balances WHERE table_id=$1 AND user_id=$2::uuid",
                    table_id, user_id,
                )
                return EscrowResult(table_chips=int(chips or 0), wallet_balance=int(wallet_balance))

    async def cashout(self, table_id: str, user_id: str, amount: int, idem: str) -> EscrowResult:
        """
        Atomic:
          table_ledger gate (cashout)
          table debit (non-negative)
          wallet credit
        Idempotent safely (table gate blocks repeating the debit).
        """
        table_idem = f"{idem}:table"
        wallet_idem = f"{idem}:wallet"

        async with self.pool.acquire() as conn:
            async with conn.transaction():
                # 1) table ledger gate
                res = await conn.execute(
                    """
                    INSERT INTO table_ledger (table_id, user_id, delta, reason, ref, idempotency_key)
                    VALUES ($1, $2::uuid, $3, 'cashout', $4, $5)
                    ON CONFLICT (idempotency_key) DO NOTHING
                    """,
                    table_id, user_id, -amount, f"table:{table_id}", table_idem,
                )

                if res.endswith("0"):
                    chips = await conn.fetchval(
                        "SELECT chips FROM table_balances WHERE table_id=$1 AND user_id=$2::uuid",
                        table_id, user_id,
                    )
                    wb = await conn.fetchval("SELECT balance FROM wallets WHERE user_id=$1", user_id)
                    return EscrowResult(table_chips=int(chips or 0), wallet_balance=int(wb or 0))

                # 2) table debit (db-level non-negative)
                row = await conn.fetchrow(
                    """
                    UPDATE table_balances
                    SET chips = chips - $3, updated_at = NOW()
                    WHERE table_id=$1 AND user_id=$2::uuid AND chips >= $3
                    RETURNING chips
                    """,
                    table_id, user_id, amount,
                )
                if not row:
                    raise InsufficientTableChips()

                # 3) wallet credit
                wallet_balance, _ = await self.wallets.apply_delta_tx(
                    conn=conn,
                    user_id=user_id,
                    delta=amount,
                    reason="cashout",
                    ref=f"table:{table_id}",
                    idempotency_key=wallet_idem,
                )

                return EscrowResult(table_chips=int(row["chips"]), wallet_balance=int(wallet_balance))
