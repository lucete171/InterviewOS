"""Initial schema + RLS + auth trigger.

Reads the canonical SQL from `infra/supabase/migrations/*.sql`.

Revision ID: 0001_initial
Revises:
Create Date: 2026-05-07
"""
from __future__ import annotations

from pathlib import Path

from alembic import op

revision = "0001_initial"
down_revision = None
branch_labels = None
depends_on = None

MIGRATIONS_DIR = (
    Path(__file__).resolve().parents[3] / "infra" / "supabase" / "migrations"
)
FILES = (
    "0001_initial_schema.sql",
    "0002_rls_policies.sql",
    "0003_auth_trigger_and_storage.sql",
)


def _read(name: str) -> str:
    return (MIGRATIONS_DIR / name).read_text(encoding="utf-8")


def upgrade() -> None:
    for f in FILES:
        op.execute(_read(f))


def downgrade() -> None:
    op.execute(
        """
        drop table if exists external_connections cascade;
        drop table if exists resume_versions cascade;
        drop table if exists weakness_profile cascade;
        drop table if exists session_turns cascade;
        drop table if exists interview_sessions cascade;
        drop table if exists company_profiles cascade;
        drop table if exists chunk_embeddings cascade;
        drop table if exists chunks cascade;
        drop table if exists documents cascade;
        drop table if exists applications cascade;
        drop table if exists profiles cascade;
        drop function if exists public.handle_new_user() cascade;
        drop function if exists set_updated_at() cascade;
        """
    )
