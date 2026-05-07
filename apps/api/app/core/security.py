"""Supabase JWT verification.

Supabase issues RS256 JWTs signed with keys exposed at:
  {SUPABASE_URL}/auth/v1/.well-known/jwks.json

We cache the JWKS for 10 minutes, refresh on key-id miss, and never trust the
token without verifying the signature, audience, and expiry.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from typing import Any

import httpx
import jwt
from jwt import PyJWKClient, PyJWKClientError

from app.core.config import get_settings
from app.core.errors import NotAuthenticated

_JWKS_CACHE: dict[str, Any] = {"client": None, "fetched_at": 0.0}
_JWKS_TTL_SECONDS = 600


@dataclass(slots=True, frozen=True)
class AuthContext:
    user_id: str
    email: str | None
    raw_token: str
    claims: dict[str, Any]


def _get_jwks_client() -> PyJWKClient:
    settings = get_settings()
    if not settings.supabase_jwks_url:
        raise NotAuthenticated("Supabase URL is not configured.")

    now = time.time()
    cached = _JWKS_CACHE["client"]
    if cached is not None and now - _JWKS_CACHE["fetched_at"] < _JWKS_TTL_SECONDS:
        return cached  # type: ignore[return-value]

    client = PyJWKClient(settings.supabase_jwks_url, cache_keys=True, lifespan=600)
    _JWKS_CACHE["client"] = client
    _JWKS_CACHE["fetched_at"] = now
    return client


def verify_token(token: str) -> AuthContext:
    settings = get_settings()
    if not token:
        raise NotAuthenticated("Missing bearer token.")

    try:
        signing_key = _get_jwks_client().get_signing_key_from_jwt(token).key
        claims = jwt.decode(
            token,
            signing_key,
            algorithms=["RS256"],
            audience=settings.supabase_jwt_aud,
            options={"require": ["exp", "sub"]},
        )
    except (jwt.InvalidTokenError, PyJWKClientError, httpx.HTTPError) as exc:
        raise NotAuthenticated(f"Token verification failed: {exc}") from exc

    sub = claims.get("sub")
    if not sub:
        raise NotAuthenticated("Token missing subject.")

    return AuthContext(
        user_id=str(sub),
        email=claims.get("email"),
        raw_token=token,
        claims=claims,
    )
