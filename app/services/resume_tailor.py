"""Tailored resume drafts.

Hard rule: a tailored resume may reorder, emphasise and rephrase what is in the
candidate's resume, but must never add skills or experience they don't have.
Claude's rewrite is checked against that rule and discarded if it breaks it.
"""

from __future__ import annotations

import re

from app.llm import claude_text
from app.services.resume_parser import extract_skills

SECTION_ORDER = ["summary", "experience", "projects", "education", "certifications", "achievements"]
_TITLES = {"summary": "Summary", "experience": "Experience", "projects": "Projects",
           "education": "Education", "certifications": "Certifications",
           "achievements": "Achievements", "skills": "Skills"}
LEVEL_WORDS = {"fresher": "Entry-level", "junior": "Early-career", "mid": "Experienced",
               "senior": "Senior"}


def _bullets(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        line = line.strip().lstrip("-•*·").strip()
        if line:
            out.append(line)
    return out


def _rank_lines(lines: list[str], skills: list[str]) -> list[str]:
    def hits(line: str) -> int:
        return len(set(extract_skills(line)) & set(skills))
    return sorted(lines, key=lambda l: -hits(l))  # stable: keeps original order on ties


def tailor_rules(parsed: dict, raw_text: str, job: dict, fit: dict,
                 experience_level: str | None) -> str:
    resume_skills: list[str] = parsed.get("skills", [])
    matched = [s for s in fit.get("matched_skills", []) if s in resume_skills]
    other = [s for s in resume_skills if s not in matched]
    sections: dict[str, str] = parsed.get("sections", {})

    name = parsed.get("name") or "Your Name"
    contact = " | ".join(parsed.get("emails", [])[:1] + parsed.get("phones", [])[:1]
                         + parsed.get("links", [])[:2])
    lines = [f"# {name}"]
    if contact:
        lines.append(contact)
    lines.append("")

    level = LEVEL_WORDS.get(experience_level or "", "")
    focus = ", ".join(matched[:5]) or ", ".join(resume_skills[:5])
    summary = (f"{level + ' ' if level else ''}candidate targeting the {job['title']} role at "
               f"{job['company']}, with hands-on experience in {focus}.").strip()
    if sections.get("summary"):
        summary += " " + " ".join(_bullets(sections["summary"]))
    lines += ["## Summary", summary, ""]

    if resume_skills:
        lines += ["## Skills", ", ".join(matched + other), ""]

    for key in SECTION_ORDER[1:]:
        body = sections.get(key)
        if not body:
            continue
        items = _bullets(body)
        if key in ("experience", "projects"):
            items = _rank_lines(items, matched)
        lines += [f"## {_TITLES[key]}"] + [f"- {i}" for i in items] + [""]

    if len(lines) <= 6 and raw_text.strip():
        # Couldn't detect sections: keep the original content rather than lose it.
        lines += ["## Details"] + [f"- {l}" for l in _bullets(raw_text)[1:]] + [""]
    return "\n".join(lines).strip() + "\n"


_SYSTEM = """You tailor a candidate's resume to one job. Output the full resume in Markdown.
Rules (strict):
- Use ONLY facts present in the original resume. Never add a skill, tool, employer, title,
  date, metric or achievement that is not in it.
- You may reorder sections and bullets, rephrase for clarity, and emphasise items relevant
  to the job. Put the most relevant skills and bullets first.
- Keep it to one page worth of content. No commentary before or after the resume."""


def unsupported_skills(draft: str, resume_skills: list[str]) -> list[str]:
    return sorted(set(extract_skills(draft)) - set(resume_skills))


def tailor_resume(parsed: dict, raw_text: str, job: dict, fit: dict,
                  experience_level: str | None) -> tuple[str, str, list[str]]:
    """Return (markdown, method, warnings)."""
    warnings: list[str] = []
    prompt = (f"<original_resume>\n{raw_text}\n</original_resume>\n\n"
              f"<job>\nTitle: {job['title']}\nCompany: {job['company']}\n\n"
              f"{job.get('description', '')}\n</job>\n\n"
              f"Skills from the resume that match this job: {', '.join(fit.get('matched_skills', []))}")
    draft = claude_text(_SYSTEM, prompt)
    if draft:
        draft = re.sub(r"^```(?:markdown)?\s*|\s*```$", "", draft.strip())
        # Skills named in the job title (e.g. "Java Developer") may appear legitimately.
        allowed = parsed.get("skills", []) + extract_skills(job["title"])
        extra = unsupported_skills(draft, allowed)
        if not extra:
            return draft.strip() + "\n", "claude", warnings
        warnings.append("Discarded Claude's draft because it mentioned skills not in your "
                        f"resume ({', '.join(extra)}); used the rule-based draft instead.")
    return tailor_rules(parsed, raw_text, job, fit, experience_level), "rules", warnings
