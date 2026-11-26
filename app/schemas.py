from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr, Field, field_validator

from app.models import ExperienceLevel

JOB_TYPES = {"internship", "full_time", "part_time", "contract"}


class ORM(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class UserCreate(BaseModel):
    full_name: str = Field(min_length=1, max_length=200)
    email: EmailStr | None = None


class UserOut(ORM):
    id: int
    full_name: str
    email: str | None
    created_at: datetime


class CompanyPreferences(BaseModel):
    prefer: list[str] = []  # e.g. "product-based", "startup"
    avoid: list[str] = []
    target_companies: list[str] = []


def _clean(values: list[str]) -> list[str]:
    return list(dict.fromkeys(v.strip() for v in values if v and v.strip()))


class ProfileBase(BaseModel):
    target_roles: list[str] = []
    preferred_locations: list[str] = []
    experience_level: ExperienceLevel = ExperienceLevel.FRESHER
    preferred_skills: list[str] = []
    job_types: list[str] = []
    min_salary: int | None = Field(default=None, ge=0)
    salary_currency: str = "INR"
    company_preferences: CompanyPreferences = CompanyPreferences()

    @field_validator("target_roles", "preferred_locations", "preferred_skills")
    @classmethod
    def strip_lists(cls, v: list[str]) -> list[str]:
        return _clean(v)

    @field_validator("job_types")
    @classmethod
    def check_job_types(cls, v: list[str]) -> list[str]:
        v = _clean([x.lower().replace("-", "_").replace(" ", "_") for x in v])
        bad = set(v) - JOB_TYPES
        if bad:
            raise ValueError(f"unknown job types {sorted(bad)}; allowed: {sorted(JOB_TYPES)}")
        return v


class ProfileIn(ProfileBase):
    pass


class ProfilePatch(BaseModel):
    target_roles: list[str] | None = None
    preferred_locations: list[str] | None = None
    experience_level: ExperienceLevel | None = None
    preferred_skills: list[str] | None = None
    job_types: list[str] | None = None
    min_salary: int | None = Field(default=None, ge=0)
    salary_currency: str | None = None
    company_preferences: CompanyPreferences | None = None


class ProfileOut(ProfileBase, ORM):
    id: int
    user_id: int
    updated_at: datetime
    resume_skills: list[str] = []  # skills detected in the primary resume


class ResumeOut(ORM):
    id: int
    filename: str
    content_type: str
    is_primary: bool
    uploaded_at: datetime
    parsed: dict


class ResumeDetail(ResumeOut):
    raw_text: str


class JobOut(ORM):
    id: int
    source: str
    title: str
    company: str
    location: str | None
    url: str | None
    employment_type: str | None
    description: str
    discovered_at: datetime


class AnalysisOut(ORM):
    id: int
    job_id: int
    resume_id: int | None
    fit_score: float
    required_skills: list[str]
    matched_skills: list[str]
    missing_skills: list[str]
    summary: str
    created_at: datetime
    job_title: str = ""
    company: str = ""


class DocumentOut(ORM):
    id: int
    job_id: int | None
    kind: str
    status: str
    version: int
    parent_id: int | None
    content: str
    created_by: str
    created_at: datetime


class ApplicationOut(ORM):
    id: int
    job_id: int
    status: str
    recipient_email: str | None
    notes: str
    email_document_id: int | None
    resume_document_id: int | None
    submitted_at: datetime | None
    deliveries: list
    updated_at: datetime
    title: str = ""
    company: str = ""
    apply_url: str | None = None
    email_draft: str | None = None
    resume_draft: str | None = None


class ApprovalOut(ORM):
    id: int
    run_id: str | None
    target_type: str
    target_id: int
    action: str
    summary: str
    requested_by: str
    decision: str
    comment: str
    created_at: datetime
    decided_at: datetime | None


class RunOut(ORM):
    id: str
    command: str
    status: str
    plan: dict
    results: list
    execution: list
    summary: str
    error: str | None
    created_at: datetime
    pending_approvals: list[ApprovalOut] = []
