"""Authentication dependency — validates NextAuth session tokens.

NextAuth (on the frontend) stores sessions in the shared PostgreSQL
``sessions`` table.  This dependency reads that table to authenticate
backend API requests.

The frontend sends the session token as a cookie (``next-auth.session-token``)
or as a Bearer token in the Authorization header.
"""

from __future__ import annotations

import logging

from fastapi import Depends, HTTPException, Request

logger = logging.getLogger(__name__)

from db.engine import async_session
from db.crud import get_valid_session, get_github_token_for_user
from db.models import User


async def get_current_user(request: Request) -> User:
    """FastAPI dependency that returns the authenticated User or raises 401."""
    token = _extract_token(request)
    if not token:
        raise HTTPException(status_code=401, detail="Not authenticated")

    try:
        async with async_session() as db:
            session = await get_valid_session(db, token)
            if session is None:
                raise HTTPException(status_code=401, detail="Invalid or expired session")
            return session.user
    except HTTPException:
        raise
    except Exception as e:
        logger.exception("Error in get_current_user")
        raise HTTPException(status_code=500, detail=str(e))


async def get_github_token(request: Request) -> str:
    """Return the user's GitHub access token or raise 401."""
    user = await get_current_user(request)
    async with async_session() as db:
        token = await get_github_token_for_user(db, user.id)
    if not token:
        raise HTTPException(status_code=401, detail="No GitHub token found")
    return token


def _extract_token(request: Request) -> str | None:
    """Extract session token from cookie or Authorization header."""
    # NextAuth sets a cookie named "next-auth.session-token"
    token = request.cookies.get("next-auth.session-token")
    if token:
        return token

    # Also check __Secure- prefixed cookie (HTTPS)
    token = request.cookies.get("__Secure-next-auth.session-token")
    if token:
        return token

    # Fallback: Bearer token in Authorization header
    auth_header = request.headers.get("Authorization", "")
    if auth_header.startswith("Bearer "):
        return auth_header[7:]

    return None
