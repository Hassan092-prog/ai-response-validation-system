"""Sign-in routes: email/password, Google (OpenID Connect), session status and sign-out.

Invite-only: a person can sign in only if their email is already in the users table
(added with `python -m backend.manage_users add`). Google sign-in links to that row the
first time, by verified email.
"""
import base64
import hashlib
import secrets
from datetime import timedelta
from urllib.parse import urlencode

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse, RedirectResponse
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from backend.api import database, models
from backend.api import security
from backend.core import config
from backend.core.config import logger

router = APIRouter(prefix="/api/auth", tags=["auth"])

MAX_FAILED_LOGINS = 5
LOCKOUT = timedelta(minutes=15)

GOOGLE_AUTH_URL = "https://accounts.google.com/o/oauth2/v2/auth"
GOOGLE_TOKEN_URL = "https://oauth2.googleapis.com/token"
GOOGLE_USERINFO_URL = "https://openidconnect.googleapis.com/v1/userinfo"
OAUTH_COOKIE = "arvs_oauth"
OAUTH_COOKIE_PATH = "/api/auth/google"


class LoginRequest(BaseModel):
    email: str = Field(..., max_length=320)
    password: str = Field(..., max_length=1024)


def google_enabled() -> bool:
    return bool(config.GOOGLE_CLIENT_ID and config.GOOGLE_CLIENT_SECRET and config.PUBLIC_URL)


def _google_redirect_uri() -> str:
    return f"{config.PUBLIC_URL}/api/auth/google/callback"


def user_out(user: models.User) -> dict:
    return {"email": user.email, "name": user.name or user.email.split("@")[0]}


@router.get("/session")
def session_status(request: Request, db: Session = Depends(database.get_db)):
    """Always 200: tells the UI whether to show the app or the sign-in page."""
    info = {"auth_required": config.AUTH_REQUIRED, "google_enabled": google_enabled()}
    if not config.AUTH_REQUIRED:
        return {**info, "authenticated": True, "user": None}
    user = security.current_user(request, db)
    return {**info, "authenticated": user is not None, "user": user_out(user) if user else None}


@router.post("/login")
def login(body: LoginRequest, request: Request, db: Session = Depends(database.get_db)):
    if not security.same_origin(request):
        raise HTTPException(status_code=403, detail="Cross-site request blocked.")
    email = security.normalize_email(body.email)
    user = db.query(models.User).filter(models.User.email == email).first()
    now = security.utcnow()

    if user and user.locked_until and user.locked_until > now:
        raise HTTPException(status_code=429, detail="Too many failed attempts. Try again in a few minutes.")

    ok = security.verify_password(body.password, user.password_hash if user else None)
    if not user or not user.is_active or not ok:
        if user:
            user.failed_logins = (user.failed_logins or 0) + 1
            if user.failed_logins >= MAX_FAILED_LOGINS:
                user.locked_until = now + LOCKOUT
                user.failed_logins = 0
                logger.warning(f"Sign-in locked for 15 minutes after repeated failures (user id {user.id}).")
            db.commit()
        raise HTTPException(status_code=401, detail="Incorrect email or password.")

    user.failed_logins = 0
    user.locked_until = None
    token = security.create_session(db, user, request)
    response = JSONResponse({"authenticated": True, "user": user_out(user)})
    security.set_session_cookie(response, token)
    logger.info(f"User id {user.id} signed in with a password.")
    return response


@router.post("/logout")
def logout(request: Request, db: Session = Depends(database.get_db)):
    if not security.same_origin(request):
        raise HTTPException(status_code=403, detail="Cross-site request blocked.")
    security.end_session(db, request)
    response = JSONResponse({"authenticated": False})
    security.clear_session_cookie(response)
    return response


# ---------- Google ----------

def _b64url(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).rstrip(b"=").decode("ascii")


def _fail(reason: str) -> RedirectResponse:
    response = RedirectResponse(f"/?auth_error={reason}", status_code=302)
    response.delete_cookie(OAUTH_COOKIE, path=OAUTH_COOKIE_PATH)
    return response


@router.get("/google/start")
def google_start():
    if not google_enabled():
        raise HTTPException(status_code=404, detail="Google sign-in is not configured.")
    state = secrets.token_urlsafe(32)
    verifier = secrets.token_urlsafe(64)
    params = {
        "client_id": config.GOOGLE_CLIENT_ID,
        "redirect_uri": _google_redirect_uri(),
        "response_type": "code",
        "scope": "openid email profile",
        "state": state,
        "code_challenge": _b64url(hashlib.sha256(verifier.encode("ascii")).digest()),
        "code_challenge_method": "S256",
        "prompt": "select_account",
    }
    response = RedirectResponse(f"{GOOGLE_AUTH_URL}?{urlencode(params)}", status_code=302)
    response.set_cookie(
        OAUTH_COOKIE, f"{state}.{verifier}", max_age=600,
        httponly=True, secure=config.COOKIE_SECURE, samesite="lax", path=OAUTH_COOKIE_PATH,
    )
    return response


def _fetch_google_profile(code: str, verifier: str) -> dict:
    """Code -> tokens -> userinfo. Talks to Google directly over TLS with our client secret."""
    with httpx.Client(timeout=10) as client:
        token_resp = client.post(GOOGLE_TOKEN_URL, data={
            "code": code,
            "client_id": config.GOOGLE_CLIENT_ID,
            "client_secret": config.GOOGLE_CLIENT_SECRET,
            "redirect_uri": _google_redirect_uri(),
            "grant_type": "authorization_code",
            "code_verifier": verifier,
        })
        token_resp.raise_for_status()
        access_token = token_resp.json().get("access_token")
        if not access_token:
            raise ValueError("no access token")
        info_resp = client.get(GOOGLE_USERINFO_URL, headers={"Authorization": f"Bearer {access_token}"})
        info_resp.raise_for_status()
        return info_resp.json()


@router.get("/google/callback")
def google_callback(request: Request, code: str = "", state: str = "", error: str = "",
                    db: Session = Depends(database.get_db)):
    if not google_enabled():
        return _fail("google_unavailable")
    if error:
        return _fail("google_cancelled")
    cookie = request.cookies.get(OAUTH_COOKIE, "")
    expected_state, _, verifier = cookie.partition(".")
    if not code or not state or not expected_state or not secrets.compare_digest(state, expected_state):
        return _fail("google_failed")

    try:
        profile = _fetch_google_profile(code, verifier)
    except (httpx.HTTPError, ValueError) as exc:
        logger.warning(f"Google sign-in failed during token exchange: {type(exc).__name__}")
        return _fail("google_failed")

    sub = str(profile.get("sub") or "")
    email = security.normalize_email(profile.get("email", ""))
    if not sub or not email or profile.get("email_verified") is not True:
        return _fail("google_failed")

    user = db.query(models.User).filter(models.User.google_sub == sub).first()
    if user is None:
        user = db.query(models.User).filter(models.User.email == email).first()
        if user is not None and user.google_sub and user.google_sub != sub:
            user = None
    if user is None or not user.is_active:
        logger.info("Google sign-in refused: account is not on the invite list.")
        return _fail("not_invited")

    if not user.google_sub:
        user.google_sub = sub
    if not user.name and profile.get("name"):
        user.name = str(profile["name"])[:200]
    token = security.create_session(db, user, request)
    response = RedirectResponse("/", status_code=302)
    response.delete_cookie(OAUTH_COOKIE, path=OAUTH_COOKIE_PATH)
    security.set_session_cookie(response, token)
    logger.info(f"User id {user.id} signed in with Google.")
    return response
