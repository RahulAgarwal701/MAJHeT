import email
import io
from email import policy
from pathlib import Path

import pytest
from docx import Document as Docx

from app.config import get_settings
from app.services import mailer
from tests.pdf_util import make_pdf
from tests.test_phase5_services import FakeSMTP

RESUME = ["Priya Sharma", "priya@example.com +91 98765 43210", "Projects",
          "Trained a PyTorch image classifier in Python", "Built a Java inventory app with SQL",
          "Skills", "Python, Java, SQL, PyTorch, Git"]
JOBS = [
    ("ML Engineer", "Acme", "Requirements:\nPython, PyTorch and Machine Learning\nTo apply, send your resume to careers@acme.io"),
    ("Backend SDE", "Globex", "Requirements:\nJava, SQL and Spring Boot. Apply on our website."),
]


@pytest.fixture
def smtp(monkeypatch):
    FakeSMTP.sent = []
    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    return FakeSMTP


def _setup(client):
    uid = client.post("/users", json={"full_name": "Priya Sharma", "email": "p@example.com"}).json()["id"]
    client.put(f"/users/{uid}/profile", json={"target_roles": ["AI/ML Engineer", "SDE"], "experience_level": "fresher"})
    client.post(f"/users/{uid}/resumes", files={"file": ("cv.pdf", make_pdf(RESUME), "application/pdf")})
    ids = [client.post("/jobs", json={"title": t, "company": c, "description": d}).json()["id"] for t, c, d in JOBS]
    return uid, ids


def _cmd(client, uid, text):
    r = client.post(f"/users/{uid}/commands", json={"text": text})
    assert r.status_code == 201, r.text
    return r.json()


def _decide(client, uid, approval_id, decision="approved"):
    r = client.post(f"/users/{uid}/approvals/{approval_id}/decision", json={"decision": decision})
    assert r.status_code == 200, r.text
    return r.json()


def _outbox():
    p = Path(get_settings().outbox_dir)
    return sorted(p.glob("*.eml")) if p.exists() else []


def _prepare_top2(client, uid):
    run = _cmd(client, uid, "Analyze the job descriptions and prepare application emails for the top 2")
    assert run["status"] == "awaiting_approval", run["summary"]
    return run


def test_prepare_drafts_and_waits_for_approval(client, smtp):
    uid, (acme, globex) = _setup(client)
    run = _prepare_top2(client, uid)
    prep = next(r for r in run["results"] if r["intent"] == "prepare_application")
    apps = {a["job_id"]: a for a in prep["data"]["applications"]}
    assert apps[acme]["recipient_email"] == "careers@acme.io"      # found in the posting
    assert apps[globex]["recipient_email"] is None                 # website-only
    summaries = [p["summary"] for p in run["pending_approvals"]]
    assert any("email it to careers@acme.io [dry run" in s for s in summaries)
    assert any("you'll get the apply link" in s for s in summaries)

    a = client.get(f"/users/{uid}/applications/{apps[acme]['application_id']}").json()
    assert a["status"] == "pending_approval"
    assert a["email_draft"].startswith("Subject: Application for ML Engineer - Priya Sharma")
    assert "Machine Learning" not in a["email_draft"]               # not on the resume
    assert a["resume_draft"].startswith("# Priya Sharma")
    assert _outbox() == [] and smtp.sent == []                     # nothing sent before approval


def test_approve_in_dry_run_saves_eml_and_does_not_submit(client, smtp):
    uid, (acme, globex) = _setup(client)
    run = _prepare_top2(client, uid)
    for p in run["pending_approvals"]:
        done = _decide(client, uid, p["id"])
    assert done["status"] == "completed"
    assert smtp.sent == []
    [eml] = _outbox()
    msg = email.message_from_bytes(eml.read_bytes(), policy=policy.default)
    assert msg["To"] == "careers@acme.io"
    assert msg["Subject"] == "Application for ML Engineer - Priya Sharma"
    [att] = list(msg.iter_attachments())
    assert att.get_filename() == "Priya Sharma - Resume.docx"
    assert Docx(io.BytesIO(att.get_content())).paragraphs[0].text == "Priya Sharma"

    apps = {a["job_id"]: a for a in client.get(f"/users/{uid}/applications").json()}
    assert apps[acme]["status"] == "approved" and apps[acme]["submitted_at"] is None
    assert apps[acme]["deliveries"][0]["mode"] == "dry_run"
    assert apps[globex]["status"] == "approved" and apps[globex]["deliveries"] == []
    by_target = {e["application_id"]: e for e in done["execution"]}
    assert by_target[apps[globex]["id"]]["manual_apply_url"] is None or "apply" in by_target[apps[globex]["id"]]["reason"].lower()
    assert "0 sent" in done["summary"]
    # Approving the application approves the drafts it used.
    docs = client.get(f"/users/{uid}/documents?job_id={acme}").json()
    assert {d["kind"]: d["status"] for d in docs} == {"application_email": "approved", "resume": "approved"}


