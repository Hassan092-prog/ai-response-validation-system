"""Password hashing, sign-in sessions and the request guard for the web UI.

- Passwords: scrypt from the standard library (no extra dependency), stored as
  "scrypt$n$r$p$salt$hash". Only invited users exist; there is no public sign-up.
- Sessions: a random token in an HttpOnly cookie; only its SHA-256 is stored.
- Guard: every /api/* route needs a signed-in user (or the X-API-KEY for scripts/CI),
  except health and the sign-in routes themselves.
"""
import base64
import hashlib
import hmac
import os
import secrets
from datetime import datetime, timedelta, timezone
from typing import Optional
from urllib.parse import urlparse

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from backend.api import database, models
from backend.core import config

SESSION_COOKIE = "arvs_session"
_SCRYPT_N, _SCRYPT_R, _SCRYPT_P = 2 ** 15, 8, 1
_SCRYPT_MAXMEM = 64 * 1024 * 1024
_SAFE_METHODS = {"GET", "HEAD", "OPTIONS"}
_PUBLIC_PATHS = {"/api/health"}
MIN_PASSWORD_LENGTH = 12


def utcnow() -> datetime:
    """Naive UTC (SQLite stores datetimes without a timezone)."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


def normalize_email(email: str) -> str:
    return (email or "").strip().lower()


# ---------- passwords ----------

def _b64(raw: bytes) -> str:
    return base64.b64encode(raw).decode("ascii")


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(16)
    digest = hashlib.scrypt(
        password.encode("utf-8"), salt=salt, n=_SCRYPT_N, r=_SCRYPT_R, p=_SCRYPT_P,
        maxmem=_SCRYPT_MAXMEM, dklen=32,
    )
    return f"scrypt${_SCRYPT_N}${_SCRYPT_R}${_SCRYPT_P}${_b64(salt)}${_b64(digest)}"


# Used when the account has no password, so a miss takes as long as a real check.
_DUMMY_HASH = hash_password(secrets.token_urlsafe(16))


def verify_password(password: str, stored: Optional[str]) -> bool:
    target = stored or _DUMMY_HASH
    try:
        scheme, n, r, p, salt_b64, hash_b64 = target.split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(hash_b64)
        digest = hashlib.scrypt(
            (password or "").encode("utf-8"), salt=base64.b64decode(salt_b64),
            n=int(n), r=int(r), p=int(p), maxmem=_SCRYPT_MAXMEM, dklen=len(expected),
        )
    except (ValueError, TypeError):
        return False
    return stored is not None and hmac.compare_digest(digest, expected)


# ---------- sessions ----------

def _token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def create_session(db: Session, user: models.User, request: Request) -> str:
    now = utcnow()
    db.query(models.UserSession).filter(models.UserSession.expires_at <= now).delete()
    token = secrets.token_urlsafe(32)
    db.add(models.UserSession(
        token_hash=_token_hash(token),
        user_id=user.id,
        created_at=now,
        expires_at=now + timedelta(days=config.SESSION_DAYS),
        user_agent=(request.headers.get("user-agent") or "")[:300],
    ))
    user.last_login_at = now
    db.commit()
    return token


def set_session_cookie(response, token: str) -> None:
    response.set_cookie(
        SESSION_COOKIE, token,
        max_age=config.SESSION_DAYS * 86400,
        httponly=True, secure=config.COOKIE_SECURE, samesite="lax", path="/",
    )


def clear_session_cookie(response) -> None:
    response.delete_cookie(SESSION_COOKIE, path="/", secure=config.COOKIE_SECURE, httponly=True, samesite="lax")


def end_session(db: Session, request: Request) -> None:
    token = request.cookies.get(SESSION_COOKIE)
    if token:
        db.query(models.UserSession).filter(models.UserSession.token_hash == _token_hash(token)).delete()
        db.commit()


def revoke_user_sessions(db: Session, user: models.User) -> int:
    count = db.query(models.UserSession).filter(models.UserSession.user_id == user.id).delete()
    db.commit()
    return count


def current_user(request: Request, db: Session) -> Optional[models.User]:
    token = request.cookies.get(SESSION_COOKIE)
    if not token:
        return None
    row = (
        db.query(models.UserSession)
        .filter(models.UserSession.token_hash == _token_hash(token),
                models.UserSession.expires_at > utcnow())
        .first()
    )
    if not row:
        return None
    user = db.get(models.User, row.user_id)
    return user if user and user.is_active else None


# ---------- request guard ----------

def _valid_api_key(request: Request) -> bool:
    expected = os.getenv("ARVS_API_KEY", "").strip()
    provided = (request.headers.get("X-API-KEY") or "").strip()
    return bool(expected and provided and hmac.compare_digest(provided, expected))


def same_origin(request: Request) -> bool:
    """Blocks cross-site form posts that carry the cookie (on top of SameSite=Lax)."""
    origin = request.headers.get("origin")
    if not origin:
        return True
    allowed = {request.headers.get("host", "")}
    if config.PUBLIC_URL:
        allowed.add(urlparse(config.PUBLIC_URL).netloc)
    return urlparse(origin).netloc in allowed


def require_user(request: Request, db: Session = Depends(database.get_db)) -> None:
    """App-wide dependency: applies to every API route."""
    path = request.url.path
    if not config.AUTH_REQUIRED or path in _PUBLIC_PATHS or path.startswith("/api/auth/"):
        return None
    if _valid_api_key(request):
        return None
    user = current_user(request, db)
    if user is None:
        raise HTTPException(status_code=401, detail="Sign in required.")
    if request.method not in _SAFE_METHODS and not same_origin(request):
        raise HTTPException(status_code=403, detail="Cross-site request blocked.")
    request.state.user = user
    return None
