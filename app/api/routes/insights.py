"""Companies you can reach through the site, and your dashboard numbers."""

from collections import Counter, defaultdict
from datetime import datetime, timezone

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth import authorize_path_user, get_current_user
from app.db import get_db
from app.models import (
    AgentRun,
    Application,
    Approval,
    ApprovalDecision,
    AuditLog,
    CareerProfile,
    DiscoveryFetch,
    Document,
    DocumentStatus,
    Job,
    JobAnalysis,
    User,
)
from app.services import discovery
from app.services.application_drafts import find_recipient
from app.services.job_sources import GreenhouseSource, LeverSource, RemotiveSource

router = APIRouter(tags=["insights"], dependencies=[Depends(authorize_path_user)])

TECH_ROLES = ["SDE", "AI/ML Engineer", "Data Scientist", "AI Agent Engineer", "Backend Engineer"]


def _careers_url(src) -> str:
    if isinstance(src, GreenhouseSource):
        return f"https://job-boards.greenhouse.io/{src.board}"
    if isinstance(src, LeverSource):
        return f"https://jobs.lever.co/{src.company}"
    return "https://remotive.com/remote-jobs"


def _source_filter(src):
    if isinstance(src, GreenhouseSource):
        return (Job.source == "greenhouse") & Job.external_id.like(f"{src.board}:%")
    if isinstance(src, LeverSource):
        return (Job.source == "lever") & Job.external_id.like(f"{src.company}:%")
    return Job.source == "remotive"


@router.get("/companies")
def companies(db: Session = Depends(get_db), user: User = Depends(get_current_user)) -> list[dict]:
    """Every career board the system tracks, with what's open there for you."""
    profile = db.scalar(select(CareerProfile).where(CareerProfile.user_id == user.id)) if user else None
    roles = list(profile.target_roles) if profile and profile.target_roles else TECH_ROLES
    locations = list(profile.preferred_locations) if profile else []
    level = profile.experience_level.value if profile else "fresher"
    out = []
    for src in discovery.get_sources():
        jobs = list(db.scalars(select(Job).where(_source_filter(src))))
        fetch = db.scalar(select(DiscoveryFetch).where(DiscoveryFetch.source_key == src.key))
        names = Counter(j.company for j in jobs)
        india = [j for j in jobs if discovery._location_ok(j, ["India"])[0]]
        tech = [j for j in jobs if discovery._role_score(j.title, TECH_ROLES) > 0]
        for_you = [j for j in jobs
                   if discovery._role_score(j.title, roles) > 0
                   and discovery._location_ok(j, locations)[0]
                   and discovery._level_ok(j.title, level)[0]]
        emails = sorted({e for j in jobs if (e := find_recipient(j.description))})
        out.append({
            "key": src.key,
            "name": names.most_common(1)[0][0] if names else src.key.split(":")[-1].replace("-", " ").title(),
            "platform": src.key.split(":")[0],
            "careers_url": _careers_url(src),
            "open_roles": len(jobs),
            "india_roles": len(india),
            "tech_roles": len(tech),
            "roles_for_you": len(for_you),
            "top_roles_for_you": [{"job_id": j.id, "title": j.title, "location": j.location, "url": j.url}
                                  for j in sorted(for_you, key=lambda j: j.posted_at or datetime.min.replace(tzinfo=timezone.utc), reverse=True)[:3]],
            "apply_by_email": emails,
            "last_fetched": fetch.fetched_at.isoformat() if fetch and fetch.fetched_at else None,
            "status": ("error" if fetch and fetch.error else "ok" if fetch else "not_fetched_yet"),
        })
    out.sort(key=lambda c: (-c["roles_for_you"], -c["tech_roles"], c["name"]))
    return out


@router.get("/users/{user_id}/stats")
def stats(user_id: int, db: Session = Depends(get_db)) -> dict:
    apps = Counter(s.value for (s,) in db.execute(select(Application.status).where(Application.user_id == user_id)))
    pending = db.scalar(select(func.count()).select_from(Approval).where(
        Approval.user_id == user_id, Approval.decision == ApprovalDecision.PENDING)) or 0
    drafts = db.scalar(select(func.count()).select_from(Document).where(
        Document.user_id == user_id, Document.status == DocumentStatus.DRAFT)) or 0
    runs = db.scalar(select(func.count()).select_from(AgentRun).where(AgentRun.user_id == user_id)) or 0

    latest = (select(JobAnalysis.job_id, func.max(JobAnalysis.id).label("aid"))
              .where(JobAnalysis.user_id == user_id).group_by(JobAnalysis.job_id).subquery())
    analyses = list(db.scalars(select(JobAnalysis).join(latest, JobAnalysis.id == latest.c.aid)))
    gaps = Counter(s for a in analyses for s in a.missing_skills)
    buckets = defaultdict(int)
    for a in analyses:
        buckets[min(int(a.fit_score // 20), 4)] += 1
    activity = [{"at": r.created_at.isoformat() if r.created_at else None, "actor": r.actor, "action": r.action}
                for r in db.scalars(select(AuditLog).where(AuditLog.user_id == user_id)
                                    .order_by(AuditLog.id.desc()).limit(12))]
    return {
        "applications": dict(apps),
        "applications_total": sum(apps.values()),
        "pending_approvals": pending,
        "drafts_to_review": drafts,
        "runs": runs,
        "jobs_analysed": len(analyses),
        "average_fit": round(sum(a.fit_score for a in analyses) / len(analyses), 1) if analyses else None,
        "best_fit": round(max((a.fit_score for a in analyses), default=0), 1) if analyses else None,
        "fit_distribution": [{"range": f"{i * 20}-{i * 20 + 19 if i < 4 else 100}", "jobs": buckets[i]} for i in range(5)],
        "top_gaps": [{"skill": s, "jobs": n} for s, n in gaps.most_common(8)],
        "recent_activity": activity,
    }