def test_reject_sends_nothing(client, smtp, monkeypatch):
    monkeypatch.setattr(get_settings(), "email_mode", "live")
    monkeypatch.setattr(get_settings(), "smtp_username", "me@mine.com")
    monkeypatch.setattr(get_settings(), "smtp_password", "pw")
    uid, _ = _setup(client)
    run = _prepare_top2(client, uid)
    for p in run["pending_approvals"]:
        _decide(client, uid, p["id"], "rejected")
    assert smtp.sent == [] and _outbox() == []
    assert {a["status"] for a in client.get(f"/users/{uid}/applications").json()} == {"declined_by_user"}


def test_redirect_mode_only_reaches_own_inbox(client, smtp, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "email_mode", "redirect")
    monkeypatch.setattr(s, "email_redirect_to", "priya.test@mine.com")
    monkeypatch.setattr(s, "smtp_username", "priya.test@mine.com")
    monkeypatch.setattr(s, "smtp_password", "pw")
    uid, (acme, _) = _setup(client)
    run = _prepare_top2(client, uid)
    for p in run["pending_approvals"]:
        _decide(client, uid, p["id"])
    assert [m["To"] for m in smtp.sent] == ["priya.test@mine.com"]
    assert smtp.sent[0]["Subject"].startswith("[TEST, would go to careers@acme.io]")
    acme_app = next(a for a in client.get(f"/users/{uid}/applications").json() if a["job_id"] == acme)
    assert acme_app["status"] == "approved"  # a test send is not a submission


def test_live_mode_submits_after_approval(client, smtp, monkeypatch):
    s = get_settings()
    monkeypatch.setattr(s, "email_mode", "live")
    monkeypatch.setattr(s, "smtp_username", "me@mine.com")
    monkeypatch.setattr(s, "smtp_password", "pw")
    uid, (acme, _) = _setup(client)
    run = _cmd(client, uid, f"Apply to job {acme}")
    assert smtp.sent == []
    [p] = run["pending_approvals"]
    done = _decide(client, uid, p["id"])
    assert [m["To"] for m in smtp.sent] == ["careers@acme.io"]
    app = client.get(f"/users/{uid}/applications").json()[0]
    assert app["status"] == "submitted" and app["submitted_at"]
    assert "1 sent" in done["summary"]


def test_smtp_failure_is_reported_not_submitted(client, monkeypatch):
    class Boom(FakeSMTP):
        def login(self, u, p):
            raise mailer.smtplib.SMTPAuthenticationError(535, b"bad password")

    monkeypatch.setattr(mailer.smtplib, "SMTP", Boom)
    s = get_settings()
    monkeypatch.setattr(s, "email_mode", "live")
    monkeypatch.setattr(s, "smtp_username", "me@mine.com")
    monkeypatch.setattr(s, "smtp_password", "wrong")
    uid, (acme, _) = _setup(client)
    [p] = _cmd(client, uid, f"Apply to job {acme}")["pending_approvals"]
    done = _decide(client, uid, p["id"])
    assert done["status"] == "completed"
    assert "Could not send" in done["execution"][0]["reason"]
    app = client.get(f"/users/{uid}/applications").json()[0]
    assert app["status"] == "approved" and "error" in app["deliveries"][0]


def test_website_only_job_reapply_with_recipient(client, smtp):
    uid, (_, globex) = _setup(client)
    [p] = _cmd(client, uid, f"Apply to job {globex}")["pending_approvals"]
    app_id = p["target_id"]
    # Can't change the address while the approval is pending...
    assert client.patch(f"/users/{uid}/applications/{app_id}", json={"recipient_email": "jobs@globex.com"}).status_code == 409
    _decide(client, uid, p["id"], "rejected")
    # ...but can after declining, then ask again.
    r = client.patch(f"/users/{uid}/applications/{app_id}", json={"recipient_email": "jobs@globex.com"})
    assert r.status_code == 200 and r.json()["recipient_email"] == "jobs@globex.com"
    [p2] = _cmd(client, uid, f"Apply to job {globex}")["pending_approvals"]
    assert "email it to jobs@globex.com" in p2["summary"]
    _decide(client, uid, p2["id"])
    [eml] = _outbox()
    assert email.message_from_bytes(eml.read_bytes(), policy=policy.default)["To"] == "jobs@globex.com"


def test_pending_applications_are_not_redrafted(client):
    uid, (acme, _) = _setup(client)
    first = _cmd(client, uid, f"Apply to job {acme}")
    second = _cmd(client, uid, f"Apply to job {acme}")
    assert len(first["pending_approvals"]) == 1
    assert second["pending_approvals"] == []  # still waiting on the first approval
    assert "No applications to prepare" in second["summary"]


