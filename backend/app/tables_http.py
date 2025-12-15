from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field

from backend.app.auth.http_guard import require_user_id_from_auth_header
from backend.app.tables import TableCommand
from backend.app.wallets import InsufficientFunds


router = APIRouter()


class BuyInIn(BaseModel):
    amount: int = Field(..., gt=0)
    idempotency_key: str | None = None


class CashOutIn(BaseModel):
    amount: int = Field(..., gt=0)
    idempotency_key: str | None = None


async def _guard_single_table(request: Request, user_id: str, target_table_id: str) -> None:
    """
    Enforce: one user can have chips only at one table at a time.
    Allows rebuy at the same table.
    """
    pool = request.app.state.db_pool
    async with pool.acquire() as conn:
        row = await conn.fetchrow(
            """
            SELECT table_id, chips
            FROM table_balances
            WHERE user_id = $1::uuid
              AND chips > 0
              AND table_id <> $2
            LIMIT 1
            """,
            user_id,
            target_table_id,
        )
        if row:
            raise HTTPException(
                status_code=409,
                detail=f"player already seated at table {row['table_id']}",
            )


def _namespaced_idem(op: str, table_id: str, client_key: str | None) -> str:
    """
    Prevent collisions across tables because table_ledger.idempotency_key is globally unique.
    - If client supplies key, we namespace by op + table_id.
    - If not, generate uuid.
    """
    if client_key:
        return f"{op}:{table_id}:{client_key}"
    return f"{op}:{table_id}:{uuid.uuid4()}"


@router.post("/tables/{table_id}/buyin")
async def table_buyin(
    table_id: str,
    payload: BuyInIn,
    request: Request,
    user_id: str = Depends(require_user_id_from_auth_header),
):
    # 🔴 one-table-per-user invariant
    await _guard_single_table(request, user_id=user_id, target_table_id=table_id)

    escrow = request.app.state.escrow
    tables = request.app.state.tables

    idem = _namespaced_idem("buyin", table_id, payload.idempotency_key)

    try:
        res = await escrow.buyin(
            table_id=table_id,
            user_id=user_id,
            amount=payload.amount,
            idem=idem,
        )
    except InsufficientFunds:
        raise HTTPException(status_code=409, detail="insufficient funds")

    # After commit: seat or sync stack
    actor = tables.get(table_id)
    await actor.send(
        TableCommand(type="join", payload={"player_id": user_id, "chips": res.table_chips})
    )

    return {
        "ok": True,
        "idempotency_key": idem,
        "table_chips": res.table_chips,
        "wallet_balance": res.wallet_balance,
    }


@router.post("/tables/{table_id}/cashout")
async def table_cashout(
    table_id: str,
    payload: CashOutIn,
    request: Request,
    user_id: str = Depends(require_user_id_from_auth_header),
):
    # 🔴 one-table-per-user invariant (cashout only from your active table)
    # If you have chips at a different table, cashout here should be blocked.
    await _guard_single_table(request, user_id=user_id, target_table_id=table_id)

    escrow = request.app.state.escrow
    idem = _namespaced_idem("cashout", table_id, payload.idempotency_key)

    try:
        res = await escrow.cashout(
            table_id=table_id,
            user_id=user_id,
            amount=payload.amount,
            idem=idem,
        )
    except Exception as e:
        from backend.app.table_escrow import InsufficientTableChips
        if isinstance(e, InsufficientTableChips):
            raise HTTPException(status_code=409, detail="insufficient table chips")
        raise

    return {
        "ok": True,
        "idempotency_key": idem,
        "table_chips": res.table_chips,
        "wallet_balance": res.wallet_balance,
    }
