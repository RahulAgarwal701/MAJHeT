"""Specialist agents the Supervisor delegates to.

Every agent has the signature  agent(db, user_id, params, ctx) -> AgentResult,
where ctx carries the run id and the results of earlier steps in the same run
(so e.g. the Resume agent can use the JD Analyzer's ranking).

Agents whose real logic lands in a later phase return "not_available_yet".
"""

from __future__ import annotations

import hashlib
from collections.abc import Callable
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.agents.planner import Intent, StepParams
from app.models import (
    Application,
    ApplicationStatus,
    CareerProfile,
    Document,
    DocumentKind,
    Job,
    JobAnalysis,
    Resume,
)
from datetime import datetime, timedelta, timezone

from app.services import discovery
from app.services.jd_analyzer import JDRequirements, extract_requirements, score_fit
from app.services.resume_tailor import tailor_resume
from app.services.skill_gap import aggregate_gaps, learning_plan, plan_markdown

AgentResult = dict[str, Any]
Agent = Callable[[Session, int, StepParams, dict], AgentResult]
DEFAULT_TOP_N = 3
DEFAULT_ANALYZE_LIMIT = 20


def _result(intent: Intent, agent: str, status: str, message: str, data: Any = None,
            proposals: list[dict] | None = None) -> AgentResult:
    return {"intent": intent.value, "agent": agent, "status": status, "message": message,
            "data": data, "proposals": proposals or []}


def _later(intent: Intent, agent: str, phase: int, what: str) -> Agent:
    def run(db: Session, user_id: int, params: StepParams, ctx: dict) -> AgentResult:
        return _result(intent, agent, "not_available_yet",
                       f"{agent} will {what}. It arrives in Phase {phase}.",
                       data={"received_params": params.model_dump(exclude_defaults=True)})
    run.__name__ = f"{intent.value}_agent"
    return run


# --------------------------------------------------------------------------- helpers

class Candidate:
    def __init__(self, db: Session, user_id: int):
        self.profile = db.scalar(select(CareerProfile).where(CareerProfile.user_id == user_id))
        self.resume = db.scalar(select(Resume).where(Resume.user_id == user_id,
                                                     Resume.is_primary.is_(True))
                                .order_by(Resume.id.desc()))
        self.warnings: list[str] = []
        if self.resume:
            self.skills = list((self.resume.parsed or {}).get("skills", []))
        else:
            self.skills = list(self.profile.preferred_skills) if self.profile else []
            self.warnings.append("No resume uploaded, so I matched against the skills in your "
                                 "profile. Upload a resume for accurate results.")
        self.level = self.profile.experience_level.value if self.profile else None


def _pasted_job(db: Session, params: StepParams) -> Job:
    text = params.job_description or ""
    ext = hashlib.sha1(text.encode()).hexdigest()[:16]
    job = db.scalar(select(Job).where(Job.source == "pasted", Job.external_id == ext))
    if job is None:
        job = Job(source="pasted", external_id=ext,
                  title=(params.roles or ["Pasted job"])[0],
                  company=(params.companies or ["Unknown company"])[0],
                  description=text)
        db.add(job)
        db.flush()
    return job


def _discovered_from_ctx(ctx: dict) -> list[int] | None:
    for r in reversed(ctx.get("results", [])):
        if r.get("intent") in (Intent.FIND_JOBS.value, Intent.FIND_SIMILAR_JOBS.value) and r.get("data"):
            return [j["job_id"] for j in r["data"].get("jobs", [])]
    return None


def _ranking_from_ctx(ctx: dict) -> list[dict] | None:
    for r in reversed(ctx.get("results", [])):
        if r.get("intent") == Intent.ANALYZE_JD.value and r.get("data"):
            return r["data"].get("ranking")
    return None


def _requirements(db: Session, job: Job) -> JDRequirements:
    cached = (job.raw or {}).get("requirements")
    if cached:
        return JDRequirements.model_validate(cached)
    req = extract_requirements(f"{job.title}\n{job.description}")
    job.raw = {**(job.raw or {}), "requirements": req.model_dump()}
    return req


def analyze_jobs(db: Session, user_id: int, jobs: list[Job], cand: Candidate) -> list[dict]:
    rows = []
    for job in jobs:
        req = _requirements(db, job)
        fit = score_fit(cand.skills, req, cand.level)
        analysis = JobAnalysis(
            user_id=user_id, job_id=job.id, resume_id=cand.resume.id if cand.resume else None,
            fit_score=fit["fit_score"], required_skills=req.required_skills,
            matched_skills=fit["matched_skills"],
            missing_skills=fit["missing_required"] + fit["missing_nice_to_have"],
            summary=req.summary,
        )
        db.add(analysis)
        db.flush()
        rows.append({"job_id": job.id, "analysis_id": analysis.id, "title": job.title,
                     "company": job.company, "location": job.location,
                     "fit_score": fit["fit_score"], "matched_skills": fit["matched_skills"],
                     "missing_required": fit["missing_required"],
                     "missing_nice_to_have": fit["missing_nice_to_have"],
                     "min_years": req.min_years, "breakdown": fit["breakdown"],
                     "extractor": req.extractor})
    rows.sort(key=lambda r: -r["fit_score"])
    for i, r in enumerate(rows, 1):
        r["rank"] = i
    return rows


