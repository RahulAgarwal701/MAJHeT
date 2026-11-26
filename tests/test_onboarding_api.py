import io

from docx import Document

PROFILE = {
    "target_roles": ["AI/ML Engineer", "SDE", "Data Scientist", "AI Agent Engineer"],
    "preferred_locations": ["India", "Bangalore", "Hyderabad", "Remote"],
    "experience_level": "fresher",
    "preferred_skills": ["Python", "Java", "SQL", "Machine Learning", "LangGraph", "RAG", "FastAPI"],
    "job_types": ["Internship", "full-time"],
    "min_salary": 600000,
    "company_preferences": {"prefer": ["product-based"]},
}


def _docx(text: str) -> bytes:
    doc = Document()
    for line in text.splitlines():
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()


def _user(client) -> int:
    r = client.post("/users", json={"full_name": "Priya Sharma", "email": "priya@example.com"})
    assert r.status_code == 201
    return r.json()["id"]


def test_full_onboarding_flow(client):
    uid = _user(client)

    r = client.put(f"/users/{uid}/profile", json=PROFILE)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["job_types"] == ["internship", "full_time"]
    assert body["company_preferences"]["prefer"] == ["product-based"]

    files = {"file": ("resume.docx", _docx("Priya Sharma\nSkills\nPython, PyTorch, Docker"), "application/vnd.openxmlformats-officedocument.wordprocessingml.document")}
    r = client.post(f"/users/{uid}/resumes", files=files)
    assert r.status_code == 201, r.text
    assert "PyTorch" in r.json()["parsed"]["skills"]

    r = client.get(f"/users/{uid}/profile")
    assert set(r.json()["resume_skills"]) >= {"Python", "PyTorch", "Docker"}

    r = client.patch(f"/users/{uid}/profile", json={"min_salary": 800000, "preferred_locations": ["Remote", " Remote "]})
    assert r.status_code == 200, r.text
    assert r.json()["min_salary"] == 800000
    assert r.json()["preferred_locations"] == ["Remote"]
    assert r.json()["target_roles"] == PROFILE["target_roles"]


def test_new_resume_becomes_primary(client):
    uid = _user(client)
    mime = "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
    for name in ("a.docx", "b.docx"):
        client.post(f"/users/{uid}/resumes", files={"file": (name, _docx("Python"), mime)})
    resumes = client.get(f"/users/{uid}/resumes").json()
    assert [r["is_primary"] for r in resumes] == [False, True]


def test_validation_errors(client):
    uid = _user(client)
    assert client.post("/users", json={"full_name": "X", "email": "priya@example.com"}).status_code == 409
    assert client.put(f"/users/{uid}/profile", json={**PROFILE, "job_types": ["freelance"]}).status_code == 422
    assert client.patch(f"/users/{uid}/profile", json={"min_salary": 1}).status_code == 404
    r = client.post(f"/users/{uid}/resumes", files={"file": ("cv.txt", b"hello", "text/plain")})
    assert r.status_code == 415
    assert client.get("/users/999/profile").status_code == 404
