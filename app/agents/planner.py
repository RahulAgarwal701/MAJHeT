"""Supervisor planning: turn a natural-language command into an ordered plan.

Uses Claude (structured output) when an API key is configured, otherwise a
deterministic keyword planner so the system still works offline and in tests.
"""

from __future__ import annotations

import enum
import logging
import re

import anthropic
from pydantic import BaseModel, Field

from app.config import get_settings
from app.llm import get_claude

log = logging.getLogger(__name__)


class Intent(str, enum.Enum):
    FIND_JOBS = "find_jobs"
    FIND_SIMILAR_JOBS = "find_similar_jobs"
    ANALYZE_JD = "analyze_jd"
    SKILL_GAP = "skill_gap"
    TAILOR_RESUME = "tailor_resume"
    PREPARE_APPLICATION = "prepare_application"
    INTERVIEW_PREP = "interview_prep"
    FOLLOW_UP_EMAIL = "follow_up_email"
    TRACK_APPLICATIONS = "track_applications"


# Canonical pipeline order: discovery feeds analysis, which feeds drafting.
INTENT_ORDER = list(Intent)


class StepParams(BaseModel):
    roles: list[str] = Field(default_factory=list, description="Job titles to target")
    locations: list[str] = Field(default_factory=list)
    company_types: list[str] = Field(default_factory=list, description="e.g. product-based, startup")
    companies: list[str] = Field(default_factory=list, description="Specific company names")
    count: int | None = Field(default=None, description="How many jobs to find")
    top_n: int | None = Field(default=None, description="How many top results to act on")
    job_ids: list[int] = Field(default_factory=list, description="Job ids the user referenced")
    job_description: str | None = Field(default=None, description="JD text pasted by the user")
    experience_level: str | None = None


class PlanStep(BaseModel):
    intent: Intent
    params: StepParams = Field(default_factory=StepParams)


class CommandPlan(BaseModel):
    steps: list[PlanStep]
    summary: str = Field(description="One sentence restating what the user asked for")
    planner: str = "rules"


SYSTEM_PROMPT = """You are the Supervisor of a job-search assistant for one candidate.
Turn the candidate's request into an ordered list of steps for specialist agents.

Available intents:
- find_jobs: search for openings (roles, locations, company types, count)
- find_similar_jobs: find openings similar to a referenced job
- analyze_jd: analyze job descriptions and rank them against the candidate's resume
- skill_gap: compare resume skills with job requirements; produce a learning plan
- tailor_resume: draft a tailored resume for specific jobs (top_n if given)
- prepare_application: draft application emails / packages for specific jobs; they are
  only sent after the candidate approves each one
- interview_prep: interview preparation plan, practice questions, answer evaluation
- follow_up_email: draft a follow-up email for an existing application
- track_applications: report the status of the candidate's applications

Rules:
- Include only the steps the request needs, in the order they should run.
- Use the candidate profile to fill roles/locations only when the request implies "my profile".
- Put pasted job description text in job_description verbatim.
- Never invent job ids."""


def plan_command(text: str, profile: dict | None = None) -> CommandPlan:
    client = get_claude()
    if client is not None:
        try:
            return _plan_with_claude(client, text, profile or {})
        except (anthropic.APIError, ValueError) as e:
            log.warning("Claude planning failed (%s); using rule-based planner", e)
    return plan_with_rules(text, profile or {})


def _plan_with_claude(client: anthropic.Anthropic, text: str, profile: dict) -> CommandPlan:
    response = client.messages.parse(
        model=get_settings().claude_model,
        max_tokens=4000,
        system=SYSTEM_PROMPT,
        output_config={"effort": "low"},
        messages=[
            {
                "role": "user",
                "content": f"<candidate_profile>\n{profile}\n</candidate_profile>\n\n"
                f"<request>\n{text}\n</request>",
            }
        ],
        output_format=CommandPlan,
    )
    if response.stop_reason == "refusal" or response.parsed_output is None:
        raise ValueError(f"no plan returned (stop_reason={response.stop_reason})")
    plan = response.parsed_output
    if not plan.steps:
        raise ValueError("empty plan")
    plan.planner = "claude"
    return plan


# ---------------------------------------------------------------------------
# Offline rule-based planner
# ---------------------------------------------------------------------------

