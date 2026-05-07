"""Applications CRUD — minimal stub so the FE can wire up.

Week 3 expands this with company research; for Week 1 we ship list + create.
"""

from __future__ import annotations

import asyncpg
from fastapi import APIRouter, Depends, status

from app.core.deps import auth_context, db_conn
from app.core.errors import Conflict
from app.core.security import AuthContext
from app.models.schemas import (
    ApplicationCreate,
    ApplicationOut,
)

router = APIRouter(prefix="/applications", tags=["applications"])


@router.get("", response_model=list[ApplicationOut])
async def list_applications(
    auth: AuthContext = Depends(auth_context),
    conn: asyncpg.Connection = Depends(db_conn),
) -> list[ApplicationOut]:
    rows = await conn.fetch(
        """
        select id, user_id, company_name, role_title, homepage_url, jd_raw,
               status, created_at, updated_at
        from applications
        where status = 'active'
        order by created_at desc
        """
    )
    return [ApplicationOut(**dict(r)) for r in rows]


@router.post(
    "", response_model=ApplicationOut, status_code=status.HTTP_201_CREATED
)
async def create_application(
    body: ApplicationCreate,
    auth: AuthContext = Depends(auth_context),
    conn: asyncpg.Connection = Depends(db_conn),
) -> ApplicationOut:
    try:
        row = await conn.fetchrow(
            """
            insert into applications (user_id, company_name, role_title, homepage_url, jd_raw)
            values ($1, $2, $3, $4, $5)
            returning id, user_id, company_name, role_title, homepage_url, jd_raw,
                      status, created_at, updated_at
            """,
            auth.user_id,
            body.company_name,
            body.role_title,
            body.homepage_url,
            body.jd_raw,
        )
    except asyncpg.UniqueViolationError as exc:
        raise Conflict("Application with this (company, role) already exists.") from exc
    assert row is not None
    return ApplicationOut(**dict(row))
