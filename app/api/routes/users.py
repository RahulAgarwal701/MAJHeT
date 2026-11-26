import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, HTTPException, UploadFile, status
from pydantic import ValidationError
from sqlalchemy import select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.config import get_settings
from app.db import get_db
from app.models import CareerProfile, Resume, User
from app.schemas import (
    ProfileIn,
    ProfileOut,
    ProfilePatch,
    ResumeDetail,
    ResumeOut,
    UserCreate,
    UserOut,
)
from app.services import audit
from app.services.resume_parser import UnsupportedResumeError, parse_resume

router = APIRouter(prefix="/users", tags=["onboarding"])


def _get_user(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if not user:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "User not found")
    return user


def _primary_resume(db: Session, user_id: int) -> Resume | None:
    return db.scalar(
        select(Resume)
        .where(Resume.user_id == user_id, Resume.is_primary.is_(True))
        .order_by(Resume.id.desc())
    )


def _profile_out(db: Session, profile: CareerProfile) -> ProfileOut:
    out = ProfileOut.model_validate(profile)
    resume = _primary_resume(db, profile.user_id)
    out.resume_skills = (resume.parsed or {}).get("skills", []) if resume else []
    return out


@router.post("", response_model=UserOut, status_code=status.HTTP_201_CREATED)
def create_user(body: UserCreate, db: Session = Depends(get_db)) -> User:
    user = User(full_name=body.full_name, email=body.email)
    db.add(user)
    try:
        db.flush()
    except IntegrityError:
        db.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered")
    audit.record(db, actor="user", action="user.created", entity_type="user", entity_id=user.id, user_id=user.id)
    db.commit()
    return user


@router.get("", response_model=list[UserOut])
def list_users(db: Session = Depends(get_db)) -> list[User]:
    """Local, single-machine app: lets the dashboard pick a profile."""
    return list(db.scalars(select(User).order_by(User.id)))


@router.get("/{user_id}", response_model=UserOut)
def get_user(user_id: int, db: Session = Depends(get_db)) -> User:
    return _get_user(db, user_id)


@router.put("/{user_id}/profile", response_model=ProfileOut)
def upsert_profile(user_id: int, body: ProfileIn, db: Session = Depends(get_db)) -> ProfileOut:
    user = _get_user(db, user_id)
    data = body.model_dump(mode="json")
    profile = user.profile
    if profile is None:
        profile = CareerProfile(user_id=user.id, **data)
        db.add(profile)
    else:
        for key, value in data.items():
            setattr(profile, key, value)
    db.flush()
    audit.record(db, actor="user", action="profile.saved", entity_type="career_profile", entity_id=profile.id, user_id=user.id)
    db.commit()
    return _profile_out(db, profile)


@router.patch("/{user_id}/profile", response_model=ProfileOut)
def patch_profile(user_id: int, body: ProfilePatch, db: Session = Depends(get_db)) -> ProfileOut:
    user = _get_user(db, user_id)
    if user.profile is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Profile not set up yet; use PUT first")
    changes = body.model_dump(mode="json", exclude_unset=True)
    # Re-validate the merged profile so list cleaning and job-type checks apply.
    current = ProfileIn.model_validate(user.profile, from_attributes=True).model_dump(mode="json")
    try:
        merged = ProfileIn.model_validate({**current, **changes}).model_dump(mode="json")
    except ValidationError as e:
        raise HTTPException(422, e.errors(include_url=False, include_context=False))
    for key in changes:
        setattr(user.profile, key, merged[key])
    audit.record(db, actor="user", action="profile.updated", entity_type="career_profile", entity_id=user.profile.id, user_id=user.id, details={"fields": sorted(changes)})
    db.commit()
    return _profile_out(db, user.profile)


@router.get("/{user_id}/profile", response_model=ProfileOut)
def get_profile(user_id: int, db: Session = Depends(get_db)) -> ProfileOut:
    user = _get_user(db, user_id)
    if user.profile is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Profile not set up yet")
    return _profile_out(db, user.profile)


@router.post("/{user_id}/resumes", response_model=ResumeOut, status_code=status.HTTP_201_CREATED)
async def upload_resume(user_id: int, file: UploadFile, db: Session = Depends(get_db)) -> Resume:
    user = _get_user(db, user_id)
    settings = get_settings()
    data = await file.read()
    if not data:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Empty file")
    if len(data) > settings.max_resume_bytes:
        raise HTTPException(413, "Resume too large (max 5 MB)")

    filename = Path(file.filename or "resume").name
    try:
        raw_text, parsed = parse_resume(data, file.content_type or "", filename)
    except UnsupportedResumeError as e:
        raise HTTPException(status.HTTP_415_UNSUPPORTED_MEDIA_TYPE, str(e))
    except Exception:
        raise HTTPException(422, "Could not read this file; is it a valid PDF or DOCX?")

    upload_dir = Path(settings.upload_dir) / str(user.id)
    upload_dir.mkdir(parents=True, exist_ok=True)
    path = upload_dir / f"{uuid.uuid4().hex}{Path(filename).suffix.lower()}"
    path.write_bytes(data)

    db.execute(update(Resume).where(Resume.user_id == user.id).values(is_primary=False))
    resume = Resume(
        user_id=user.id,
        filename=filename,
        content_type=file.content_type or "application/octet-stream",
        storage_path=str(path),
        raw_text=raw_text,
        parsed=parsed.to_dict(),
        is_primary=True,
    )
    db.add(resume)
    db.flush()
    audit.record(db, actor="user", action="resume.uploaded", entity_type="resume", entity_id=resume.id, user_id=user.id, details={"skills_found": len(parsed.skills)})
    db.commit()
    return resume


@router.get("/{user_id}/resumes", response_model=list[ResumeOut])
def list_resumes(user_id: int, db: Session = Depends(get_db)) -> list[Resume]:
    return _get_user(db, user_id).resumes


@router.get("/{user_id}/resumes/{resume_id}", response_model=ResumeDetail)
def get_resume(user_id: int, resume_id: int, db: Session = Depends(get_db)) -> Resume:
    resume = db.get(Resume, resume_id)
    if not resume or resume.user_id != user_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Resume not found")
    return resume