def test_follow_up_flow(client, smtp):
    uid, (acme, globex) = _setup(client)
    [p] = _cmd(client, uid, f"Apply to job {acme}")["pending_approvals"]
    _decide(client, uid, p["id"])
    app_id = p["target_id"]
    # Record that it was submitted (e.g. after sending for real), then follow up.
    client.patch(f"/users/{uid}/applications/{app_id}", json={"status": "submitted"})
    run = _cmd(client, uid, "Prepare a follow-up email.")
    assert run["status"] == "awaiting_approval"
    [fp] = run["pending_approvals"]
    assert fp["action"] == "send_follow_up" and "careers@acme.io" in fp["summary"]
    _decide(client, uid, fp["id"])
    subjects = [email.message_from_bytes(e.read_bytes(), policy=policy.default)["Subject"] for e in _outbox()]
    assert "Following up on my application for ML Engineer" in subjects
    docs = client.get(f"/users/{uid}/documents?kind=follow_up_email").json()
    assert docs[0]["status"] == "approved"
    assert [d["kind"] for d in client.get(f"/users/{uid}/applications/{app_id}").json()["deliveries"]] == ["application", "follow_up"]


def test_follow_up_without_address_is_draft_only(client):
    uid, (_, globex) = _setup(client)
    [p] = _cmd(client, uid, f"Apply to job {globex}")["pending_approvals"]
    _decide(client, uid, p["id"])
    client.patch(f"/users/{uid}/applications/{p['target_id']}", json={"status": "submitted"})
    run = _cmd(client, uid, "Prepare a follow-up email.")
    assert run["status"] == "completed" and run["pending_approvals"] == []
    assert "send it yourself" in run["summary"]


def test_follow_up_needs_a_submitted_application(client):
    uid, _ = _setup(client)
    res = _cmd(client, uid, "Prepare a follow-up email.")["results"][0]
    assert res["status"] == "needs_input"


def test_interview_prep_commands(client):
    uid, (acme, _) = _setup(client)
    g = _cmd(client, uid, "Prepare me for a Google SDE interview.")["results"][0]
    assert g["status"] == "done" and "SDE at Google" in g["message"]
    doc = client.get(f"/users/{uid}/documents/{g['data']['document_id']}").json()
    assert doc["kind"] == "interview_plan" and "URL shortener" in doc["content"]

    j = _cmd(client, uid, f"Interview prep for job {acme}")["results"][0]
    assert j["data"]["plan"]["revise_first"] == ["Machine Learning"]
    assert {q["skill"] for q in j["data"]["plan"]["technical"]} >= {"Python", "PyTorch"}

    assert _cmd(client, uid, "Help me prepare for interviews")["results"][0]["status"] == "needs_input"


def test_answer_evaluator_endpoint(client):
    uid, (acme, _) = _setup(client)
    r = client.post(f"/users/{uid}/interview/evaluate", json={
        "question": "Tell me about a time you improved performance using SQL.",
        "answer": "During my internship our API was slow. I profiled it, rewrote an N+1 SQL query and added an "
                  "index. As a result latency dropped from 900ms to 120ms, which improved checkout conversion. "
                  "I learned to measure first.", "job_id": acme})
    assert r.status_code == 200
    body = r.json()
    assert body["evaluator"] == "rules" and 0 <= body["score"] <= 10 and body["strengths"]
    assert client.post(f"/users/{uid}/interview/evaluate", json={"question": "Why us?", "answer": "x", "job_id": 999}).status_code == 404


def test_applications_api_scoping_and_status_rules(client):
    uid, (acme, _) = _setup(client)
    other = client.post("/users", json={"full_name": "X", "email": "x@example.com"}).json()["id"]
    [p] = _cmd(client, uid, f"Apply to job {acme}")["pending_approvals"]
    app_id = p["target_id"]
    assert client.get(f"/users/{other}/applications/{app_id}").status_code == 404
    assert client.patch(f"/users/{other}/applications/{app_id}", json={"notes": "x"}).status_code == 404
    assert client.get(f"/users/{other}/applications").json() == []
    # Approval-only statuses can't be set by hand.
    assert client.patch(f"/users/{uid}/applications/{app_id}", json={"status": "approved"}).status_code == 422
    assert client.patch(f"/users/{uid}/applications/{app_id}", json={"recipient_email": "bad"}).status_code == 422
    r = client.patch(f"/users/{uid}/applications/{app_id}", json={"notes": "Referred by Asha"})
    assert r.json()["notes"] == "Referred by Asha"
    assert len(client.get(f"/users/{uid}/applications?status=pending_approval").json()) == 1


def test_email_settings_never_expose_secrets(client, monkeypatch):
    uid, _ = _setup(client)
    monkeypatch.setattr(get_settings(), "smtp_password", "super-secret")
    monkeypatch.setattr(get_settings(), "smtp_username", "me@mine.com")
    body = client.get(f"/users/{uid}/email-settings").json()
    assert body["mode"] == "dry_run" and body["smtp_configured"] is True
    assert "super-secret" not in str(body)
