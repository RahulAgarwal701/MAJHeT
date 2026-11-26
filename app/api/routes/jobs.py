"""Jobs, analyses and reviewable drafts."""

import hashlib
from datetime import datetime, timezone
from typing import Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.db import get_db
from app.models import Document, DocumentKind, DocumentStatus, Job, JobAnalysis, User
from app.schemas import AnalysisOut, DocumentOut, JobOut
from app.services import audit

router = APIRouter(tags=["jobs & drafts"])


class JobIn(BaseModel):
    title: str = Field(min_length=1, max_length=300)
    company: str = Field(min_length=1, max_length=200)
    description: str = Field(min_length=20)
    location: str | None = None
    url: str | None = None
    employment_type: str | None = None


class DocumentEdit(BaseModel):
    content: str = Field(min_length=1)


class DocumentDecision(BaseModel):
    decision: Literal["approved", "rejected"]


def _user(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(404, "User not found")
    return user


# ---------------------------------------------------------------- jobs

@router.post("/jobs", response_model=JobOut, status_code=201)
def add_job(body: JobIn, db: Session = Depends(get_db)) -> Job:
    """Add a job by hand (automatic discovery arrives in Phase 4)."""
    key = body.url or f"{body.company}|{body.title}|{body.description[:500]}"
    ext = hashlib.sha1(key.encode()).hexdigest()[:16]
    job = Job(source="manual", external_id=ext, **body.model_dump())
    db.add(job)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        existing = db.scalar(select(Job).where(Job.source == "manual", Job.external_id == ext))
        raise HTTPException(409, f"This job was already added (id {existing.id})")
    return job


@router.get("/jobs", response_model=list[JobOut])
def list_jobs(limit: int = Query(50, ge=1, le=200), db: Session = Depends(get_db)) -> list[Job]:
    return list(db.scalars(select(Job).order_by(Job.id.desc()).limit(limit)))


@router.get("/jobs/{job_id}", response_model=JobOut)
def get_job(job_id: int, db: Session = Depends(get_db)) -> Job:
    job = db.get(Job, job_id)
    if not job:
        raise HTTPException(404, "Job not found")
    return job


# ---------------------------------------------------------------- analyses

@router.get("/users/{user_id}/analyses", response_model=list[AnalysisOut])
def list_analyses(user_id: int, job_id: int | None = None,
                  limit: int = Query(50, ge=1, le=200), db: Session = Depends(get_db)) -> list[AnalysisOut]:
    _user(db, user_id)
    q = (select(JobAnalysis, Job).join(Job, Job.id == JobAnalysis.job_id)
         .where(JobAnalysis.user_id == user_id))
    if job_id is not None:
        q = q.where(JobAnalysis.job_id == job_id)
    rows = db.execute(q.order_by(JobAnalysis.id.desc()).limit(limit)).all()
    return [AnalysisOut(**AnalysisOut.model_validate(a).model_dump(exclude={"job_title", "company"}),
                        job_title=j.title, company=j.company) for a, j in rows]


# ---------------------------------------------------------------- drafts

def _doc(db: Session, user_id: int, doc_id: int) -> Document:
    doc = db.get(Document, doc_id)
    if not doc or doc.user_id != user_id:
        raise HTTPException(404, "Document not found")
    return doc


@router.get("/users/{user_id}/documents", response_model=list[DocumentOut])
def list_documents(user_id: int, kind: DocumentKind | None = None,
                   status: DocumentStatus | None = None, job_id: int | None = None,
                   db: Session = Depends(get_db)) -> list[Document]:
    """Drafts produced by agents (tailored resumes, learning plans, ...)."""
    _user(db, user_id)
    q = select(Document).where(Document.user_id == user_id)
    if kind:
        q = q.where(Document.kind == kind)
    if status:
        q = q.where(Document.status == status)
    if job_id is not None:
        q = q.where(Document.job_id == job_id)
    return list(db.scalars(q.order_by(Document.id.desc())))


@router.get("/users/{user_id}/documents/{doc_id}", response_model=DocumentOut)
def get_document(user_id: int, doc_id: int, db: Session = Depends(get_db)) -> Document:
    return _doc(db, user_id, doc_id)


@router.put("/users/{user_id}/documents/{doc_id}", response_model=DocumentOut, status_code=201)
def edit_document(user_id: int, doc_id: int, body: DocumentEdit,
                  db: Session = Depends(get_db)) -> Document:
    """Save your edits as a new version (the original is kept)."""
    old = _doc(db, user_id, doc_id)
    latest = db.scalar(select(Document.version).where(
        Document.user_id == user_id, Document.job_id == old.job_id, Document.kind == old.kind)
        .order_by(Document.version.desc()).limit(1))
    new = Document(user_id=user_id, job_id=old.job_id, kind=old.kind,
                   version=(latest or 0) + 1, parent_id=old.id, content=body.content,
                   created_by="user")
    db.add(new)
    db.flush()
    audit.record(db, actor="user", action="document.edited", entity_type="document",
                 entity_id=new.id, user_id=user_id, details={"parent_id": old.id})
    db.commit()
    return new


@router.post("/users/{user_id}/documents/{doc_id}/decision", response_model=DocumentOut)
def decide_document(user_id: int, doc_id: int, body: DocumentDecision,
                    db: Session = Depends(get_db)) -> Document:
    """Approve or reject a draft. Approving one version supersedes earlier approved ones."""
    doc = _doc(db, user_id, doc_id)
    if doc.status != DocumentStatus.DRAFT:
        raise HTTPException(409, f"Already {doc.status.value}")
    doc.status = DocumentStatus(body.decision)
    if doc.status == DocumentStatus.APPROVED:
        for other in db.scalars(select(Document).where(
                Document.user_id == user_id, Document.job_id == doc.job_id,
                Document.kind == doc.kind, Document.id != doc.id,
                Document.status == DocumentStatus.APPROVED)):
            other.status = DocumentStatus.REJECTED
    audit.record(db, actor="user", action=f"document.{body.decision}", entity_type="document",
                 entity_id=doc.id, user_id=user_id,
                 details={"at": datetime.now(timezone.utc).isoformat()})
    db.commit()
    return doc
