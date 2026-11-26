"""Job discovery tests. No real network: parsers run against an httpx MockTransport,
and the agent tests use fake sources."""

import json
from datetime import datetime, timedelta, timezone

import httpx
import pytest

from app.models import DiscoveryFetch, Job
from app.services import discovery
from app.services.discovery import SearchQuery, match_jobs, refresh_sources, similar_jobs
from app.services.job_sources import (
    FoundJob,
    GreenhouseSource,
    JobSource,
    LeverSource,
    RemotiveSource,
    html_to_text,
)
from tests.pdf_util import make_pdf

NOW = datetime.now(timezone.utc)

GREENHOUSE = {"jobs": [{
    "id": 111, "title": "Software Engineer - Backend", "company_name": "Razorpay",
    "location": {"name": "Bengaluru"}, "absolute_url": "https://job-boards.greenhouse.io/rzp/jobs/111",
    "first_published": (NOW - timedelta(days=2)).isoformat(),
    "content": "&lt;p&gt;We need &lt;strong&gt;Python&lt;/strong&gt; &amp;amp; SQL.&lt;/p&gt;&lt;ul&gt;&lt;li&gt;Docker&lt;/li&gt;&lt;/ul&gt;",
}]}
LEVER = [{
    "id": "abc-1", "text": "SDE 1", "hostedUrl": "https://jobs.lever.co/meesho/abc-1",
    "categories": {"location": "Bangalore", "commitment": "Full Time"}, "workplaceType": "onsite",
    "createdAt": int((NOW - timedelta(days=1)).timestamp() * 1000),
    "descriptionPlain": "Build services in Java.",
    "lists": [{"text": "Requirements", "content": "<li>Java</li><li>SQL</li>"}],
    "additionalPlain": "About us",
}]
REMOTIVE = {"jobs": [
    {"id": 9, "title": "Machine Learning Engineer", "company_name": "RemoteCo",
     "candidate_required_location": "Worldwide", "url": "https://remotive.com/remote-jobs/9",
     "description": "<p>PyTorch and Python</p>", "job_type": "full_time",
     "publication_date": (NOW - timedelta(days=3)).strftime("%Y-%m-%dT%H:%M:%S"), "salary": "$80k"},
    {"id": 10, "title": "ML Engineer", "company_name": "USOnly", "candidate_required_location": "USA only",
     "url": "https://remotive.com/remote-jobs/10", "description": "Python", "job_type": "full_time",
     "publication_date": NOW.strftime("%Y-%m-%dT%H:%M:%S")},
]}


def mock_client(routes: dict, calls: list | None = None) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        if calls is not None:
            calls.append(str(request.url))
        for prefix, payload in routes.items():
            if str(request.url).startswith(prefix):
                if isinstance(payload, int):
                    return httpx.Response(payload)
                return httpx.Response(200, json=payload)
        return httpx.Response(404)
    return httpx.Client(transport=httpx.MockTransport(handler))


ROUTES = {
    "https://boards-api.greenhouse.io/v1/boards/rzp/jobs": GREENHOUSE,
    "https://api.lever.co/v0/postings/meesho": LEVER,
    "https://remotive.com/api/remote-jobs": REMOTIVE,
}


# ------------------------------------------------------------------ parsers

def test_html_to_text():
    assert html_to_text("&lt;p&gt;A &amp;amp; B&lt;/p&gt;&lt;ul&gt;&lt;li&gt;x&lt;/li&gt;&lt;/ul&gt;") == "A & B\n- x"
    assert html_to_text(None) == ""


def test_greenhouse_parser():
    [j] = GreenhouseSource("rzp").fetch(mock_client(ROUTES))
    assert (j.source, j.external_id, j.company, j.location) == ("greenhouse", "rzp:111", "Razorpay", "Bengaluru")
    assert "Python & SQL." in j.description and "- Docker" in j.description
    assert j.company_type == "product" and j.posted_at is not None


def test_lever_parser():
    [j] = LeverSource("meesho").fetch(mock_client(ROUTES))
    assert (j.external_id, j.title, j.company, j.location) == ("meesho:abc-1", "SDE 1", "Meesho", "Bangalore")
    assert "Java" in j.description and "Requirements" in j.description
    assert j.employment_type == "Full Time" and j.posted_at.tzinfo is not None


def test_remotive_parser():
    jobs = RemotiveSource().fetch(mock_client(ROUTES))
    assert [j.external_id for j in jobs] == ["9", "10"]
    assert jobs[0].remote and jobs[0].extra == {"salary": "$80k", "via": "Remotive"}


