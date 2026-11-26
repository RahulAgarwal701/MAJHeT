"""Job discovery: fetch from sources (politely cached), filter, rank, save.

Fetched jobs are stored in the jobs table, so a cached source is served from
the database instead of the network.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass, field
from datetime import datetime, timedelta, timezone

import httpx
from sqlalchemy import select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.models import DiscoveryFetch, Job
from app.services.job_sources import (
    FoundJob,
    GreenhouseSource,
    JobSource,
    LeverSource,
    RemotiveSource,
    make_client,
)
from app.services.resume_parser import extract_skills

log = logging.getLogger(__name__)

ROLE_SYNONYMS: dict[str, list[str]] = {
    "ai/ml engineer": ["machine learning", "ml engineer", "ai engineer", "ai/ml", "ml ", "mlops",
                       "deep learning", "nlp", "computer vision", "applied scientist", "applied ai"],
    "ml engineer": ["machine learning", "ml engineer", "mlops", "ai/ml"],
    "sde": ["software engineer", "software development engineer", "sde", "developer",
            "backend engineer", "back end engineer", "frontend engineer", "front end engineer",
            "full stack", "fullstack", "member of technical staff"],
    "software engineer": ["software engineer", "software development engineer", "sde", "developer"],
    "data scientist": ["data scientist", "data science", "ml scientist", "decision scientist"],
    "ai agent engineer": ["agent", "llm", "genai", "gen ai", "generative ai", "ai engineer", "applied ai"],
    "data analyst": ["data analyst", "analytics", "business analyst"],
    "backend engineer": ["backend engineer", "backend developer", "back end engineer", "platform engineer"],
}
INDIA_PLACES = ["india", "bangalore", "bengaluru", "hyderabad", "pune", "chennai", "mumbai", "delhi",
                "gurgaon", "gurugram", "noida", "kolkata", "ahmedabad", "kochi", "jaipur", "lucknow",
                "indore", "chandigarh", "coimbatore", "mysore", "mysuru", "nagpur", "patna", "vizag",
                "visakhapatnam", "thiruvananthapuram", "bhubaneswar", "surat", "vadodara",
                "karnataka", "maharashtra", "telangana", "tamil nadu", "andhra pradesh", "uttar pradesh",
                "haryana", "kerala", "west bengal", "gujarat", "rajasthan", "punjab", "bihar", "odisha"]
REMOTE_OK_FOR_INDIA = ["worldwide", "anywhere", "india", "asia", "apac", "global"]
SENIOR = re.compile(r"\b(senior|sr\.?|staff|lead|principal|manager|director|head|architect|vp|"
                    r"vice president|avp|chief|ii|iii|iv|v)\b|\b(sde|engineer|developer|scientist)[\s-]*[2-5]\b",
                    re.IGNORECASE)
ENTRY = re.compile(r"\b(intern(ship)?|graduate|fresher|entry[\s-]level|junior|jr\.?|associate|trainee|"
                   r"new grad|campus|apprentice)\b|\b(sde|engineer)[\s-]*(1|i)\b", re.IGNORECASE)
INTERN = re.compile(r"\bintern(ship)?\b", re.IGNORECASE)


@dataclass
class SearchQuery:
    roles: list[str] = field(default_factory=list)
    locations: list[str] = field(default_factory=list)
    experience_level: str | None = None
    job_types: list[str] = field(default_factory=list)  # internship, full_time
    avoid_companies: list[str] = field(default_factory=list)
    companies: list[str] = field(default_factory=list)
    count: int = 20


# ------------------------------------------------------------------ sources & caching

def get_sources() -> list[JobSource]:
    s = get_settings()
    sources: list[JobSource] = [GreenhouseSource(b.strip()) for b in s.greenhouse_boards.split(",") if b.strip()]
    sources += [LeverSource(c.strip()) for c in s.lever_companies.split(",") if c.strip()]
    if s.remotive_enabled:
        sources.append(RemotiveSource(s.remotive_cache_minutes))
    return sources


def _fit(value: str | None, limit: int) -> str | None:
    """Trim to the column size (some boards list dozens of cities in one location)."""
    if value is None or len(value) <= limit:
        return value
    return value[: limit - 1].rstrip() + "…"


def _upsert(db: Session, f: FoundJob, now: datetime) -> Job:
    f.title, f.company = _fit(f.title, 300), _fit(f.company, 200)
    f.location, f.url = _fit(f.location, 200), _fit(f.url, 1000)
    f.employment_type = _fit(f.employment_type, 50)
    f.external_id = f.external_id[:200]
    job = db.scalar(select(Job).where(Job.source == f.source, Job.external_id == f.external_id))
    raw = {"remote": f.remote, "company_type": f.company_type, **f.extra}
    if job is None:
        job = Job(source=f.source, external_id=f.external_id, title=f.title, company=f.company,
                  location=f.location, url=f.url, description=f.description,
                  employment_type=f.employment_type, posted_at=f.posted_at, raw=raw,
                  discovered_at=now, last_seen_at=now)
        db.add(job)
    else:
        if job.description != f.description:
            job.raw = {**raw}  # drop cached requirements: description changed
        else:
            job.raw = {**(job.raw or {}), **raw}
        job.title, job.company, job.location, job.url = f.title, f.company, f.location, f.url
        job.description, job.employment_type, job.posted_at = f.description, f.employment_type, f.posted_at
        job.last_seen_at = now
    return job


def refresh_sources(db: Session, sources: list[JobSource] | None = None,
                    client: httpx.Client | None = None, force: bool = False) -> dict:
    """Fetch every source whose cache has expired. Returns per-source stats."""
    sources = sources if sources is not None else get_sources()
    default_cache = get_settings().discovery_cache_minutes
    now = datetime.now(timezone.utc)
    stats: dict[str, dict] = {}
    own_client = client is None
    client = client or make_client()
    try:
        for src in sources:
            rec = db.scalar(select(DiscoveryFetch).where(DiscoveryFetch.source_key == src.key))
            ttl = timedelta(minutes=src.cache_minutes or default_cache)
            fetched_at = rec.fetched_at if rec else None
            if fetched_at is not None and fetched_at.tzinfo is None:
                fetched_at = fetched_at.replace(tzinfo=timezone.utc)
            if not force and fetched_at and now - fetched_at < ttl and not rec.error:
                stats[src.key] = {"status": "cached", "jobs": rec.job_count}
                continue
            rec = rec or DiscoveryFetch(source_key=src.key, fetched_at=now)
            db.add(rec)
            try:
                found = src.fetch(client)
                # Savepoint per source: one bad board can't break the others or the run.
                with db.begin_nested():
                    for f in found:
                        if f.title and f.external_id:
                            _upsert(db, f, now)
                rec.fetched_at, rec.job_count, rec.error = now, len(found), None
                stats[src.key] = {"status": "fetched", "jobs": len(found)}
            except (httpx.HTTPError, ValueError, KeyError, TypeError, SQLAlchemyError) as e:
                log.warning("source %s failed: %s", src.key, e)
                rec.fetched_at, rec.error = now, f"{type(e).__name__}: {e}"[:500]
                stats[src.key] = {"status": "error", "error": rec.error}
            db.flush()
    finally:
        if own_client:
            client.close()
    return stats


# ------------------------------------------------------------------ matching

def _role_score(title: str, roles: list[str]) -> float:
    if not roles:
        return 1.0
    t = f" {title.lower()} "
    best = 0.0
    for role in roles:
        r = role.lower().strip()
        if r and r in t:
            best = max(best, 2.0)
            continue
        synonyms = ROLE_SYNONYMS.get(r)
        if synonyms is not None:
            if any(s in t for s in synonyms):
                best = max(best, 1.0)
            continue
        # Unknown role: every meaningful word must appear (needs 2+ words to be specific).
        words = [w for w in re.split(r"[\s/,-]+", r) if len(w) > 2]
        if len(words) >= 2 and all(w in t for w in words):
            best = max(best, 1.0)
    return best


def _location_ok(job: Job, locations: list[str]) -> tuple[bool, float]:
    if not locations:
        return True, 0.0
    loc = (job.location or "").lower()
    remote_job = bool((job.raw or {}).get("remote")) or "remote" in loc
    wants = [l.lower() for l in locations]
    wants_remote = "remote" in wants
    wants_india = "india" in wants
    for w in wants:
        if w != "remote" and w in loc:
            return True, 1.0  # exact city / country
    if wants_india and any(p in loc for p in INDIA_PLACES):
        return True, 0.5
    if wants_remote and remote_job:
        if job.source == "remotive":
            # Remotive lists where candidates must be based; keep only jobs open to India.
            return any(p in loc for p in REMOTE_OK_FOR_INDIA), 0.3
        return True, 0.3
    return False, 0.0


def _level_ok(title: str, level: str | None) -> tuple[bool, float]:
    if level in (None, "", "mid", "senior"):
        return True, 0.0
    # fresher / junior: drop senior titles, boost explicit entry-level ones
    if SENIOR.search(title):
        return False, 0.0
    return True, (1.0 if ENTRY.search(title) else 0.0)


def _type_ok(title: str, employment_type: str | None, job_types: list[str]) -> bool:
    if not job_types or set(job_types) >= {"internship", "full_time"}:
        return True
    is_intern = bool(INTERN.search(title)) or "intern" in (employment_type or "").lower()
    if job_types == ["internship"]:
        return is_intern
    if "full_time" in job_types and "internship" not in job_types:
        return not is_intern
    return True


def match_jobs(db: Session, q: SearchQuery, since: datetime | None = None) -> list[dict]:
    stmt = select(Job).where(Job.source.in_(["greenhouse", "lever", "remotive"]))
    if since is not None:
        stmt = stmt.where(Job.last_seen_at >= since)
    avoid = {c.lower() for c in q.avoid_companies}
    only = {c.lower() for c in q.companies}
    scored = []
    for job in db.scalars(stmt):
        if job.company.lower() in avoid:
            continue
        if only and not any(c in job.company.lower() for c in only):
            continue
        role = _role_score(job.title, q.roles)
        if role == 0:
            continue
        loc_ok, loc_bonus = _location_ok(job, q.locations)
        lvl_ok, entry_bonus = _level_ok(job.title, q.experience_level)
        if not (loc_ok and lvl_ok and _type_ok(job.title, job.employment_type, q.job_types)):
            continue
        posted = job.posted_at
        if posted is not None and posted.tzinfo is None:
            posted = posted.replace(tzinfo=timezone.utc)
        age_days = (datetime.now(timezone.utc) - posted).days if posted else 60
        recency = max(0.0, 1.0 - age_days / 60)
        relevance = round(role + entry_bonus + loc_bonus + 0.5 * recency, 3)
        scored.append({"job_id": job.id, "title": job.title, "company": job.company,
                       "location": job.location, "source": job.source, "url": job.url,
                       "posted_at": posted.isoformat() if posted else None,
                       "company_type": (job.raw or {}).get("company_type"),
                       "relevance": relevance})
    scored.sort(key=lambda r: (-r["relevance"], r["company"], r["title"]))
    # Keep one listing per company+title+location (boards sometimes repeat postings).
    seen, out = set(), []
    for r in scored:
        key = (r["company"].lower(), r["title"].lower(), (r["location"] or "").lower())
        if key in seen:
            continue
        seen.add(key)
        out.append(r)
    return out[: q.count]


def similar_jobs(db: Session, ref: Job, q: SearchQuery) -> list[dict]:
    ref_skills = set(extract_skills(f"{ref.title}\n{ref.description}"))
    ref_words = {w for w in re.findall(r"[a-z]+", ref.title.lower()) if len(w) > 2}
    out = []
    for job in db.scalars(select(Job).where(Job.id != ref.id)):
        loc_ok, _ = _location_ok(job, q.locations)
        lvl_ok, _ = _level_ok(job.title, q.experience_level)
        if not (loc_ok and lvl_ok):
            continue
        skills = set(extract_skills(f"{job.title}\n{job.description}"))
        union = ref_skills | skills
        skill_sim = len(ref_skills & skills) / len(union) if union else 0.0
        words = {w for w in re.findall(r"[a-z]+", job.title.lower()) if len(w) > 2}
        title_sim = len(ref_words & words) / len(ref_words | words) if (ref_words | words) else 0.0
        sim = round(0.7 * skill_sim + 0.3 * title_sim, 3)
        if sim <= 0.1:
            continue
        out.append({"job_id": job.id, "title": job.title, "company": job.company,
                    "location": job.location, "source": job.source, "url": job.url,
                    "similarity": sim, "shared_skills": sorted(ref_skills & skills)})
    out.sort(key=lambda r: -r["similarity"])
    return out[: q.count]
