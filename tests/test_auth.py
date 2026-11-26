"""Real login: these tests turn the auth bypass off."""

import jwt
import pytest

from app.auth import COOKIE, hash_password, verify_password

@pytest.fixture
def auth_enforced():
    return True  # overrides the conftest default: real login for this module

PW = "correct horse battery"


def _register(client, email="priya@example.com", name="Priya"):
    return client.post("/auth/register", json={"full_name": name, "email": email, "password": PW})


def test_password_hashing():
    h = hash_password(PW)
    assert h.startswith("scrypt$") and PW not in h
    assert verify_password(PW, h) and not verify_password("wrong", h)
    assert hash_password(PW) != h  # salted
    assert not verify_password(PW, None) and not verify_password(PW, "plain")


def test_everything_needs_login(client):
    for method, path in [("get", "/users/1/profile"), ("get", "/jobs"), ("get", "/users/1/approvals"),
                         ("post", "/users/1/commands"), ("get", "/users/1/applications"), ("get", "/auth/me")]:
        r = (client.post(path, json={"text": "Track my applications"}) if method == "post"
             else client.get(path))
        assert r.status_code == 401, (path, r.status_code)
    assert client.get("/health").status_code == 200


def test_register_login_logout_flow(client):
    r = _register(client)
    assert r.status_code == 201 and r.json()["email"] == "priya@example.com"
    assert "password" not in r.text
    cookie = r.cookies.get(COOKIE)
    assert cookie and "httponly" in r.headers["set-cookie"].lower() and "samesite=lax" in r.headers["set-cookie"].lower()
    uid = client.get("/auth/me").json()["id"]
    assert client.get(f"/users/{uid}/approvals").status_code == 200

    client.post("/auth/logout")
    client.cookies.clear()
    assert client.get("/auth/me").status_code == 401

    assert client.post("/auth/login", json={"email": "PRIYA@example.com", "password": "nope-nope"}).status_code == 401
    assert client.post("/auth/login", json={"email": "ghost@example.com", "password": PW}).status_code == 401
    r = client.post("/auth/login", json={"email": "Priya@Example.com", "password": PW})
    assert r.status_code == 200 and client.get("/auth/me").json()["id"] == uid


def test_register_validation_and_duplicates(client):
    assert _register(client).status_code == 201
    assert _register(client, email="PRIYA@example.com").status_code == 409
    assert client.post("/auth/register", json={"full_name": "X", "email": "x@example.com", "password": "short"}).status_code == 422
    assert client.post("/auth/register", json={"full_name": "X", "email": "bad", "password": PW}).status_code == 422


def test_users_cannot_see_each_other(client):
    a = _register(client, "a@example.com", "A").json()["id"]
    client.cookies.clear()
    b = _register(client, "b@example.com", "B").json()["id"]
    # Signed in as B.
    for path in [f"/users/{a}/profile", f"/users/{a}/approvals", f"/users/{a}/applications",
                 f"/users/{a}/documents", f"/users/{a}/runs", f"/users/{a}/email-settings"]:
        assert client.get(path).status_code == 403, path
    assert client.post(f"/users/{a}/commands", json={"text": "Track my applications"}).status_code == 403
    assert client.get(f"/users/{b}/applications").status_code == 200


def test_bearer_token_and_tampering(client):
    r = _register(client)
    token = r.cookies.get(COOKIE)
    client.cookies.clear()
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {token}"}).status_code == 200
    forged = jwt.encode({"sub": "1"}, "not-the-secret-but-long-enough-0123456789abcdef", algorithm="HS256")
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {forged}"}).status_code == 401
    expired = jwt.encode({"sub": "1", "exp": 1}, "test-secret-key-0123456789abcdef0123456789", algorithm="HS256")
    assert client.get("/auth/me", headers={"Authorization": f"Bearer {expired}"}).status_code == 401


def test_claim_existing_profile_by_registering(client):
    # A profile created before accounts existed (no password) can be claimed.
    with client.session_factory() as db:
        from app.models import User
        db.add(User(full_name="Old", email="old@example.com"))
        db.commit()
    r = _register(client, "old@example.com", "Old Name")
    assert r.status_code == 201 and r.json()["full_name"] == "Old Name"


def test_secret_key_file_created_once(tmp_path, monkeypatch):
    from app import auth
    from app.config import get_settings
    monkeypatch.setattr(get_settings(), "secret_key", None)
    monkeypatch.setattr(get_settings(), "secret_key_file", str(tmp_path / ".secret_key"))
    auth.secret_key.cache_clear()
    try:
        k1 = auth.secret_key()
        auth.secret_key.cache_clear()
        assert auth.secret_key() == k1 and len(k1) > 40
        assert oct((tmp_path / ".secret_key").stat().st_mode)[-3:] == "600"
    finally:
        auth.secret_key.cache_clear()
