"""Accounts and sessions.

- Passwords are hashed with scrypt (Python standard library) and a per-user salt.
- A signed JWT is kept in an httpOnly, SameSite=Lax cookie, so page scripts can't
  read it and other sites can't send it with cross-site form posts.
- Every /users/{user_id}/... route checks the signed-in user is that user.
"""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone
from functools import lru_cache
from pathlib import Path

import jwt
from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import User

COOKIE = "majhet_session"
SESSION_DAYS = 7
_SCRYPT = {"n": 2**14, "r": 8, "p": 1, "dklen": 32}


def hash_password(password: str) -> str:
    salt = os.urandom(16)
    digest = hashlib.scrypt(password.encode(), salt=salt, **_SCRYPT)
    return "scrypt$" + base64.b64encode(salt).decode() + "$" + base64.b64encode(digest).decode()


def verify_password(password: str, stored: str | None) -> bool:
    if not stored or not stored.startswith("scrypt$"):
        return False
    _, salt_b64, digest_b64 = stored.split("$", 2)
    digest = hashlib.scrypt(password.encode(), salt=base64.b64decode(salt_b64), **_SCRYPT)
    return hmac.compare_digest(digest, base64.b64decode(digest_b64))


@lru_cache
def secret_key() -> str:
    """SECRET_KEY from .env, or a random key kept in .secret_key (gitignored)."""
    configured = get_settings().secret_key
    if configured:
        return configured
    path = Path(get_settings().secret_key_file)
    if path.exists() and path.read_text().strip():
        return path.read_text().strip()
    key = secrets.token_urlsafe(48)
    path.write_text(key)
    try:
        path.chmod(0o600)
    except OSError:
        pass
    return key


def create_token(user_id: int) -> str:
    now = datetime.now(timezone.utc)
    return jwt.encode({"sub": str(user_id), "iat": now, "exp": now + timedelta(days=SESSION_DAYS)},
                      secret_key(), algorithm="HS256")


def _token_from(request: Request) -> str | None:
    if token := request.cookies.get(COOKIE):
        return token
    header = request.headers.get("authorization", "")
    return header[7:] if header.lower().startswith("bearer ") else None


def get_current_user(request: Request, db: Session = Depends(get_db)) -> User:
    token = _token_from(request)
    if not token:
        raise HTTPException(401, "Please log in")
    try:
        payload = jwt.decode(token, secret_key(), algorithms=["HS256"])
        user = db.get(User, int(payload["sub"]))
    except (jwt.PyJWTError, KeyError, ValueError):
        raise HTTPException(401, "Your session has expired. Please log in again")
    if user is None:
        raise HTTPException(401, "Please log in")
    return user


def authorize_path_user(request: Request, current: User = Depends(get_current_user)) -> None:
    """Router-level guard: /users/{user_id}/... must belong to the signed-in user."""
    raw = request.path_params.get("user_id")
    if raw is not None and str(current.id) != str(raw):
        raise HTTPException(403, "You can only access your own data")


def set_session_cookie(response, user_id: int) -> None:
    response.set_cookie(COOKIE, create_token(user_id), max_age=SESSION_DAYS * 86400,
                        httponly=True, samesite="lax", secure=get_settings().cookie_secure, path="/")