def _jobs_by_ids(db: Session, ids: list[int]) -> list[Job]:
    found = {j.id: j for j in db.scalars(select(Job).where(Job.id.in_(ids)))}
    return [found[i] for i in ids if i in found]


def _latest_analyses(db: Session, user_id: int, limit: int) -> list[dict]:
    """Most recent analysis per job for this user, best fit first."""
    latest = (select(JobAnalysis.job_id, func.max(JobAnalysis.id).label("aid"))
              .where(JobAnalysis.user_id == user_id).group_by(JobAnalysis.job_id).subquery())
    rows = db.execute(select(JobAnalysis, Job).join(latest, JobAnalysis.id == latest.c.aid)
                      .join(Job, Job.id == JobAnalysis.job_id)
                      .order_by(JobAnalysis.fit_score.desc()).limit(limit)).all()
    req_of = lambda j: set((j.raw or {}).get("requirements", {}).get("required_skills", []))
    return [{"job_id": j.id, "analysis_id": a.id, "title": j.title, "company": j.company,
             "fit_score": a.fit_score, "matched_skills": a.matched_skills,
             "missing_required": [s for s in a.missing_skills if s in req_of(j)],
             "missing_nice_to_have": [s for s in a.missing_skills if s not in req_of(j)]}
            for a, j in rows]


def _analysed_targets(db: Session, user_id: int, params: StepParams, ctx: dict,
                      cand: Candidate, limit: int | None) -> list[dict]:
    """Jobs (with analysis) an agent should act on, in priority order."""
    if params.job_description:
        rows = analyze_jobs(db, user_id, [_pasted_job(db, params)], cand)
    elif params.job_ids:
        rows = analyze_jobs(db, user_id, _jobs_by_ids(db, params.job_ids), cand)
    else:
        rows = _ranking_from_ctx(ctx)
        if rows is None:
            rows = _latest_analyses(db, user_id, limit or DEFAULT_ANALYZE_LIMIT)
    return rows[:limit] if limit else rows


def _next_version(db: Session, user_id: int, job_id: int | None, kind: DocumentKind) -> int:
    current = db.scalar(select(func.max(Document.version)).where(
        Document.user_id == user_id, Document.job_id == job_id, Document.kind == kind))
    return (current or 0) + 1


NO_JOBS = ("There are no jobs to work with yet. Ask me to find jobs, paste a job "
           "description, or add one with POST /jobs.")


# --------------------------------------------------------------------------- agents

def analyze_jd(db: Session, user_id: int, params: StepParams, ctx: dict) -> AgentResult:
    cand = Candidate(db, user_id)
    discovered = _discovered_from_ctx(ctx)
    if params.job_description:
        jobs = [_pasted_job(db, params)]
    elif params.job_ids:
        jobs = _jobs_by_ids(db, params.job_ids)
    elif discovered:  # analyse exactly what discovery found in this run
        jobs = _jobs_by_ids(db, discovered)
    else:
        jobs = list(db.scalars(select(Job).order_by(Job.discovered_at.desc(), Job.id.desc())
                               .limit(params.count or DEFAULT_ANALYZE_LIMIT)))
    if not jobs:
        return _result(Intent.ANALYZE_JD, "JD Analyzer Agent", "needs_input", NO_JOBS)
    ranking = analyze_jobs(db, user_id, jobs, cand)
    best = ranking[0]
    msg = (f"Analyzed {len(ranking)} job(s). Best fit: {best['title']} at {best['company']} "
           f"({best['fit_score']}/100).")
    if best["missing_required"]:
        msg += f" Missing for it: {', '.join(best['missing_required'][:5])}."
    return _result(Intent.ANALYZE_JD, "JD Analyzer Agent", "done", msg,
                   data={"ranking": ranking, "warnings": cand.warnings})


