from pathlib import Path

from sqlalchemy import select

from app.db import get_db
from app.main import app
from app.models import AuditLog, Resume
from tests.pdf_util import make_pdf
from tests.test_onboarding_api import PROFILE

PDF = "application/pdf"


def _db(client):
    return next(app.dependency_overrides[get_db]())


def _user(client, email="a@example.com") -> int:
    return client.post("/users", json={"full_name": "A B", "email": email}).json()["id"]


def test_health(client):
    assert client.get("/health").json() == {"status": "ok"}


def test_user_create_get_and_validation(client):
    r = client.post("/users", json={"full_name": "No Email"})
    assert r.status_code == 201 and r.json()["email"] is None
    assert client.get(f"/users/{r.json()['id']}").json()["full_name"] == "No Email"
    assert client.post("/users", json={"full_name": "", "email": "x@y.com"}).status_code == 422
    assert client.post("/users", json={"full_name": "X", "email": "not-an-email"}).status_code == 422
    assert client.get("/users/12345").status_code == 404


def test_profile_defaults_and_cleaning(client):
    uid = _user(client)
    r = client.put(f"/users/{uid}/profile", json={"target_roles": [" SDE ", "SDE", ""]})
    assert r.status_code == 200
    b = r.json()
    assert b["target_roles"] == ["SDE"]
    assert b["experience_level"] == "fresher"
    assert b["salary_currency"] == "INR"
    assert b["company_preferences"] == {"prefer": [], "avoid": [], "target_companies": []}
    assert b["resume_skills"] == []


def test_put_replaces_profile(client):
    uid = _user(client)
    client.put(f"/users/{uid}/profile", json=PROFILE)
    r = client.put(f"/users/{uid}/profile", json={"target_roles": ["Data Scientist"]})
    assert r.json()["target_roles"] == ["Data Scientist"]
    assert r.json()["preferred_locations"] == []  # PUT is a full replace
    assert r.json()["id"] == client.get(f"/users/{uid}/profile").json()["id"]  # same row


def test_profile_field_validation(client):
    uid = _user(client)
    assert client.put(f"/users/{uid}/profile", json={"experience_level": "guru"}).status_code == 422
    assert client.put(f"/users/{uid}/profile", json={"min_salary": -5}).status_code == 422
    client.put(f"/users/{uid}/profile", json=PROFILE)
    assert client.patch(f"/users/{uid}/profile", json={"job_types": ["freelance"]}).status_code == 422
    r = client.patch(f"/users/{uid}/profile", json={"min_salary": None, "company_preferences": {"avoid": ["service-based"]}})
    assert r.status_code == 200
    assert r.json()["min_salary"] is None
    assert r.json()["company_preferences"]["avoid"] == ["service-based"]
    assert client.put("/users/999/profile", json=PROFILE).status_code == 404


def test_pdf_upload_stores_file_and_detail(client):
    uid = _user(client)
    pdf = make_pdf(["Arjun Mehta", "Skills", "Python, LangGraph"])
    r = client.post(f"/users/{uid}/resumes", files={"file": ("../../evil/cv.pdf", pdf, PDF)})
    assert r.status_code == 201, r.text
    rid = r.json()["id"]
    assert r.json()["filename"] == "cv.pdf"  # path traversal stripped
    assert "raw_text" not in r.json()

    detail = client.get(f"/users/{uid}/resumes/{rid}").json()
    assert "Arjun Mehta" in detail["raw_text"]
    assert set(detail["parsed"]["skills"]) >= {"Python", "LangGraph"}

    stored = _db(client).get(Resume, rid)
    path = Path(stored.storage_path)
    assert path.exists() and path.read_bytes() == pdf
    assert path.suffix == ".pdf" and "evil" not in str(path)


def test_upload_errors(client):
    uid = _user(client)
    assert client.post(f"/users/{uid}/resumes", files={"file": ("cv.pdf", b"", PDF)}).status_code == 400
    big = b"%PDF" + b"0" * (5 * 1024 * 1024 + 1)
    assert client.post(f"/users/{uid}/resumes", files={"file": ("cv.pdf", big, PDF)}).status_code == 413
    assert client.post(f"/users/{uid}/resumes", files={"file": ("cv.pdf", b"%PDF-1.4 junk", PDF)}).status_code == 422
    assert client.post("/users/999/resumes", files={"file": ("cv.pdf", make_pdf(["x"]), PDF)}).status_code == 404
    assert client.post(f"/users/{uid}/resumes").status_code == 422  # no file
    assert client.get(f"/users/{uid}/resumes").json() == []  # nothing stored on failures


def test_resume_isolated_between_users(client):
    a, b = _user(client, "a@x.com"), _user(client, "b@x.com")
    rid = client.post(f"/users/{a}/resumes", files={"file": ("cv.pdf", make_pdf(["x"]), PDF)}).json()["id"]
    assert client.get(f"/users/{b}/resumes/{rid}").status_code == 404
    assert client.get(f"/users/{b}/resumes").json() == []
    assert client.get(f"/users/{a}/resumes/9999").status_code == 404


def test_resume_skills_follow_primary(client):
    uid = _user(client)
    client.put(f"/users/{uid}/profile", json=PROFILE)
    client.post(f"/users/{uid}/resumes", files={"file": ("1.pdf", make_pdf(["Java"]), PDF)})
    assert client.get(f"/users/{uid}/profile").json()["resume_skills"] == ["Java"]
    client.post(f"/users/{uid}/resumes", files={"file": ("2.pdf", make_pdf(["Python"]), PDF)})
    assert client.get(f"/users/{uid}/profile").json()["resume_skills"] == ["Python"]


def test_audit_log_records_actions(client):
    uid = _user(client)
    client.put(f"/users/{uid}/profile", json=PROFILE)
    client.patch(f"/users/{uid}/profile", json={"min_salary": 1})
    client.post(f"/users/{uid}/resumes", files={"file": ("cv.pdf", make_pdf(["Python"]), PDF)})
    rows = _db(client).scalars(select(AuditLog).where(AuditLog.user_id == uid).order_by(AuditLog.id)).all()
    assert [r.action for r in rows] == ["user.created", "profile.saved", "profile.updated", "resume.uploaded"]
    assert rows[2].details == {"fields": ["min_salary"]}
    assert rows[3].details == {"skills_found": 1}
