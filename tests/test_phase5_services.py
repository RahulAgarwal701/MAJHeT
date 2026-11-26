import email
import io
from email import policy

import pytest
from docx import Document as Docx

from app.config import get_settings
from app.services import application_drafts, interview, mailer
from app.services.application_drafts import (
    application_email_rules,
    draft_application_email,
    find_recipient,
    follow_up_email,
    resume_docx,
    split_email,
)
from app.services.interview import evaluate_answer, evaluate_rules, prep_plan

JOB = {"title": "ML Engineer", "company": "Acme", "description": "Python, PyTorch. Apply: jobs@acme.io"}


# ------------------------------------------------------------------ mailer safety

class FakeSMTP:
    sent: list = []

    def __init__(self, host, port, timeout=None):
        self.host, self.port = host, port

    def __enter__(self):
        return self

    def __exit__(self, *a):
        return False

    def starttls(self):
        pass

    def login(self, u, p):
        self.user = u

    def send_message(self, msg):
        FakeSMTP.sent.append(msg)


@pytest.fixture
def settings(tmp_path, monkeypatch):
    s = get_settings()
    FakeSMTP.sent = []
    monkeypatch.setattr(mailer.smtplib, "SMTP", FakeSMTP)
    monkeypatch.setattr(s, "outbox_dir", str(tmp_path / "outbox"))
    monkeypatch.setattr(s, "email_mode", "dry_run")
    monkeypatch.setattr(s, "smtp_username", None)
    monkeypatch.setattr(s, "smtp_password", None)
    monkeypatch.setattr(s, "smtp_from", None)
    monkeypatch.setattr(s, "email_redirect_to", None)
    return s


MSG = mailer.OutgoingEmail(to="hr@employer.com", subject="Application", body="Hello",
                           attachments=[mailer.Attachment("cv.docx", b"PK..")])


def test_dry_run_is_default_and_writes_eml(settings, tmp_path):
    assert type(settings).model_fields["email_mode"].default == "dry_run"
    r = mailer.send(MSG)
    assert r.mode == "dry_run" and not r.reached_recipient and r.delivered_to is None
    assert FakeSMTP.sent == []
    parsed = email.message_from_bytes(open(r.outbox_file, "rb").read(), policy=policy.default)
    assert parsed["To"] == "hr@employer.com" and parsed["Subject"] == "Application"
    assert [p.get_filename() for p in parsed.iter_attachments()] == ["cv.docx"]


def test_redirect_only_reaches_own_inbox(settings, monkeypatch):
    monkeypatch.setattr(settings, "email_mode", "redirect")
    with pytest.raises(mailer.MailerConfigError, match="EMAIL_REDIRECT_TO"):
        mailer.send(MSG)
    monkeypatch.setattr(settings, "email_redirect_to", "me@mine.com")
    with pytest.raises(mailer.MailerConfigError, match="SMTP_USERNAME"):
        mailer.send(MSG)
    monkeypatch.setattr(settings, "smtp_username", "me@mine.com")
    monkeypatch.setattr(settings, "smtp_password", "app-password")
    r = mailer.send(MSG)
    assert r.mode == "redirect" and r.delivered_to == "me@mine.com" and not r.reached_recipient
    [sent] = FakeSMTP.sent
    assert sent["To"] == "me@mine.com"
    assert sent["Subject"] == "[TEST, would go to hr@employer.com] Application"


def test_live_sends_to_recipient(settings, monkeypatch):
    monkeypatch.setattr(settings, "email_mode", "live")
    monkeypatch.setattr(settings, "smtp_username", "me@mine.com")
    monkeypatch.setattr(settings, "smtp_password", "app-password")
    r = mailer.send(MSG)
    assert r.reached_recipient and FakeSMTP.sent[0]["To"] == "hr@employer.com"
    assert FakeSMTP.sent[0]["From"] == "me@mine.com"


def test_bad_mode_and_bad_address(settings, monkeypatch):
    monkeypatch.setattr(settings, "email_mode", "yolo")
    with pytest.raises(mailer.MailerConfigError):
        mailer.send(MSG)
    monkeypatch.setattr(settings, "email_mode", "dry_run")
    with pytest.raises(mailer.MailerConfigError):
        mailer.send(mailer.OutgoingEmail(to="not-an-email", subject="x", body="y"))


# ------------------------------------------------------------------ drafts

@pytest.mark.parametrize("desc,expected", [
    ("Send your CV to careers@acme.io.", "careers@acme.io"),
    ("Please email your resume to jobs@acme.io", "jobs@acme.io"),
    ("If you'd like to apply for this role, please contact us at hr@curlec.com. Please attach your CV.", "hr@curlec.com"),
    ("Contact noreply@acme.io or privacy@acme.io", None),
    ("Questions? hiring@startup.in; we reply fast", None),
    # Real patterns from career boards that must NOT receive applications:
    ("If you need an accommodation to participate in the application process or to perform your job, please contact hr@rubrik.com.", None),
    ("If you need an alternative method for applying, you may contact us at recruiting_us@druva.com", None),
    ("If you have any questions about the steps mentioned above, write to internship-queries@hackerrank.com", None),
    ("For any data privacy enquiries, please contact: dpo@inmobi.com", None),
    ("We are hiring! Great team. Reach us at team@acme.io", None),
    ("No email here", None),
])
def test_find_recipient(desc, expected):
    assert find_recipient(desc) == expected


