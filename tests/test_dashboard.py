import email
from email import policy
from pathlib import Path

from app.config import get_settings
from tests.test_phase5_api import _cmd, _decide, _outbox, _setup



def test_web_app_served_with_spa_fallback(client):
    from fastapi.testclient import TestClient
    from app.main import app
    web = TestClient(app)
    dist = Path(__file__).resolve().parents[1] / "app" / "frontend_dist"
    if not (dist / "index.html").exists():
        import pytest
        pytest.skip("frontend not built")
    for path in ["/", "/login", "/jobs", "/companies", "/approvals?x=1", "/some/deep/link"]:
        r = web.get(path)
        assert r.status_code == 200 and '<div id="root">' in r.text, path
    assert web.get("/favicon.svg").headers["content-type"].startswith("image/svg")
    asset = next((dist / "assets").glob("*.js")).name
    assert web.get(f"/assets/{asset}").status_code == 200
    # API paths never fall through to the web app.
    assert web.get("/api/jobs/999999").status_code == 404
    assert web.get("/api/nope").status_code == 404
    assert web.get("/api/health").json() == {"status": "ok"}
    assert "root:" not in web.get("/..%2F..%2Fetc/passwd").text
    r = web.get("/dashboard/", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/"


def test_editing_pending_application_email_sends_the_edit(client):
    uid, (acme, _) = _setup(client)
    [p] = _cmd(client, uid, f"Apply to job {acme}")["pending_approvals"]
    app = client.get(f"/users/{uid}/applications/{p['target_id']}").json()
    edited = "Subject: My own subject\n\nHello Acme, this is my edited email.\nPriya Sharma\n"
    new = client.put(f"/users/{uid}/documents/{app['email_document_id']}", json={"content": edited}).json()
    after = client.get(f"/users/{uid}/applications/{p['target_id']}").json()
    assert after["email_document_id"] == new["id"] and after["email_draft"] == edited
    _decide(client, uid, p["id"])
    [eml] = _outbox()
    msg = email.message_from_bytes(eml.read_bytes(), policy=policy.default)
    assert msg["Subject"] == "My own subject"
    assert "this is my edited email" in msg.get_body(("plain",)).get_content()
    # The edited version is the one marked approved; the original stays a draft.
    assert client.get(f"/users/{uid}/documents/{new['id']}").json()["status"] == "approved"
    assert client.get(f"/users/{uid}/documents/{app['email_document_id']}").json()["status"] == "draft"


def test_editing_after_submission_does_not_rewrite_history(client, monkeypatch):
    uid, (acme, _) = _setup(client)
    [p] = _cmd(client, uid, f"Apply to job {acme}")["pending_approvals"]
    _decide(client, uid, p["id"])
    app = client.get(f"/users/{uid}/applications/{p['target_id']}").json()
    client.put(f"/users/{uid}/documents/{app['email_document_id']}", json={"content": "Subject: x\n\nlater edit"})
    assert client.get(f"/users/{uid}/applications/{p['target_id']}").json()["email_document_id"] == app["email_document_id"]


def test_editing_pending_follow_up_sends_the_edit(client):
    uid, (acme, _) = _setup(client)
    [p] = _cmd(client, uid, f"Apply to job {acme}")["pending_approvals"]
    _decide(client, uid, p["id"])
    client.patch(f"/users/{uid}/applications/{p['target_id']}", json={"status": "submitted"})
    [fp] = _cmd(client, uid, "Prepare a follow-up email.")["pending_approvals"]
    new = client.put(f"/users/{uid}/documents/{fp['target_id']}",
                     json={"content": "Subject: Quick follow-up\n\nEdited follow-up.\nPriya"}).json()
    pending = client.get(f"/users/{uid}/approvals").json()
    assert pending[0]["target_id"] == new["id"]
    _decide(client, uid, fp["id"])
    subjects = [email.message_from_bytes(e.read_bytes(), policy=policy.default)["Subject"] for e in _outbox()]
    assert "Quick follow-up" in subjects


def test_jobs_filters(client):
    a = client.post("/jobs", json={"title": "A", "company": "X", "description": "Python developer role here"}).json()
    client.post("/jobs", json={"title": "B", "company": "Y", "description": "Java developer role here!!"}).json()
    assert [j["title"] for j in client.get(f"/jobs?ids={a['id']}").json()] == ["A"]
    assert len(client.get("/jobs?source=manual,pasted").json()) == 2
    assert client.get("/jobs?source=greenhouse").json() == []
    assert client.get("/jobs?ids=1,x").status_code == 422


def test_every_api_call_in_the_web_app_has_a_route(client):
    """Cross-check frontend/src/api/client.ts against the backend's real routes."""
    import re as _re
    src = (Path(__file__).resolve().parents[1] / "frontend" / "src" / "api" / "client.ts").read_text()
    routes = set(client.app.openapi()["paths"])
    calls = set(_re.findall(r'request<[^>]+>\(\s*"(/[^"?]+)', src))
    calls |= {"/users/{user_id}" + p for p in _re.findall(r'u\(id, `?"?(/[a-z\-/${}A-Za-z]+)', src)}
    assert len(calls) > 15
    for path in calls:
        norm = _re.sub(r"\$\{[^}]+\}", "X", path).split("?")[0]
        ok = any(_re.fullmatch(_re.sub(r"\{[^}]+\}", "[^/]+", r.removeprefix("/api")), norm.replace("{user_id}", "1"))
                 for r in routes)
        assert ok, f"web app calls {path} but the API has no such route"