_RULES: list[tuple[Intent, list[str]]] = [
    (Intent.TRACK_APPLICATIONS, [r"\btrack\b", r"status of my application", r"application status"]),
    (Intent.FOLLOW_UP_EMAIL, [r"follow[\s-]?up"]),
    (Intent.FIND_SIMILAR_JOBS, [r"similar (?:to|jobs|roles|openings)", r"jobs like"]),
    (Intent.INTERVIEW_PREP, [r"interview", r"prepare me for"]),
    (Intent.FIND_JOBS, [r"\b(?:find|search|discover|look for|get)\b.*\b(?:jobs?|roles?|openings?|opportunit\w+|internships?|positions?)\b"]),
    (Intent.ANALYZE_JD, [r"analy[sz]e", r"\brank\b", r"job descriptions?", r"\bjds?\b", r"skill match"]),
    (Intent.SKILL_GAP, [r"skill[\s-]?gaps?", r"\bgaps?\b", r"missing skills", r"learning plan"]),
    (Intent.TAILOR_RESUME, [r"tailor", r"customi[sz]e.*resume", r"resumes? for"]),
    (Intent.PREPARE_APPLICATION, [r"application emails?", r"\bapply\b", r"submit", r"cover letters?", r"prepare (?:the |my )?applications?"]),
]

_KNOWN_ROLES = ["AI/ML Engineer", "ML Engineer", "SDE", "Software Engineer", "Data Scientist",
                "AI Agent Engineer", "Data Analyst", "Backend Engineer", "Full Stack Developer"]
_KNOWN_LOCATIONS = ["India", "Bangalore", "Bengaluru", "Hyderabad", "Pune", "Chennai", "Mumbai",
                    "Delhi", "Gurgaon", "Gurugram", "Noida", "Remote"]
_COMPANY_TYPES = ["product-based", "service-based", "startup", "MNC", "FAANG"]


def _find_terms(text: str, terms: list[str]) -> list[str]:
    return [t for t in terms if re.search(rf"(?<!\w){re.escape(t)}(?!\w)", text, re.IGNORECASE)]


def plan_with_rules(text: str, profile: dict) -> CommandPlan:
    lowered = text.lower()
    intents = {intent for intent, pats in _RULES if any(re.search(p, lowered) for p in pats)}
    if Intent.FIND_SIMILAR_JOBS in intents:
        intents.discard(Intent.FIND_JOBS)  # "find jobs similar to..." is one step
    if not intents:
        intents = {Intent.FIND_JOBS} if "job" in lowered else set()

    count = re.search(r"\b(?:find|search|get|discover)\s+(\d{1,3})\b", lowered)
    top = re.search(r"\btop\s+(\d{1,3})\b", lowered)
    roles = _find_terms(text, profile.get("target_roles", []) + _KNOWN_ROLES)
    if not roles and re.search(r"\bmy profile\b", lowered):
        roles = profile.get("target_roles", [])
    locations = _find_terms(text, profile.get("preferred_locations", []) + _KNOWN_LOCATIONS)
    company_types = [c.lower() for c in _find_terms(text.replace("product based", "product-based"), _COMPANY_TYPES)]
    companies = re.findall(r"\bfor (?:a |an )?([A-Z][\w&.]+)(?: \w+)? interview", text)
    job_ids = [int(x) for x in re.findall(r"\bjob\s*#?\s*(\d+)\b", lowered)]
    jd = None
    m = re.search(r"job description[:\-]\s*(.+)", text, re.IGNORECASE | re.DOTALL)
    if m and len(m.group(1).strip()) > 40:
        jd = m.group(1).strip()

    params = StepParams(
        roles=list(dict.fromkeys(roles)),
        locations=list(dict.fromkeys(locations)),
        company_types=list(dict.fromkeys(company_types)),
        companies=companies,
        count=int(count.group(1)) if count else None,
        top_n=int(top.group(1)) if top else None,
        job_ids=job_ids,
        job_description=jd,
        experience_level="fresher" if re.search(r"entry[\s-]level|fresher|graduate", lowered) else None,
    )
    steps = [PlanStep(intent=i, params=params) for i in INTENT_ORDER if i in intents]
    summary = text.strip().split("\n")[0][:200]
    return CommandPlan(steps=steps, summary=summary, planner="rules")
