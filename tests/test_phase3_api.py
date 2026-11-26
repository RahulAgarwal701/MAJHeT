from tests.pdf_util import make_pdf
from tests.test_planner import MAIN_EXAMPLE

PDF = "application/pdf"
RESUME_LINES = [
    "Priya Sharma", "priya@example.com +91 98765 43210",
    "Projects",
    "Built a Java inventory app with SQL",
    "Trained a PyTorch image classifier in Python",
    "Skills", "Python, Java, SQL, PyTorch, Git",
]
JOBS = [
    ("ML Engineer", "Acme", "Requirements:\nPython, PyTorch and Machine Learning\nNice to have:\nDocker"),
    ("Backend SDE", "Globex", "Requirements:\nJava, SQL and Spring Boot\n2+ years experience"),
    ("Data Scientist", "Initech", "Requirements:\nPython, SQL, Pandas, scikit-learn, Statistics"),
]


def _setup(client, with_resume=True, jobs=JOBS):
    uid = client.post("/users", json={"full_name": "Priya", "email": "p@example.com"}).json()["id"]
    client.put(f"/users/{uid}/profile", json={"target_roles": ["AI/ML Engineer", "SDE"],
                                              "experience_level": "fresher",
                                              "preferred_skills": ["Python"]})
    if with_resume:
        r = client.post(f"/users/{uid}/resumes", files={"file": ("cv.pdf", make_pdf(RESUME_LINES), PDF)})
        assert r.status_code == 201
    job_ids = []
    for title, company, desc in jobs:
        r = client.post("/jobs", json={"title": title, "company": company, "description": desc})
        assert r.status_code == 201, r.text
        job_ids.append(r.json()["id"])
    return uid, job_ids


def _cmd(client, uid, text):
    r = client.post(f"/users/{uid}/commands", json={"text": text})
    assert r.status_code == 201, r.text
    return r.json()


def _by_intent(run, intent):
    return next(r for r in run["results"] if r["intent"] == intent)


# ------------------------------------------------------------------ jobs

def test_add_job_validation_and_duplicates(client):
    body = {"title": "SDE", "company": "Co", "description": "Python and SQL backend role, 0-1 years"}
    r = client.post("/jobs", json=body)
    assert r.status_code == 201 and r.json()["source"] == "manual"
    assert client.post("/jobs", json=body).status_code == 409
    assert client.post("/jobs", json={**body, "description": "short"}).status_code == 422
    assert client.get(f"/jobs/{r.json()['id']}").json()["title"] == "SDE"
    assert client.get("/jobs/999").status_code == 404
    assert len(client.get("/jobs").json()) == 1


# ------------------------------------------------------------------ full pipeline

def test_main_example_pipeline_end_to_end(client):
    uid, (acme, globex, initech) = _setup(client)
    run = _cmd(client, uid, MAIN_EXAMPLE.replace("top 5", "top 2"))
    # Phase 5: the top 2 applications are drafted and wait for approval.
    assert run["status"] == "awaiting_approval", run
    assert [p["action"] for p in run["pending_approvals"]] == ["submit_application"] * 2

    analysis = _by_intent(run, "analyze_jd")
    assert analysis["status"] == "done"
    ranking = analysis["data"]["ranking"]
    assert [r["job_id"] for r in ranking] == [acme, globex, initech]
    # Acme 66.7 (2/3 required, no Docker), Globex 63.3 (2/3, but wants 2+ years), Initech 60.0 (2/4)
    assert [r["fit_score"] for r in ranking] == [66.7, 63.3, 60.0]
    assert ranking[0]["missing_required"] == ["Machine Learning"]
    assert "Best fit: ML Engineer at Acme" in analysis["message"]

    gap = _by_intent(run, "skill_gap")
    assert gap["data"]["jobs_considered"] == [acme, globex]  # top 2 from this run's ranking
    assert gap["data"]["gaps"][0]["priority"] == "high"
    plan_doc = client.get(f"/users/{uid}/documents/{gap['data']['document_id']}").json()
    assert plan_doc["kind"] == "learning_plan" and plan_doc["status"] == "draft"
    assert "# Learning plan across 2 jobs" in plan_doc["content"]

    tailor = _by_intent(run, "tailor_resume")
    drafts = tailor["data"]["drafts"]
    assert [d["job_id"] for d in drafts] == [acme, globex]
    assert all(d["method"] == "rules" for d in drafts)
    doc = client.get(f"/users/{uid}/documents/{drafts[0]['document_id']}").json()
    assert doc["kind"] == "resume" and doc["status"] == "draft" and doc["version"] == 1
    assert "targeting the ML Engineer role at Acme" in doc["content"]
    assert "Machine Learning" not in doc["content"]  # never invents missing skills
    assert drafts[0]["not_added_missing_skills"] == ["Machine Learning"]

    analyses = client.get(f"/users/{uid}/analyses").json()
    assert len(analyses) == 3 and {a["company"] for a in analyses} == {"Acme", "Globex", "Initech"}
    assert len(client.get(f"/users/{uid}/analyses?job_id={acme}").json()) == 1


