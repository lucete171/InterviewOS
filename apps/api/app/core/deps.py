"""FastAPI dependencies: auth context + DB connections."""

from __future__ import annotations

from typing import AsyncIterator

import asyncpg
from fastapi import Depends, Header

from app.core.db import acquire_user_conn
from app.core.errors import NotAuthenticated
from app.core.security import AuthContext, verify_token


async def auth_context(
    authorization: str | None = Header(default=None),
) -> AuthContext:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise NotAuthenticated("Missing or malformed Authorization header.")
    token = authorization.split(" ", 1)[1].strip()
    return verify_token(token)


async def db_conn(
    auth: AuthContext = Depends(auth_context),
) -> AsyncIterator[asyncpg.Connection]:
    """Yield an asyncpg connection with the user's JWT bound for RLS."""
    async with acquire_user_conn(auth.user_id) as conn:
        yield conn
