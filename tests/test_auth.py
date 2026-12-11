"""Sign-in: invite-only password login, sessions, the API guard and Google callback handling."""
from datetime import timedelta
from unittest.mock import patch

import pytest

from backend.api import models, security
from backend.api import auth_routes
from backend.core import config

PASSWORD = "correct-horse-battery"


@pytest.fixture
def auth_on(monkeypatch):
    monkeypatch.setattr(config, "AUTH_REQUIRED", True)
    monkeypatch.setattr(config, "COOKIE_SECURE", False)  # TestClient talks plain http
    monkeypatch.delenv("ARVS_API_KEY", raising=False)


@pytest.fixture
def invited(db_session):
    user = models.User(email="alice@example.com", name="Alice",
                       password_hash=security.hash_password(PASSWORD), is_active=True)
    db_session.add(user)
    db_session.commit()
    return user


def _login(client, email="alice@example.com", password=PASSWORD):
    return client.post("/api/auth/login", json={"email": email, "password": password})


def test_password_hash_roundtrip():
    h = security.hash_password(PASSWORD)
    assert h.startswith("scrypt$") and PASSWORD not in h
    assert security.verify_password(PASSWORD, h)
    assert not security.verify_password("wrong-password!!", h)
    assert not security.verify_password(PASSWORD, None)
    assert not security.verify_password(PASSWORD, "garbage")


def test_api_requires_sign_in(client, auth_on):
    assert client.get("/api/evaluations/history").status_code == 401
    assert client.get("/api/health").status_code == 200
    session = client.get("/api/auth/session").json()
    assert session["authenticated"] is False and session["auth_required"] is True


def test_login_session_and_logout(client, auth_on, invited):
    r = _login(client, email="  ALICE@example.com ")
    assert r.status_code == 200
    assert r.json()["user"] == {"email": "alice@example.com", "name": "Alice"}
    cookie = r.headers["set-cookie"].lower()
    assert "httponly" in cookie and "samesite=lax" in cookie

    assert client.get("/api/evaluations/history").status_code == 200
    assert client.get("/api/auth/session").json()["authenticated"] is True

    assert client.post("/api/auth/logout").status_code == 200
    assert client.get("/api/evaluations/history").status_code == 401


def test_wrong_password_and_unknown_user_look_the_same(client, auth_on, invited):
    a = _login(client, password="not-the-password")
    b = _login(client, email="nobody@example.com")
    assert a.status_code == b.status_code == 401
    assert a.json() == b.json()


def test_lockout_after_repeated_failures(client, auth_on, invited, db_session):
    for _ in range(auth_routes.MAX_FAILED_LOGINS):
        assert _login(client, password="not-the-password").status_code == 401
    assert _login(client).status_code == 429  # even the right password waits out the lock
    invited.locked_until = security.utcnow() - timedelta(seconds=1)
    db_session.commit()
    assert _login(client).status_code == 200


def test_disabled_user_cannot_sign_in_or_keep_session(client, auth_on, invited, db_session):
    assert _login(client).status_code == 200
    invited.is_active = False
    db_session.commit()
    assert client.get("/api/evaluations/history").status_code == 401
    assert _login(client).status_code == 401


def test_expired_session_is_rejected(client, auth_on, invited, db_session):
    assert _login(client).status_code == 200
    for s in db_session.query(models.UserSession).all():
        s.expires_at = security.utcnow() - timedelta(minutes=1)
    db_session.commit()
    assert client.get("/api/evaluations/history").status_code == 401


def test_only_token_hash_is_stored(client, auth_on, invited, db_session):
    r = _login(client)
    token = r.cookies.get(security.SESSION_COOKIE) or client.cookies.get(security.SESSION_COOKIE)
    stored = [s.token_hash for s in db_session.query(models.UserSession).all()]
    assert token and token not in stored and len(stored[0]) == 64


def test_cross_site_write_is_blocked(client, auth_on, invited):
    assert _login(client).status_code == 200
    r = client.post("/api/kb/search", json={"query": "x"}, headers={"Origin": "https://evil.example"})
    assert r.status_code == 403
    bad_login = client.post("/api/auth/login", json={"email": "a@b.co", "password": "x"},
                            headers={"Origin": "https://evil.example"})
    assert bad_login.status_code == 403