def test_http_error_raises():
    with pytest.raises(httpx.HTTPStatusError):
        GreenhouseSource("missing").fetch(mock_client(ROUTES))


# ------------------------------------------------------------------ refresh / cache

def _session(client):
    return client.session_factory()


def test_refresh_saves_caches_and_updates(client):
    sources = [GreenhouseSource("rzp"), LeverSource("meesho"), RemotiveSource(), GreenhouseSource("missing")]
    calls = []
    with _session(client) as db:
        stats = refresh_sources(db, sources, mock_client(ROUTES, calls))
        db.commit()
        assert stats["greenhouse:rzp"] == {"status": "fetched", "jobs": 1}
        assert stats["remotive"]["jobs"] == 2
        assert stats["greenhouse:missing"]["status"] == "error"
        assert db.query(Job).count() == 4

        # Second refresh within the cache window: no network for healthy sources.
        calls.clear()
        stats = refresh_sources(db, sources, mock_client(ROUTES, calls))
        assert stats["greenhouse:rzp"]["status"] == "cached"
        assert stats["remotive"]["status"] == "cached"
        assert calls == ["https://boards-api.greenhouse.io/v1/boards/missing/jobs?content=true"]  # errors retry

        # Forced refresh with a changed description updates the row and drops cached requirements.
        job = db.query(Job).filter_by(external_id="rzp:111").one()
        job.raw = {**job.raw, "requirements": {"required_skills": ["X"]}}
        db.commit()
        changed = json.loads(json.dumps(GREENHOUSE))
        changed["jobs"][0]["content"] = "Now Go and Kubernetes"
        refresh_sources(db, [GreenhouseSource("rzp")], mock_client({**ROUTES, "https://boards-api.greenhouse.io/v1/boards/rzp/jobs": changed}), force=True)
        db.commit()
        db.refresh(job)
        assert job.description == "Now Go and Kubernetes"
        assert "requirements" not in job.raw
        assert db.query(Job).count() == 4  # updated, not duplicated


def test_expired_cache_refetches(client):
    with _session(client) as db:
        refresh_sources(db, [GreenhouseSource("rzp")], mock_client(ROUTES))
        rec = db.query(DiscoveryFetch).one()
        rec.fetched_at = NOW - timedelta(hours=2)
        db.commit()
        assert refresh_sources(db, [GreenhouseSource("rzp")], mock_client(ROUTES))["greenhouse:rzp"]["status"] == "fetched"


# ------------------------------------------------------------------ matching

class FakeSource(JobSource):
    def __init__(self, key, jobs):
        self.key, self.jobs = key, jobs

    def fetch(self, client):
        return self.jobs


def fj(i, title, company="Acme", location="Bengaluru", desc="Python SQL", days=1, source="greenhouse",
       remote=False, employment_type=None):
    return FoundJob(source=source, external_id=f"x{i}", title=title, company=company, location=location,
                    url=f"https://example.com/{i}", description=desc, employment_type=employment_type,
                    posted_at=NOW - timedelta(days=days), remote=remote, company_type="product")


FIXTURE_JOBS = [
    fj(1, "Machine Learning Engineer", desc="Python PyTorch Machine Learning"),
    fj(2, "Senior Machine Learning Engineer", desc="Python PyTorch"),
    fj(3, "SDE 1", company="Meesho", location="Bangalore", desc="Java SQL"),
    fj(4, "Software Engineer Intern", company="Groww", location="Pune", desc="Python"),
    fj(5, "Marketing Manager", desc="Marketing"),
    fj(6, "ML Engineer", company="FarAway", location="Berlin", desc="Python"),
    fj(7, "Machine Learning Engineer", company="RemoteCo", location="Worldwide", source="remotive", remote=True),
    fj(8, "Machine Learning Engineer", company="USOnly", location="USA only", source="remotive", remote=True),
    fj(9, "Data Scientist", company="Avoided Ltd", desc="Python"),
    fj(10, "Machine Learning Engineer", desc="Python PyTorch Machine Learning", days=2),  # duplicate posting
    fj(11, "Staff Software Engineer", company="Groww"),
]


def _load(client, jobs=FIXTURE_JOBS):
    with _session(client) as db:
        refresh_sources(db, [FakeSource("fake", jobs)])
        db.commit()


def _titles(rows):
    return [(r["title"], r["company"]) for r in rows]


