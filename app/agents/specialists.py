"""Specialist agents the Supervisor delegates to.

Phase 2 wires every agent into the graph. Agents whose real logic lands in a
later phase return status "not_available_yet" so the orchestration, routing
and approval flow can be exercised end to end now.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.planner import Intent, StepParams
from app.models import Application, ApplicationStatus, Job

AgentResult = dict[str, Any]


def _result(intent: Intent, agent: str, status: str, message: str, data: Any = None,
            proposals: list[dict] | None = None) -> AgentResult:
    return {
        "intent": intent.value,
        "agent": agent,
        "status": status,
        "message": message,
        "data": data,
        "proposals": proposals or [],
    }


def _later(intent: Intent, agent: str, phase: int, what: str) -> Callable[..., AgentResult]:
    def run(db: Session, user_id: int, params: StepParams) -> AgentResult:
        return _result(intent, agent, "not_available_yet",
                       f"{agent} will {what}. It arrives in Phase {phase}.",
                       data={"received_params": params.model_dump(exclude_defaults=True)})
    run.__name__ = f"{intent.value}_agent"
    return run


def track_applications(db: Session, user_id: int, params: StepParams) -> AgentResult:
    rows = db.execute(
        select(Application, Job)
        .join(Job, Job.id == Application.job_id)
        .where(Application.user_id == user_id)
        .order_by(Application.updated_at.desc())
    ).all()
    apps = [
        {
            "application_id": a.id,
            "job_id": j.id,
            "title": j.title,
            "company": j.company,
            "status": a.status.value,
            "updated_at": a.updated_at.isoformat() if a.updated_at else None,
        }
        for a, j in rows
    ]
    counts: dict[str, int] = {}
    for a in apps:
        counts[a["status"]] = counts.get(a["status"], 0) + 1
    msg = (f"You have {len(apps)} application(s): "
           + ", ".join(f"{n} {s.replace('_', ' ')}" for s, n in counts.items())) if apps \
        else "You have no applications yet."
    return _result(Intent.TRACK_APPLICATIONS, "Application Tracker", "done", msg,
                   data={"applications": apps, "counts": counts})


def prepare_application(db: Session, user_id: int, params: StepParams) -> AgentResult:
    """Collect drafted applications and propose them for submission.

    Drafting the email/resume itself arrives with the Resume and Application agents
    (Phases 3 and 5). Here, any application already in DRAFTED status, optionally
    filtered to the referenced job ids, is moved to PENDING_APPROVAL and proposed.
    Nothing is sent: the proposals go to the approval gate.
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
        proposals.append({
            "target_type": "application",
            "target_id": app_row.id,
            "action": "submit_application",
            "summary": f"Submit application for {job.title} at {job.company}",
        })
    db.flush()
    if not proposals:
        return _result(Intent.PREPARE_APPLICATION, "Application Agent", "done",
                       "No drafted applications are ready to submit yet. Drafting them "
                       "automatically arrives in Phase 5.")
    return _result(Intent.PREPARE_APPLICATION, "Application Agent", "done",
                   f"{len(proposals)} application(s) are ready and waiting for your approval.",
                   proposals=proposals)


AGENTS: dict[Intent, Callable[[Session, int, StepParams], AgentResult]] = {
    Intent.FIND_JOBS: _later(Intent.FIND_JOBS, "Job Discovery Agent", 4,
                             "search job sources and save matching openings"),
    Intent.FIND_SIMILAR_JOBS: _later(Intent.FIND_SIMILAR_JOBS, "Job Discovery Agent", 4,
                                     "find openings similar to a job you choose"),
    Intent.ANALYZE_JD: _later(Intent.ANALYZE_JD, "JD Analyzer Agent", 3,
                              "extract requirements and rank jobs by fit score"),
    Intent.SKILL_GAP: _later(Intent.SKILL_GAP, "Skill Gap Agent", 3,
                             "list missing skills and build a learning plan"),
    Intent.TAILOR_RESUME: _later(Intent.TAILOR_RESUME, "Resume Agent", 3,
                                 "draft a tailored resume for you to review"),
    Intent.PREPARE_APPLICATION: prepare_application,
    Intent.INTERVIEW_PREP: _later(Intent.INTERVIEW_PREP, "Interview Agent", 5,
                                  "generate practice questions and score your answers"),
    Intent.FOLLOW_UP_EMAIL: _later(Intent.FOLLOW_UP_EMAIL, "Application Agent", 5,
                                   "draft a follow-up email for you to review"),
    Intent.TRACK_APPLICATIONS: track_applications,
}
