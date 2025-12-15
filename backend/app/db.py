from __future__ import annotations

import asyncpg
from dataclasses import dataclass
from typing import Optional, Callable, Awaitable

@dataclass(frozen=True)
class DBConfig:
    dsn: str
    min_size: int = 1
    max_size: int = 10
    command_timeout: float = 5.0

async def create_pool(cfg: DBConfig) -> asyncpg.Pool:
    async def _init(conn: asyncpg.Connection) -> None:
        # Никакой “магии”, только полезные дефолты:
        # 1) стабильные таймауты на команду
        await conn.execute("SET statement_timeout TO 5000")  # 5s, можно убрать если не хочешь
        # 2) если захочешь позже: application_name / timezone / etc.

    return await asyncpg.create_pool(
        dsn=cfg.dsn,
        min_size=cfg.min_size,
        max_size=cfg.max_size,
        command_timeout=cfg.command_timeout,
        init=_init,
    )
