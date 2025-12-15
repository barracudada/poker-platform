from fastapi import APIRouter, Request
from pydantic import BaseModel
import uuid

router = APIRouter()


class WalletApplyRequest(BaseModel):
    user_id: str
    delta: int
    reason: str
    ref: str | None = None
    idempotency_key: str | None = None


@router.post("/wallet/apply")
async def wallet_apply(req: WalletApplyRequest, request: Request):
    wallets = request.app.state.wallets

    # 🔥 КРИТИЧНО — всегда иметь ключ
    idem_key = req.idempotency_key or str(uuid.uuid4())

    bal = await wallets.apply_delta(
        user_id=req.user_id,
        delta=req.delta,
        reason=req.reason,
        ref=req.ref,
        idempotency_key=idem_key,
    )

    return {
        "balance": bal,
        "idempotency_key": idem_key,  # полезно для дебага
    }