def skill_gap(db: Session, user_id: int, params: StepParams, ctx: dict) -> AgentResult:
    cand = Candidate(db, user_id)
    rows = _analysed_targets(db, user_id, params, ctx, cand, params.top_n)
    if not rows:
        return _result(Intent.SKILL_GAP, "Skill Gap Agent", "needs_input", NO_JOBS)
    gaps = aggregate_gaps(rows)
    plan = learning_plan(gaps)
    title = "Learning plan" + (f" for {rows[0]['title']} at {rows[0]['company']}"
                               if len(rows) == 1 else f" across {len(rows)} jobs")
    doc = Document(user_id=user_id, job_id=rows[0]["job_id"] if len(rows) == 1 else None,
                   kind=DocumentKind.LEARNING_PLAN,
                   version=_next_version(db, user_id, rows[0]["job_id"] if len(rows) == 1 else None,
                                         DocumentKind.LEARNING_PLAN),
                   content=plan_markdown(plan, title), created_by="Skill Gap Agent")
    db.add(doc)
    db.flush()
    top = [g.skill for g in gaps if g.priority == "high"][:5]
    msg = (f"Top gaps: {', '.join(top)}. " if top else "No required skills are missing. ") + \
          f"Learning plan saved as draft #{doc.id} (about {plan['total_weeks']} weeks)."
    return _result(Intent.SKILL_GAP, "Skill Gap Agent", "done", msg, data={
        "gaps": [g.__dict__ for g in gaps], "plan": plan, "document_id": doc.id,
        "jobs_considered": [r["job_id"] for r in rows], "warnings": cand.warnings})


def tailor_resume_agent(db: Session, user_id: int, params: StepParams, ctx: dict) -> AgentResult:
    cand = Candidate(db, user_id)
    if cand.resume is None:
        return _result(Intent.TAILOR_RESUME, "Resume Agent", "needs_input",
                       "Upload your resume first, then I can tailor it.")
    rows = _analysed_targets(db, user_id, params, ctx, cand, params.top_n or DEFAULT_TOP_N)
    if not rows:
        return _result(Intent.TAILOR_RESUME, "Resume Agent", "needs_input", NO_JOBS)
    drafts = []
    for r in rows:
        job = db.get(Job, r["job_id"])
        content, method, warnings = tailor_resume(
            cand.resume.parsed or {}, cand.resume.raw_text,
            {"title": job.title, "company": job.company, "description": job.description},
            r, cand.level)
        doc = Document(user_id=user_id, job_id=job.id, kind=DocumentKind.RESUME,
                       version=_next_version(db, user_id, job.id, DocumentKind.RESUME),
                       content=content, created_by="Resume Agent")
        db.add(doc)
        db.flush()
        drafts.append({"document_id": doc.id, "job_id": job.id, "title": job.title,
                       "company": job.company, "version": doc.version, "method": method,
                       "not_added_missing_skills": r.get("missing_required", []),
                       "warnings": warnings})
    msg = (f"Drafted {len(drafts)} tailored resume(s) for your review: "
           + "; ".join(f"#{d['document_id']} {d['title']} at {d['company']}" for d in drafts)
           + ". Nothing is used until you approve it.")
    return _result(Intent.TAILOR_RESUME, "Resume Agent", "done", msg,
                   data={"drafts": drafts, "warnings": cand.warnings})


def _search_query(cand: "Candidate", params: StepParams, count: int) -> discovery.SearchQuery:
    p = cand.profile
    prefs = (p.company_preferences or {}) if p else {}
    return discovery.SearchQuery(
        roles=params.roles or (list(p.target_roles) if p else []),
        locations=params.locations or (list(p.preferred_locations) if p else []),
        experience_level=params.experience_level or cand.level,
        job_types=list(p.job_types) if p else [],
        avoid_companies=list(prefs.get("avoid", [])),
        companies=params.companies,
        count=count,
    )


def _source_note(stats: dict) -> str:
    errors = [k for k, v in stats.items() if v["status"] == "error"]
    return f" ({len(errors)} source(s) could not be reached: {', '.join(errors)})" if errors else ""


def find_jobs(db: Session, user_id: int, params: StepParams, ctx: dict) -> AgentResult:
    cand = Candidate(db, user_id)
    q = _search_query(cand, params, params.count or DEFAULT_ANALYZE_LIMIT)
    stats = discovery.refresh_sources(db, discovery.get_sources())
    since = datetime.now(timezone.utc) - timedelta(days=7)
    jobs = discovery.match_jobs(db, q, since=since)
    data = {"jobs": jobs, "query": q.__dict__, "sources": stats}
    if not jobs:
        return _result(Intent.FIND_JOBS, "Job Discovery Agent", "done",
                       "No matching openings right now. Try broader roles or locations, or add "
                       "more company boards in .env." + _source_note(stats), data=data)
    companies = sorted({j["company"] for j in jobs})
    msg = (f"Found {len(jobs)} matching opening(s) at {len(companies)} compan"
           f"{'y' if len(companies) == 1 else 'ies'}: "
           + "; ".join(f"{j['title']} at {j['company']}" for j in jobs[:3])
           + ("..." if len(jobs) > 3 else ".") + _source_note(stats))
    return _result(Intent.FIND_JOBS, "Job Discovery Agent", "done", msg, data=data)