def test_api_key_still_works_for_scripts(client, auth_on, monkeypatch):
    monkeypatch.setenv("ARVS_API_KEY", "ci-test-key-123")
    assert client.get("/api/evaluations/history", headers={"X-API-KEY": "ci-test-key-123"}).status_code == 200
    assert client.get("/api/evaluations/history", headers={"X-API-KEY": "wrong"}).status_code == 401


def test_google_hidden_until_configured(client, auth_on, monkeypatch):
    monkeypatch.setattr(config, "GOOGLE_CLIENT_ID", "")
    assert client.get("/api/auth/session").json()["google_enabled"] is False
    assert client.get("/api/auth/google/start", follow_redirects=False).status_code == 404


@pytest.fixture
def google_on(monkeypatch):
    monkeypatch.setattr(config, "GOOGLE_CLIENT_ID", "client-id.apps.googleusercontent.com")
    monkeypatch.setattr(config, "GOOGLE_CLIENT_SECRET", "test-secret")
    monkeypatch.setattr(config, "PUBLIC_URL", "https://arvs.example.com")


def _start_google(client):
    r = client.get("/api/auth/google/start", follow_redirects=False)
    assert r.status_code == 302
    loc = r.headers["location"]
    assert loc.startswith(auth_routes.GOOGLE_AUTH_URL)
    assert "code_challenge_method=S256" in loc
    assert "redirect_uri=https%3A%2F%2Farvs.example.com%2Fapi%2Fauth%2Fgoogle%2Fcallback" in loc
    return loc.split("state=")[1].split("&")[0]


def test_google_callback_signs_in_invited_user_and_links_account(client, auth_on, google_on, invited, db_session):
    state = _start_google(client)
    profile = {"sub": "g-123", "email": "Alice@Example.com", "email_verified": True, "name": "Alice G"}
    with patch.object(auth_routes, "_fetch_google_profile", return_value=profile):
        r = client.get(f"/api/auth/google/callback?code=abc&state={state}", follow_redirects=False)
    assert r.status_code == 302 and r.headers["location"] == "/"
    db_session.refresh(invited)
    assert invited.google_sub == "g-123"
    assert client.get("/api/evaluations/history").status_code == 200


def test_google_callback_rejects_uninvited_and_bad_state(client, auth_on, google_on):
    state = _start_google(client)
    profile = {"sub": "g-999", "email": "stranger@example.com", "email_verified": True}
    with patch.object(auth_routes, "_fetch_google_profile", return_value=profile):
        r = client.get(f"/api/auth/google/callback?code=abc&state={state}", follow_redirects=False)
    assert r.headers["location"] == "/?auth_error=not_invited"

    _start_google(client)
    with patch.object(auth_routes, "_fetch_google_profile", return_value=profile) as fetch:
        r = client.get("/api/auth/google/callback?code=abc&state=forged", follow_redirects=False)
    assert r.headers["location"] == "/?auth_error=google_failed"
    fetch.assert_not_called()
    assert client.get("/api/evaluations/history").status_code == 401


def test_google_callback_requires_verified_email(client, auth_on, google_on, invited):
    state = _start_google(client)
    profile = {"sub": "g-123", "email": "alice@example.com", "email_verified": False}
    with patch.object(auth_routes, "_fetch_google_profile", return_value=profile):
        r = client.get(f"/api/auth/google/callback?code=abc&state={state}", follow_redirects=False)
    assert r.headers["location"] == "/?auth_error=google_failed"


def test_manage_users_cli(db_session, monkeypatch, capsys):
    from backend import manage_users
    monkeypatch.setattr(manage_users.database, "SessionLocal", lambda: db_session)
    monkeypatch.setattr(db_session, "close", lambda: None)
    monkeypatch.setattr(manage_users.getpass, "getpass", lambda prompt="": PASSWORD)
    manage_users.main(["add", "Bob@Example.com", "--name", "Bob", "--password"])
    bob = db_session.query(models.User).filter_by(email="bob@example.com").one()
    assert security.verify_password(PASSWORD, bob.password_hash)
    manage_users.main(["disable", "bob@example.com"])
    assert db_session.query(models.User).filter_by(email="bob@example.com").one().is_active is False
    manage_users.main(["list"])
    assert "bob@example.com" in capsys.readouterr().out
