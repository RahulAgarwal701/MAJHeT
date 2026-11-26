import email
import re
from email import policy
from pathlib import Path

from app.config import get_settings
from tests.test_phase5_api import _cmd, _decide, _outbox, _setup

STATIC = Path(__file__).resolve().parents[1] / "app" / "static"


def test_dashboard_served_and_root_redirects(client):
    r = client.get("/dashboard/")
    assert r.status_code == 200 and "<title>MAJHeT Dashboard</title>" in r.text
    assert client.get("/dashboard/app.js").status_code == 200
    assert client.get("/dashboard/style.css").status_code == 200
    r = client.get("/", follow_redirects=False)
    assert r.status_code == 307 and r.headers["location"] == "/dashboard/"


def test_list_users(client):
    assert client.get("/users").json() == []
    client.post("/users", json={"full_name": "A"})
    client.post("/users", json={"full_name": "B"})
    assert [u["full_name"] for u in client.get("/users").json()] == ["A", "B"]


def test_dashboard_never_renders_data_as_html():
    js = "\n".join(l for l in (STATIC / "app.js").read_text().splitlines() if not l.strip().startswith("//"))
    assert "innerHTML" not in js and "outerHTML" not in js and "insertAdjacentHTML" not in js
    assert "document.write" not in js
    # External links open safely.
    for m in re.finditer(r'target: "_blank"[^}]*', js):
        assert "noopener" in m.group(0)


def test_every_api_path_used_by_dashboard_exists(client):
    js = (STATIC / "app.js").read_text()
    routes = set(client.app.openapi()["paths"])
    used = set(re.findall(r'U\("(/[a-z\-/]+)', js)) | set(re.findall(r'api\("(/[a-z\-]+)', js))
    for path in used:
        candidates = {f"/users/{{user_id}}{path}", path}
        ok = any(re.fullmatch(re.sub(r"\{[^}]+\}", "[^/]+", r), c.replace("{user_id}", "1"))
                 for r in routes for c in candidates)
        assert ok, f"dashboard calls {path} but no route matches"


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