def find_similar_jobs(db: Session, user_id: int, params: StepParams, ctx: dict) -> AgentResult:
    cand = Candidate(db, user_id)
    ref = _jobs_by_ids(db, params.job_ids[:1])
    if not ref:
        ranking = _ranking_from_ctx(ctx)
        ref = _jobs_by_ids(db, [ranking[0]["job_id"]]) if ranking else []
    if not ref:
        return _result(Intent.FIND_SIMILAR_JOBS, "Job Discovery Agent", "needs_input",
                       "Tell me which job to compare against, e.g. \"Find jobs similar to job 12\".")
    q = _search_query(cand, params, params.count or 10)
    q.roles = []  # similarity decides relevance, not the profile's role list
    stats = discovery.refresh_sources(db, discovery.get_sources())
    jobs = discovery.similar_jobs(db, ref[0], q)
    msg = (f"Found {len(jobs)} job(s) similar to {ref[0].title} at {ref[0].company}"
           + (f", closest: {jobs[0]['title']} at {jobs[0]['company']}." if jobs else ".")
           + _source_note(stats))
    return _result(Intent.FIND_SIMILAR_JOBS, "Job Discovery Agent", "done", msg,
                   data={"reference_job_id": ref[0].id, "jobs": jobs, "sources": stats})


def track_applications(db: Session, user_id: int, params: StepParams, ctx: dict) -> AgentResult:
    rows = db.execute(
        select(Application, Job).join(Job, Job.id == Application.job_id)
        .where(Application.user_id == user_id).order_by(Application.updated_at.desc())
    ).all()
    apps = [{"application_id": a.id, "job_id": j.id, "title": j.title, "company": j.company,
             "status": a.status.value,
             "updated_at": a.updated_at.isoformat() if a.updated_at else None}
            for a, j in rows]
    counts: dict[str, int] = {}
    for a in apps:
        counts[a["status"]] = counts.get(a["status"], 0) + 1
    msg = (f"You have {len(apps)} application(s): "
           + ", ".join(f"{n} {s.replace('_', ' ')}" for s, n in counts.items())) if apps \
        else "You have no applications yet."
    return _result(Intent.TRACK_APPLICATIONS, "Application Tracker", "done", msg,
                   data={"applications": apps, "counts": counts})


def prepare_application(db: Session, user_id: int, params: StepParams, ctx: dict) -> AgentResult:
    """Propose drafted applications for submission (nothing is sent here).

    Drafting the application email arrives in Phase 5. Any application already in
    DRAFTED status (optionally filtered to referenced job ids) moves to
    PENDING_APPROVAL and goes to the approval gate.
    """
    q = (select(Application, Job).join(Job, Job.id == Application.job_id)
         .where(Application.user_id == user_id,
                Application.status == ApplicationStatus.DRAFTED))
    if params.job_ids:
        q = q.where(Application.job_id.in_(params.job_ids))
    rows = db.execute(q.order_by(Application.id)).all()
    if params.top_n:
        rows = rows[: params.top_n]
    proposals = []
    for app_row, job in rows:
        app_row.status = ApplicationStatus.PENDING_APPROVAL
        proposals.append({"target_type": "application", "target_id": app_row.id,
                          "action": "submit_application",
                          "summary": f"Submit application for {job.title} at {job.company}"})
    db.flush()
    if not proposals:
        return _result(Intent.PREPARE_APPLICATION, "Application Agent", "done",
                       "No drafted applications are ready to submit yet. Drafting them "
                       "automatically arrives in Phase 5.")
    return _result(Intent.PREPARE_APPLICATION, "Application Agent", "done",
                   f"{len(proposals)} application(s) are ready and waiting for your approval.",
                   proposals=proposals)


AGENTS: dict[Intent, Agent] = {
    Intent.FIND_JOBS: find_jobs,
    Intent.FIND_SIMILAR_JOBS: find_similar_jobs,
    Intent.ANALYZE_JD: analyze_jd,
    Intent.SKILL_GAP: skill_gap,
    Intent.TAILOR_RESUME: tailor_resume_agent,
    Intent.PREPARE_APPLICATION: prepare_application,
    Intent.INTERVIEW_PREP: _later(Intent.INTERVIEW_PREP, "Interview Agent", 5,
                                  "generate practice questions and score your answers"),
    Intent.FOLLOW_UP_EMAIL: _later(Intent.FOLLOW_UP_EMAIL, "Application Agent", 5,
                                   "draft a follow-up email for you to review"),
    Intent.TRACK_APPLICATIONS: track_applications,
}
