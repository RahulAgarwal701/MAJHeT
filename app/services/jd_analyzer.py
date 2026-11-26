"""Job description analysis and resume fit scoring.

Requirement extraction is rule-based with an optional Claude refinement.
Fit scoring is always deterministic so rankings are explainable and stable:

    fit = 100 * (0.70 * required_coverage
                 + 0.10 * nice_to_have_coverage
                 + 0.20 * experience_fit)

When a posting lists no nice-to-have skills, their 0.10 moves onto required.
Experience weighs more than nice-to-haves because "N+ years" is often a hard
screening filter: each year short of the requirement halves experience_fit.
"""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from app.llm import claude_structured
from app.services.resume_parser import SKILL_PATTERNS, extract_skills

W_REQUIRED, W_NICE, W_EXPERIENCE = 0.70, 0.10, 0.20

_NICE_MARKERS = re.compile(
    r"nice[\s-]to[\s-]have|preferred|bonus|good to have|plus\b|desirable|optional|"
    r"would be great|is a plus|added advantage", re.IGNORECASE)
_REQUIRED_MARKERS = re.compile(
    r"requirements?|required|must[\s-]have|qualifications|what you.ll need|you have|"
    r"minimum|mandatory|responsibilities", re.IGNORECASE)
_YEARS = re.compile(r"(\d{1,2})\s*(?:\+|-\s*\d{1,2})?\s*(?:years?|yrs?)", re.IGNORECASE)
_EDU = re.compile(r"\b(B\.?\s?Tech|B\.?E\.?|B\.?S\.?c?|M\.?\s?Tech|M\.?S\.?|Ph\.?D|Bachelor'?s|Master'?s|MCA|BCA)\b",
                  re.IGNORECASE)

EXPERIENCE_YEARS = {"fresher": (0, 1), "junior": (1, 3), "mid": (3, 6), "senior": (6, 50)}


class JDRequirements(BaseModel):
    required_skills: list[str] = Field(default_factory=list)
    nice_to_have_skills: list[str] = Field(default_factory=list)
    min_years: int | None = None
    education: list[str] = Field(default_factory=list)
    summary: str = ""
    extractor: str = "rules"


def extract_requirements_rules(jd: str) -> JDRequirements:
    required: list[str] = []
    nice: list[str] = []
    mode = "required"
    # Work sentence by sentence so "Python required. Docker is a plus." splits correctly.
    pieces = [p for line in jd.splitlines() for p in re.split(r"(?<=[.;!?])\s+", line)]
    for piece in pieces:
        stripped = piece.strip()
        if not stripped:
            continue
        is_heading = len(stripped) < 60 and (stripped.endswith(":") or stripped.isupper())
        if _NICE_MARKERS.search(stripped) and (is_heading or not extract_skills(stripped)):
            mode = "nice"
        elif is_heading and _REQUIRED_MARKERS.search(stripped):
            mode = "required"
        skills = extract_skills(stripped)
        # An inline marker ("Docker is a plus") makes just this line nice-to-have.
        target = nice if (mode == "nice" or _NICE_MARKERS.search(stripped)) else required
        target.extend(skills)

    required = list(dict.fromkeys(required))
    nice = [s for s in dict.fromkeys(nice) if s not in required]
    years = [int(m) for m in _YEARS.findall(jd) if int(m) < 40]
    edu = list(dict.fromkeys(m.strip() for m in _EDU.findall(jd)))
    first = next((l.strip() for l in jd.splitlines() if l.strip()), "")
    return JDRequirements(required_skills=required, nice_to_have_skills=nice,
                          min_years=min(years) if years else None, education=edu,
                          summary=first[:200])


_SYSTEM = f"""You extract structured requirements from a job description.
Use these canonical skill names whenever one applies: {", ".join(SKILL_PATTERNS)}.
Other important skills may be added in short canonical form.
required_skills: what the posting says is required. nice_to_have_skills: preferred / bonus.
min_years: minimum years of experience asked for (null if not stated).
summary: one sentence on the role. Do not invent requirements that are not in the text."""


def extract_requirements(jd: str) -> JDRequirements:
    rules = extract_requirements_rules(jd)
    refined = claude_structured(_SYSTEM, f"<job_description>\n{jd}\n</job_description>",
                                JDRequirements)
    if refined is None or not (refined.required_skills or refined.nice_to_have_skills):
        return rules
    refined.extractor = "claude"
    return refined


def _norm(s: str) -> str:
    return re.sub(r"[^a-z0-9+#]", "", s.lower())


def _experience_fit(level: str | None, min_years: int | None) -> float:
    if min_years is None or level is None:
        return 1.0
    lo, hi = EXPERIENCE_YEARS.get(level, (0, 1))
    if min_years <= hi:
        return 1.0
    gap = min_years - hi
    return max(0.0, 1.0 - 0.5 * gap)  # 2+ years short reaches 0


def score_fit(candidate_skills: list[str], req: JDRequirements,
              experience_level: str | None) -> dict:
    have = {_norm(s) for s in candidate_skills}
    matched = [s for s in req.required_skills if _norm(s) in have]
    missing = [s for s in req.required_skills if _norm(s) not in have]
    nice_matched = [s for s in req.nice_to_have_skills if _norm(s) in have]
    nice_missing = [s for s in req.nice_to_have_skills if _norm(s) not in have]

    req_cov = len(matched) / len(req.required_skills) if req.required_skills else 1.0
    nice_cov = len(nice_matched) / len(req.nice_to_have_skills) if req.nice_to_have_skills else 0.0
    exp = _experience_fit(experience_level, req.min_years)
    # A posting with no nice-to-have list shouldn't get free points over one that has
    # a list: move that weight onto the required skills instead.
    w_req, w_nice = (W_REQUIRED, W_NICE) if req.nice_to_have_skills else (W_REQUIRED + W_NICE, 0.0)
    score = round(100 * (w_req * req_cov + w_nice * nice_cov + W_EXPERIENCE * exp), 1)
    return {
        "fit_score": score,
        "matched_skills": matched + nice_matched,
        "missing_required": missing,
        "missing_nice_to_have": nice_missing,
        "breakdown": {"required_coverage": round(req_cov, 3),
                      "nice_to_have_coverage": round(nice_cov, 3),
                      "experience_fit": round(exp, 3)},
    }
