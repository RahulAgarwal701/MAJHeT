from datetime import datetime, timedelta, timezone

from app.services import discovery
from app.services.job_sources import FoundJob, GreenhouseSource, LeverSource
from tests.test_phase5_api import _cmd, _decide, _setup

NOW = datetime.now(timezone.utc)


def _seed_board_jobs(client):
    rows = [
        FoundJob("greenhouse", "acme:1", "Software Engineer Intern", "Acme", "Bengaluru", "https://x/1",
                 "Python. To apply, send your resume to jobs@acme.io", posted_at=NOW),
        FoundJob("greenhouse", "acme:2", "Senior Staff Engineer", "Acme", "Pune", "https://x/2", "Go", posted_at=NOW),
        FoundJob("greenhouse", "acme:3", "Sales Manager", "Acme", "Berlin", "https://x/3", "Sales", posted_at=NOW),
        FoundJob("lever", "beta:1", "Machine Learning Engineer", "Beta", "Remote", "https://y/1", "PyTorch",
                 posted_at=NOW - timedelta(days=1), remote=True),
    ]
    with client.session_factory() as db:
        for f in rows:
            discovery._upsert(db, f, NOW)
        db.commit()


def test_companies_lists_boards_with_counts(client, monkeypatch):
    monkeypatch.setattr(discovery, "get_sources", lambda: [GreenhouseSource("acme"), LeverSource("beta"), LeverSource("empty")])
    _seed_board_jobs(client)
    rows = {c["key"]: c for c in client.get("/companies").json()}
    acme = rows["greenhouse:acme"]
    assert acme["name"] == "Acme" and acme["careers_url"] == "https://job-boards.greenhouse.io/acme"
    assert (acme["open_roles"], acme["india_roles"], acme["tech_roles"]) == (3, 2, 1)  # "Senior Staff Engineer" names no tech role
    assert acme["apply_by_email"] == ["jobs@acme.io"]
    assert rows["lever:beta"]["careers_url"] == "https://jobs.lever.co/beta"
    assert rows["lever:empty"]["open_roles"] == 0 and rows["lever:empty"]["status"] == "not_fetched_yet"
    # Default (no profile in bypass mode): tech roles, any location, fresher level -> intern + ML engineer.
    assert acme["roles_for_you"] == 1 and acme["top_roles_for_you"][0]["title"] == "Software Engineer Intern"


def test_stats(client):
    uid, (acme, globex) = _setup(client)
    run = _cmd(client, uid, "Analyze the job descriptions and prepare application emails for the top 2")
    s = client.get(f"/users/{uid}/stats").json()
    assert s["pending_approvals"] == 2 and s["applications"] == {"pending_approval": 2}
    assert s["jobs_analysed"] == 2 and s["runs"] == 1 and s["drafts_to_review"] >= 4
    assert s["best_fit"] >= s["average_fit"] > 0
    assert sum(b["jobs"] for b in s["fit_distribution"]) == 2
    assert {g["skill"] for g in s["top_gaps"]} >= {"Machine Learning", "Spring Boot"}
    assert s["recent_activity"][0]["action"]
    for p in run["pending_approvals"]:
        _decide(client, uid, p["id"])
    s = client.get(f"/users/{uid}/stats").json()
    assert s["pending_approvals"] == 0 and s["applications"] == {"approved": 2}