def test_match_filters_role_location_level_and_dedupes(client):
    _load(client)
    q = SearchQuery(roles=["AI/ML Engineer", "SDE"], locations=["India", "Remote"], experience_level="fresher")
    with _session(client) as db:
        rows = match_jobs(db, q)
    titles = _titles(rows)
    assert ("Machine Learning Engineer", "Acme") in titles
    assert ("SDE 1", "Meesho") in titles
    assert ("Software Engineer Intern", "Groww") in titles
    assert ("Machine Learning Engineer", "RemoteCo") in titles      # remote, open worldwide
    assert ("Machine Learning Engineer", "USOnly") not in titles    # remote but US only
    assert ("Senior Machine Learning Engineer", "Acme") not in titles
    assert ("Staff Software Engineer", "Groww") not in titles
    assert ("ML Engineer", "FarAway") not in titles                  # Berlin
    assert ("Marketing Manager", "Acme") not in titles
    assert titles.count(("Machine Learning Engineer", "Acme")) == 1  # deduped
    # Entry-level titles get a boost: SDE 1 and the intern outrank plain titles.
    assert titles.index(("SDE 1", "Meesho")) < titles.index(("Machine Learning Engineer", "Acme"))


def test_match_job_types_avoid_count_and_companies(client):
    _load(client)
    with _session(client) as db:
        interns = match_jobs(db, SearchQuery(roles=["SDE"], job_types=["internship"]))
        assert _titles(interns) == [("Software Engineer Intern", "Groww")]
        full = match_jobs(db, SearchQuery(roles=["SDE"], job_types=["full_time"], experience_level="fresher"))
        assert ("Software Engineer Intern", "Groww") not in _titles(full)
        ds = match_jobs(db, SearchQuery(roles=["Data Scientist"], avoid_companies=["avoided ltd"]))
        assert ds == []
        assert len(match_jobs(db, SearchQuery(roles=["AI/ML Engineer"], count=2))) == 2
        only = match_jobs(db, SearchQuery(roles=["SDE"], companies=["meesho"]))
        assert {r["company"] for r in only} == {"Meesho"}


def test_senior_level_keeps_senior_titles(client):
    _load(client)
    with _session(client) as db:
        rows = match_jobs(db, SearchQuery(roles=["AI/ML Engineer"], experience_level="senior"))
    assert ("Senior Machine Learning Engineer", "Acme") in _titles(rows)


def test_similar_jobs(client):
    _load(client)
    with _session(client) as db:
        ref = db.query(Job).filter_by(external_id="x1").one()
        rows = similar_jobs(db, ref, SearchQuery(locations=["India", "Remote"], experience_level="fresher"))
    assert rows and rows[0]["title"] == "Machine Learning Engineer"
    assert ref.id not in [r["job_id"] for r in rows]
    assert "Python" in rows[0]["shared_skills"]
    assert all(r["company"] != "FarAway" for r in rows)


# ------------------------------------------------------------------ agents via the API

def _user(client):
    uid = client.post("/users", json={"full_name": "P", "email": "p@example.com"}).json()["id"]
    client.put(f"/users/{uid}/profile", json={"target_roles": ["AI/ML Engineer", "SDE"],
                                              "preferred_locations": ["India", "Remote"],
                                              "experience_level": "fresher",
                                              "company_preferences": {"avoid": ["Avoided Ltd"]}})
    client.post(f"/users/{uid}/resumes", files={"file": ("cv.pdf", make_pdf(
        ["P", "Skills", "Python, SQL, PyTorch, Machine Learning, Git"]), "application/pdf")})
    return uid


def test_find_then_analyze_discovered_jobs(client, monkeypatch):
    monkeypatch.setattr(discovery, "get_sources", lambda: [FakeSource("fake", FIXTURE_JOBS)])
    uid = _user(client)
    client.post("/jobs", json={"title": "Manual job", "company": "M", "description": "Rust and Go role, 5 years"})
    run = client.post(f"/users/{uid}/commands", json={
        "text": "Find 3 entry-level AI/ML Engineer or SDE jobs in India and analyze their job descriptions"}).json()
    find = run["results"][0]
    assert find["intent"] == "find_jobs" and find["status"] == "done"
    assert len(find["data"]["jobs"]) == 3
    assert find["data"]["query"]["avoid_companies"] == ["Avoided Ltd"]
    analyzed = run["results"][1]["data"]["ranking"]
    assert {r["job_id"] for r in analyzed} == {j["job_id"] for j in find["data"]["jobs"]}  # not the manual job
    scores = [r["fit_score"] for r in analyzed]
    assert scores == sorted(scores, reverse=True) and scores[0] == 100.0


