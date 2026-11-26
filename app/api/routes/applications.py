"""Applications you are tracking, plus the interview answer evaluator."""

from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth import authorize_path_user
from app.config import get_settings
from app.db import get_db
from app.models import Application, ApplicationStatus, Document, Job, User
from app.schemas import ApplicationOut
from app.services import audit
from app.services.interview import AnswerEvaluation, evaluate_answer

router = APIRouter(prefix="/users/{user_id}", tags=["applications & interviews"],
                   dependencies=[Depends(authorize_path_user)])

# Statuses you can set yourself, e.g. after applying on a company website.
# PENDING_APPROVAL / APPROVED are only ever set by the approval flow.
USER_SETTABLE = Literal["shortlisted", "submitted", "interviewing", "offer", "rejected", "withdrawn"]


class ApplicationPatch(BaseModel):
    recipient_email: EmailStr | None = None
    notes: str | None = None
    status: USER_SETTABLE | None = None


class EvaluateIn(BaseModel):
    question: str = Field(min_length=5, max_length=2000)
    answer: str = Field(min_length=1, max_length=10000)
    job_id: int | None = None


def _user(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    return user


def _out(db: Session, app_row: Application) -> ApplicationOut:
    job = db.get(Job, app_row.job_id)
    out = ApplicationOut.model_validate(app_row)
    out.title, out.company, out.apply_url = job.title, job.company, job.url
    for field, doc_id in (("email_draft", app_row.email_document_id),
                          ("resume_draft", app_row.resume_document_id)):
        doc = db.get(Document, doc_id) if doc_id else None
        setattr(out, field, doc.content if doc else None)
    return out


def _app(db: Session, user_id: int, app_id: int) -> Application:
    app_row = db.get(Application, app_id)
    if not app_row or app_row.user_id != user_id:
        raise HTTPException(404, "Application not found")
    return app_row


@router.get("/applications", response_model=list[ApplicationOut])
def list_applications(user_id: int, status: ApplicationStatus | None = None,
                      db: Session = Depends(get_db)) -> list[ApplicationOut]:
    _user(db, user_id)
    q = select(Application).where(Application.user_id == user_id)
    if status:
        q = q.where(Application.status == status)
    return [_out(db, a) for a in db.scalars(q.order_by(Application.updated_at.desc()))]


@router.get("/applications/{app_id}", response_model=ApplicationOut)
def get_application(user_id: int, app_id: int, db: Session = Depends(get_db)) -> ApplicationOut:
    return _out(db, _app(db, user_id, app_id))


@router.patch("/applications/{app_id}", response_model=ApplicationOut)
def update_application(user_id: int, app_id: int, body: ApplicationPatch,
                       db: Session = Depends(get_db)) -> ApplicationOut:
    """Set the email address to apply to, add notes, or record progress yourself."""
    app_row = _app(db, user_id, app_id)
    changes = body.model_dump(exclude_unset=True)
    if "recipient_email" in changes:
        # Changing it while an approval is pending would make the approval text wrong.
        if app_row.status not in (ApplicationStatus.SHORTLISTED, ApplicationStatus.DRAFTED,
                                  ApplicationStatus.DECLINED_BY_USER):
            raise HTTPException(409, f"Can't change the recipient while the application is "
                                     f"{app_row.status.value}; set it before asking for approval")
        app_row.recipient_email = changes["recipient_email"]
    if "notes" in changes:
        app_row.notes = changes["notes"] or ""
    if changes.get("status"):
        app_row.status = ApplicationStatus(changes["status"])
        if app_row.status == ApplicationStatus.SUBMITTED and not app_row.submitted_at:
            app_row.submitted_at = datetime.now(timezone.utc)
    audit.record(db, actor="user", action="application.updated", entity_type="application",
                 entity_id=app_row.id, user_id=user_id, details={"fields": sorted(changes)})
    db.commit()
    return _out(db, app_row)


@router.get("/email-settings")
def email_settings(user_id: int, db: Session = Depends(get_db)) -> dict:
    """Where approved emails will go right now (no secrets returned)."""
    _user(db, user_id)
    s = get_settings()
    return {"mode": s.email_mode, "redirect_to": s.email_redirect_to,
            "smtp_configured": bool(s.smtp_username and s.smtp_password),
            "from": s.smtp_from or s.smtp_username, "outbox_dir": s.outbox_dir}


@router.post("/interview/evaluate", response_model=AnswerEvaluation)
def evaluate(user_id: int, body: EvaluateIn, db: Session = Depends(get_db)) -> AnswerEvaluation:
    """Score a practice interview answer and get strengths, weak areas and tips."""
    _user(db, user_id)
    job = db.get(Job, body.job_id) if body.job_id else None
    if body.job_id and job is None:
        raise HTTPException(404, "Job not found")
    result = evaluate_answer(body.question, body.answer, job.title if job else None)
    audit.record(db, actor="Interview Agent", action="interview.answer_evaluated",
                 entity_type="job", entity_id=body.job_id, user_id=user_id,
                 details={"score": result.score, "evaluator": result.evaluator})
    db.commit()
    return result
