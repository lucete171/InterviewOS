"""Async Postgres pool with per-request RLS context.

Two pools:
  - `user_pool` — connects as the `authenticated` Postgres role; we set the JWT
    on each connection so RLS policies (auth.uid()) take effect.
  - `service_pool` — connects with the service role for workers/admin tasks.
    NEVER use this from a request that is acting on behalf of an end user.
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from typing import AsyncIterator

import asyncpg

from app.core.config import get_settings
from app.core.logging import get_logger

log = get_logger(__name__)

_user_pool: asyncpg.Pool | None = None
_service_pool: asyncpg.Pool | None = None


async def init_pools() -> None:
    global _user_pool, _service_pool
    settings = get_settings()
    dsn = settings.database_pool_url or settings.database_url
    if not dsn:
        log.warning("DATABASE_URL not configured; skipping pool init")
        return

    if _user_pool is None:
        _user_pool = await asyncpg.create_pool(
            dsn=dsn,
            min_size=2,
            max_size=10,
            command_timeout=30,
            statement_cache_size=0,  # required when using pgbouncer transaction mode
        )
        log.info("user_pool_initialized")

    if _service_pool is None:
        _service_pool = await asyncpg.create_pool(
            dsn=dsn,
            min_size=1,
            max_size=4,
            command_timeout=60,
            statement_cache_size=0,
        )
        log.info("service_pool_initialized")


async def close_pools() -> None:
    global _user_pool, _service_pool
    if _user_pool is not None:
        await _user_pool.close()
        _user_pool = None
    if _service_pool is not None:
        await _service_pool.close()
        _service_pool = None


@asynccontextmanager
async def acquire_user_conn(jwt_token: str) -> AsyncIterator[asyncpg.Connection]:
    """Acquire a connection in transaction with RLS context bound to the user JWT.

    Sets `request.jwt.claim.sub` and the role to `authenticated` so that
    `auth.uid()` returns the user's id inside RLS policies.
    """
    if _user_pool is None:
        raise RuntimeError("DB pools not initialized")
    async with _user_pool.acquire() as conn:
        async with conn.transaction():
            await conn.execute("SET LOCAL ROLE authenticated")
            await conn.execute(
                "SELECT set_config('request.jwt.claim.sub', $1, true)",
                # PyJWT decoded the token already; here we trust the caller
                # has extracted `sub`. We pass it as the only thing RLS reads.
                jwt_token,
            )
            yield conn


@asynccontextmanager
async def acquire_service_conn() -> AsyncIterator[asyncpg.Connection]:
    if _service_pool is None:
        raise RuntimeError("DB pools not initialized")
    async with _service_pool.acquire() as conn:
        yield conn
