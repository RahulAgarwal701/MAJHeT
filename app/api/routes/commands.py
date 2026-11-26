from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents import runner
from app.auth import authorize_path_user
from app.db import get_db, get_session_factory
from app.models import AgentRun, Approval, ApprovalDecision, RunStatus, User
from app.schemas import ApprovalOut, RunOut
from app.services import audit

router = APIRouter(prefix="/users/{user_id}", tags=["supervisor"], dependencies=[Depends(authorize_path_user)])


class CommandIn(BaseModel):
    text: str = Field(min_length=3, max_length=5000,
                      examples=["Find 20 entry-level AI/ML Engineer jobs in India and "
                                "prepare applications for the top 5"])


class DecisionIn(BaseModel):
    decision: Literal["approved", "rejected"]
    comment: str = ""


def _user(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    return user


def _run_out(db: Session, run: AgentRun) -> RunOut:
    out = RunOut.model_validate(run)
    out.pending_approvals = [ApprovalOut.model_validate(a) for a in runner.pending_approvals(db, run.id)]
    return out


@router.post("/commands", response_model=RunOut, status_code=201)
def run_command(user_id: int, body: CommandIn, db: Session = Depends(get_db),
                session_factory=Depends(get_session_factory)) -> RunOut:
    """Give the Supervisor a natural-language command."""
    _user(db, user_id)
    run = runner.start_run(db, session_factory, user_id, body.text.strip())
    return _run_out(db, run)


@router.get("/runs", response_model=list[RunOut])
def list_runs(user_id: int, limit: int = Query(20, ge=1, le=100),
              db: Session = Depends(get_db)) -> list[RunOut]:
    _user(db, user_id)
    runs = db.scalars(select(AgentRun).where(AgentRun.user_id == user_id)
                      .order_by(AgentRun.created_at.desc()).limit(limit))
    return [_run_out(db, r) for r in runs]


@router.get("/runs/{run_id}", response_model=RunOut)
def get_run(user_id: int, run_id: str, db: Session = Depends(get_db)) -> RunOut:
    run = db.get(AgentRun, run_id)
    if not run or run.user_id != user_id:
        raise HTTPException(404, "Run not found")
    return _run_out(db, run)


@router.get("/approvals", response_model=list[ApprovalOut])
def list_approvals(user_id: int, decision: ApprovalDecision | None = ApprovalDecision.PENDING,
                   db: Session = Depends(get_db)) -> list[Approval]:
    """Approvals waiting on you (pass decision= to see others)."""
    _user(db, user_id)
    q = select(Approval).where(Approval.user_id == user_id)
    if decision is not None:
        q = q.where(Approval.decision == decision)
    return list(db.scalars(q.order_by(Approval.id)))


@router.post("/approvals/{approval_id}/decision", response_model=RunOut)
def decide(user_id: int, approval_id: int, body: DecisionIn, db: Session = Depends(get_db),
           session_factory=Depends(get_session_factory)) -> RunOut:
    """Approve or reject one proposed action. The run resumes when all are decided."""
    approval = db.get(Approval, approval_id)
    if not approval or approval.user_id != user_id:
        raise HTTPException(404, "Approval not found")
    if approval.decision != ApprovalDecision.PENDING:
        raise HTTPException(409, f"Already {approval.decision.value}")
    approval.decision = ApprovalDecision(body.decision)
    approval.comment = body.comment
    approval.decided_at = datetime.now(timezone.utc)
    audit.record(db, actor="user", action=f"approval.{body.decision}", entity_type="approval",
                 entity_id=approval.id, user_id=user_id, details={"run_id": approval.run_id})
    db.commit()

    run = db.get(AgentRun, approval.run_id) if approval.run_id else None
    if run is None:
        raise HTTPException(409, "This approval is not attached to a run")
    if run.status == RunStatus.AWAITING_APPROVAL:
        run = runner.resume_if_ready(db, session_factory, run)
    return _run_out(db, run)
