from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI, WebSocket, WebSocketDisconnect
from fastapi.responses import JSONResponse

from backend.app.connections import ConnectionManager
from backend.app.tables import TableRegistry, TableCommand
from backend.app.users import UserRegistry
from backend.app.wallets import WalletService

from backend.app.db import DBConfig, create_pool
from backend.app.settings import settings

from backend.app.auth.http import router as auth_router
from backend.app.tables_http import router as tables_router
from backend.app.auth.ws_guard import require_user_id, WSAuthError

from backend.app.table_escrow import TableEscrowService


@asynccontextmanager
async def lifespan(app: FastAPI):
    pool = await create_pool(
        DBConfig(
            dsn=settings.database_url,
            min_size=settings.db_pool_min_size,
            max_size=settings.db_pool_max_size,
            command_timeout=settings.db_command_timeout,
        )
    )

    async with pool.acquire() as conn:
        db = await conn.fetchval("SELECT current_database();")
        print(">>> CONNECTED TO DB:", db, flush=True)

    app.state.db_pool = pool
    app.state.connections = ConnectionManager()
    app.state.tables = TableRegistry(connections=app.state.connections, pool=pool)
    app.state.users = UserRegistry(pool=pool)
    app.state.wallets = WalletService(pool)
    app.state.escrow = TableEscrowService(pool=pool, wallets=app.state.wallets)

    yield

    await pool.close()


app = FastAPI(lifespan=lifespan)
app.include_router(auth_router)
app.include_router(tables_router)

from backend.app.wallet_http import router as wallet_router

app.include_router(wallet_router)


@app.get("/health")
def health():
    return JSONResponse({"ok": True})


@app.websocket("/ws/table/{table_id}")
async def ws_table(ws: WebSocket, table_id: str):
    connections: ConnectionManager = ws.app.state.connections
    tables: TableRegistry = ws.app.state.tables

    try:
        player_id = await require_user_id(ws)
    except WSAuthError:
        await ws.close(code=4401)
        return

    print(f"PLAYER CONNECTED {player_id}", flush=True)

    await connections.connect(table_id, ws, user_id=player_id)

    actor = tables.get(table_id)

    escrow = ws.app.state.escrow
    chips = await escrow.get_table_chips(table_id=table_id, user_id=player_id)

    # join only if player has escrow chips (reconnect). Otherwise spectator.
    if chips > 0:
        await actor.send(TableCommand(type="join", payload={"player_id": player_id, "chips": chips}))

    await actor.send(
        TableCommand(
            type="snapshot",
            payload={"player_id": player_id},
        )
    )

    try:
        while True:
            msg = await ws.receive_json()
            mtype = msg.get("type")

            if mtype == "action":
                # Accept both formats:
                # 1) {"type":"action","payload":{"seat_id":1,"action":"fold","amount":0}}
                # 2) {"type":"action","seat_id":1,"action":"fold","amount":0}
                payload = msg.get("payload") or msg

                seat_id = payload.get("seat_id")
                action = payload.get("action")
                amount = payload.get("amount", 0)

                if seat_id is None or action is None:
                    # don't crash server on malformed client msg
                    await ws.send_json({"type": "error", "payload": {"detail": "missing seat_id/action"}})
                    continue

                await actor.send(
                    TableCommand(
                        type="action",
                        payload={
                            "player_id": player_id,
                            "seat_id": seat_id,
                            "action": action,
                            "amount": amount,
                        },
                    )
                )

            elif mtype == "leave":
                await actor.send(TableCommand(type="leave", payload={"player_id": player_id}))


    except WebSocketDisconnect:

        user_id, remaining = connections.disconnect(table_id, ws)

        # отправляем disconnect в actor ТОЛЬКО если это последний сокет

        if user_id and remaining == 0:
            await actor.send(

                TableCommand(

                    type="disconnect",

                    payload={"player_id": user_id},

                )

            )