def test_rules_email_and_split():
    content = application_email_rules("Priya", JOB, ["Python", "PyTorch"], ["Trained a PyTorch model"])
    subject, body = split_email(content)
    assert subject == "Application for ML Engineer - Priya"
    assert body.startswith("Dear Acme Hiring Team,")
    assert "Python, PyTorch" in body and "- Trained a PyTorch model" in body
    assert body.rstrip().endswith("Priya")


def test_claude_email_honesty_guard(monkeypatch):
    monkeypatch.setattr(application_drafts, "claude_text", lambda *a, **k: "Subject: Hi\n\nI know Python and Kubernetes.\nPriya")
    _, method = draft_application_email("Priya", "", ["Python"], JOB, ["Python"], [])
    assert method == "rules"  # Kubernetes isn't on the resume
    monkeypatch.setattr(application_drafts, "claude_text", lambda *a, **k: "Subject: Hi\n\nI know Python.\nPriya")
    content, method = draft_application_email("Priya", "", ["Python"], JOB, ["Python"], [])
    assert method == "claude" and content.startswith("Subject: Hi")
    monkeypatch.setattr(application_drafts, "claude_text", lambda *a, **k: "Dear team, ...")
    assert draft_application_email("Priya", "", ["Python"], JOB, [], [])[1] == "rules"  # no subject line


def test_follow_up_email():
    subject, body = split_email(follow_up_email("Priya", JOB, 9))
    assert subject == "Following up on my application for ML Engineer"
    assert "9 days ago" in body


def test_resume_docx_structure():
    data = resume_docx("# Priya\npriya@x.com\n\n## Skills\nPython, **SQL**\n## Projects\n- Built X\n- Built Y\n")
    doc = Docx(io.BytesIO(data))
    texts = [(p.style.name, p.text) for p in doc.paragraphs]
    assert texts[0] == ("Title", "Priya")
    assert ("Heading 1", "Skills") in texts and ("Normal", "Python, SQL") in texts
    assert ("List Bullet", "Built Y") in texts


# ------------------------------------------------------------------ interview

def test_prep_plan_focuses_on_job_skills():
    plan = prep_plan({"title": "ML Engineer", "company": "Acme"}, ["Python", "PyTorch"], ["Python"], ["PyTorch"])
    skills = {q["skill"] for q in plan["technical"]}
    assert skills == {"Python", "PyTorch"}
    assert plan["revise_first"] == ["PyTorch"] and plan["strengths_to_highlight"] == ["Python"]
    assert "offline but poorly in production" in plan["scenario"][0]
    assert len(plan["behavioral"]) == 5
    md = interview.plan_markdown({"title": "ML Engineer", "company": "Acme"}, plan)
    assert md.startswith("# Interview prep: ML Engineer at Acme") and "## Behavioral" in md


def test_prep_plan_without_known_skills_uses_generic():
    plan = prep_plan({"title": "SDE", "company": "Google"}, [], [], [])
    assert plan["technical"][0]["skill"] == "General"
    assert "URL shortener" in " ".join(plan["scenario"])


STRONG = ("During my internship at Acme, our checkout API was slow. I profiled it and found an N+1 SQL "
          "query, so I rewrote it with a join and added an index. As a result p95 latency dropped from "
          "900ms to 120ms and error rates fell 40%. I learned to measure before optimising and now I add "
          "query counts to our tests so regressions are caught early in review for every new endpoint.")


def test_evaluate_rules_strong_vs_weak():
    q = "Tell me about a time you improved performance using SQL."
    strong = evaluate_rules(q, STRONG)
    weak = evaluate_rules(q, "I think maybe I made it faster.")
    assert strong.score >= 8 and weak.score <= 3
    assert "Clear situation, action and result" in strong.strengths
    assert "Uses concrete numbers" in strong.strengths
    assert any("Too short" in w for w in weak.weak_areas)
    assert any("Hedging" in w for w in weak.weak_areas)
    assert strong.evaluator == "rules"


def test_tell_me_about_yourself_is_not_star():
    r = evaluate_rules("Tell me about yourself.", "I'm a final-year CS student. " * 12)
    assert not any("STAR" in w for w in r.weak_areas)


def test_evaluate_uses_claude_when_available(monkeypatch):
    fake = interview.AnswerEvaluation(score=7, strengths=["s"], weak_areas=["w"], tips=["t"])
    monkeypatch.setattr(interview, "claude_structured", lambda *a, **k: fake)
    assert evaluate_answer("q?", "a").evaluator == "claude"
    monkeypatch.setattr(interview, "claude_structured", lambda *a, **k: None)
    assert evaluate_answer("q?", "a").evaluator == "rules"