def test_unknown_role_needs_specific_words():
    assert discovery._role_score("Software Engineer Intern", ["AI/ML Engineer"]) == 0
    assert discovery._role_score("Reliability Engineer, Site Ops", ["Site Reliability"]) == 1.0
    assert discovery._role_score("Platform Engineer", ["Golang Platform Engineer"]) == 0


def test_find_jobs_reports_unreachable_source(client, monkeypatch):
    class Broken(JobSource):
        key = "greenhouse:broken"

        def fetch(self, c):
            raise httpx.ConnectError("offline")

    monkeypatch.setattr(discovery, "get_sources", lambda: [Broken(), FakeSource("fake", FIXTURE_JOBS)])
    uid = _user(client)
    res = client.post(f"/users/{uid}/commands", json={"text": "Find jobs matching my profile."}).json()["results"][0]
    assert res["status"] == "done" and res["data"]["jobs"]
    assert "could not be reached: greenhouse:broken" in res["message"]


def test_find_jobs_none_found(client):
    uid = _user(client)
    res = client.post(f"/users/{uid}/commands", json={"text": "Find jobs matching my profile."}).json()["results"][0]
    assert res["status"] == "done" and res["data"]["jobs"] == []
    assert "No matching openings" in res["message"]


def test_find_similar_jobs_agent(client, monkeypatch):
    monkeypatch.setattr(discovery, "get_sources", lambda: [FakeSource("fake", FIXTURE_JOBS)])
    uid = _user(client)
    client.post(f"/users/{uid}/commands", json={"text": "Find jobs matching my profile."})
    with _session(client) as db:
        ref_id = db.query(Job).filter_by(external_id="x1").one().id
    res = client.post(f"/users/{uid}/commands", json={"text": f"Find jobs similar to job {ref_id}"}).json()["results"][0]
    assert res["intent"] == "find_similar_jobs" and res["status"] == "done"
    assert res["data"]["reference_job_id"] == ref_id and res["data"]["jobs"]
    missing = client.post(f"/users/{uid}/commands", json={"text": "Find jobs similar to this one."}).json()["results"][0]
    assert missing["status"] == "needs_input"


# ------------------------------------------------------------------ rules found in the live run

@pytest.mark.parametrize("raw,clean", [
    ("HackerRank Careers", "HackerRank"), ("Razorpay Software Private Limited", "Razorpay"),
    ("Foo Technologies Pvt Ltd", "Foo"), ("Groww", "Groww"), ("Careers", "Careers"),
    ("Rubrik Job Board", "Rubrik"),
])
def test_clean_company(raw, clean):
    from app.services.job_sources import clean_company
    assert clean_company(raw) == clean


@pytest.mark.parametrize("title,ok", [
    ("Software Development Engineer in Test II", False), ("Machine Learning Engineer II - Backend", False),
    ("Applied Scientist III", False), ("SDE 2", False), ("SDE 1", True), ("Software Engineer", True),
    ("Lead Software Development Engineer", False), ("Associate Software Engineer", True),
])
def test_fresher_level_rules(title, ok):
    assert discovery._level_ok(title, "fresher")[0] is ok


def test_non_engineering_titles_not_matched_as_sde():
    assert discovery._role_score("Area Collection Manager - Lending Collections (Frontend)", ["SDE"]) == 0
    assert discovery._role_score("Frontend Engineer", ["SDE"]) == 1.0


def test_indian_cities_and_states_count_as_india():
    job = Job(source="lever", external_id="x", title="SDE", company="P", location="Lucknow", raw={})
    assert discovery._location_ok(job, ["India"])[0]
    job.location = "Pune, Maharashtra"
    assert discovery._location_ok(job, ["India"])[0]
    job.location = "San Mateo, CA"
    assert not discovery._location_ok(job, ["India"])[0]


def test_overlong_fields_are_trimmed(client):
    long_loc = ", ".join(["Bengaluru"] * 60)
    _load(client, [fj(1, "Software Engineer", location=long_loc, employment_type="x" * 80)])
    with _session(client) as db:
        job = db.query(Job).one()
        assert len(job.location) == 200 and job.location.endswith("…")
        assert len(job.employment_type) == 50


def test_bad_board_does_not_break_others(client):
    class BadRows(JobSource):
        key = "bad"

        def fetch(self, c):
            return [fj(99, "SDE 1", company=None)]  # violates NOT NULL on company

    with _session(client) as db:
        stats = refresh_sources(db, [BadRows(), FakeSource("good", [fj(1, "SDE 1")])])
        db.commit()
        assert stats["bad"]["status"] == "error"
        assert stats["good"] == {"status": "fetched", "jobs": 1}
        assert [j.external_id for j in db.query(Job)] == ["x1"]