def test_documented_command_analyze_pasted_jd(client):
    uid, _ = _setup(client, jobs=[])
    jd = "We need a Python developer with FastAPI and PostgreSQL. Docker is a plus."
    run = _cmd(client, uid, f"Analyze this job description: {jd}")
    res = _by_intent(run, "analyze_jd")
    assert res["status"] == "done"
    row = res["data"]["ranking"][0]
    assert set(row["missing_required"]) == {"PostgreSQL", "FastAPI"}
    assert row["missing_nice_to_have"] == ["Docker"]
    assert client.get(f"/jobs/{row['job_id']}").json()["source"] == "pasted"
    # Same JD again reuses the job instead of duplicating it.
    run2 = _cmd(client, uid, f"Analyze this job description: {jd}")
    assert _by_intent(run2, "analyze_jd")["data"]["ranking"][0]["job_id"] == row["job_id"]


def test_tailor_for_specific_job_and_versions(client):
    uid, (acme, globex, _) = _setup(client)
    r1 = _by_intent(_cmd(client, uid, f"Tailor my resume for job {globex}"), "tailor_resume")
    r2 = _by_intent(_cmd(client, uid, f"Tailor my resume for job {globex}"), "tailor_resume")
    assert [d["job_id"] for d in r1["data"]["drafts"]] == [globex]
    assert r1["data"]["drafts"][0]["version"] == 1 and r2["data"]["drafts"][0]["version"] == 2


def test_skill_gap_uses_latest_analyses_across_runs(client):
    uid, (acme, _, _) = _setup(client)
    _cmd(client, uid, "Analyze the job descriptions")
    res = _by_intent(_cmd(client, uid, "What are my skill gaps?"), "skill_gap")
    assert res["status"] == "done"
    assert len(res["data"]["jobs_considered"]) == 3
    skills = [g["skill"] for g in res["data"]["gaps"]]
    assert "Machine Learning" in skills and "Spring Boot" in skills


def test_needs_input_cases(client):
    uid, _ = _setup(client, with_resume=False, jobs=[])
    run = _cmd(client, uid, "Analyze the job descriptions, find my skill gaps and tailor my resume")
    statuses = {r["intent"]: r["status"] for r in run["results"]}
    assert statuses == {"analyze_jd": "needs_input", "skill_gap": "needs_input",
                        "tailor_resume": "needs_input"}
    assert "Upload your resume" in _by_intent(run, "tailor_resume")["message"]


def test_profile_skills_used_without_resume(client):
    uid, _ = _setup(client, with_resume=False)
    res = _by_intent(_cmd(client, uid, "Analyze the job descriptions"), "analyze_jd")
    assert res["data"]["warnings"] and "No resume uploaded" in res["data"]["warnings"][0]


# ------------------------------------------------------------------ draft review

def test_draft_review_edit_approve_flow(client):
    uid, (acme, _, _) = _setup(client)
    drafts = _by_intent(_cmd(client, uid, f"Tailor my resume for job {acme}"), "tailor_resume")["data"]["drafts"]
    d1 = drafts[0]["document_id"]

    # Edit creates a new version and keeps the original.
    r = client.put(f"/users/{uid}/documents/{d1}", json={"content": "# Priya\nEdited by me\n"})
    assert r.status_code == 201
    d2 = r.json()
    assert d2["version"] == 2 and d2["parent_id"] == d1 and d2["created_by"] == "user"
    assert client.get(f"/users/{uid}/documents/{d1}").json()["content"] != d2["content"]

    listed = client.get(f"/users/{uid}/documents?kind=resume&job_id={acme}").json()
    assert [d["version"] for d in listed] == [2, 1]

    assert client.post(f"/users/{uid}/documents/{d2['id']}/decision", json={"decision": "approved"}).json()["status"] == "approved"
    assert client.post(f"/users/{uid}/documents/{d2['id']}/decision", json={"decision": "rejected"}).status_code == 409

    # Approving another version supersedes the previously approved one.
    client.post(f"/users/{uid}/documents/{d1}/decision", json={"decision": "approved"})
    assert client.get(f"/users/{uid}/documents/{d2['id']}").json()["status"] == "rejected"
    assert [d["id"] for d in client.get(f"/users/{uid}/documents?status=approved").json()] == [d1]


def test_documents_scoped_to_user(client):
    uid, (acme, _, _) = _setup(client)
    other = client.post("/users", json={"full_name": "X", "email": "x@example.com"}).json()["id"]
    doc = _by_intent(_cmd(client, uid, f"Tailor my resume for job {acme}"), "tailor_resume")["data"]["drafts"][0]["document_id"]
    assert client.get(f"/users/{other}/documents/{doc}").status_code == 404
    assert client.put(f"/users/{other}/documents/{doc}", json={"content": "x"}).status_code == 404
    assert client.post(f"/users/{other}/documents/{doc}/decision", json={"decision": "approved"}).status_code == 404
    assert client.get(f"/users/{other}/documents").json() == []
    assert client.post(f"/users/{uid}/documents/{doc}/decision", json={"decision": "maybe"}).status_code == 422


def test_requirements_cached_on_job(client):
    uid, (acme, _, _) = _setup(client)
    _cmd(client, uid, f"Analyze job {acme}")
    with client.session_factory() as db:
        from app.models import Job
        assert db.get(Job, acme).raw["requirements"]["required_skills"]
