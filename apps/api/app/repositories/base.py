"""Repository base.

Repositories receive an active asyncpg.Connection that already has the user
JWT bound (see `app.core.deps.db_conn`). They never call into the pool
directly — the dependency layer owns connection lifecycle so RLS is always
enforced.
"""

from __future__ import annotations

from dataclasses import dataclass

import asyncpg


@dataclass(slots=True)
class Repository:
    conn: asyncpg.Connection
