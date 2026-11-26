"""Application email, follow-up email, and resume-to-DOCX conversion.

Same honesty rule as tailored resumes: emails may only claim skills that are in
the candidate's resume. A Claude draft that names any other skill is discarded.
"""

from __future__ import annotations

import io
import re

from docx import Document as DocxDocument

from app.llm import claude_text
from app.services.resume_parser import EMAIL_RE as FIND_EMAIL
from app.services.resume_parser import extract_skills

_IGNORE_EMAIL = re.compile(r"(noreply|no-reply|donotreply|privacy|gdpr|legal|security|example\.com)", re.I)
# The sentence around the address must say to apply / send a resume there...
_APPLY_CONTEXT = re.compile(
    r"(send|e-?mail|mail|submit|forward|share)\s+(us\s+)?(your\s+)?(updated\s+)?(resume|cv|application|profile)"
    r"|\b(to apply|like to apply|apply (by|via|at|through)|applications? (to|at))\b", re.I)
# ...and must not be an accommodation, help-desk or privacy contact.
_NOT_APPLY_CONTEXT = re.compile(
    r"accommodat|alternative|disabilit|adjustment|questions?|quer(y|ies)|privacy|personal data|"
    r"\beeo\b|grievance|fraud|scam|complain", re.I)


def find_recipient(description: str) -> str | None:
    """An address the posting explicitly says to apply to, if any.

    Most career-board postings only list accommodation or help-desk contacts,
    which must never receive applications; those are ignored.
    """
    text = description or ""
    for m in FIND_EMAIL.finditer(text):
        email = m.group(0).rstrip(".,;)")
        if _IGNORE_EMAIL.search(email):
            continue
        start = max(text.rfind(".", 0, max(0, m.start() - 1)), text.rfind("\n", 0, m.start())) + 1
        sentence = text[start:m.end()]
        if _APPLY_CONTEXT.search(sentence) and not _NOT_APPLY_CONTEXT.search(sentence):
            return email
    return None


def _subject_line(text: str) -> tuple[str, str]:
    lines = text.strip().splitlines()
    if lines and lines[0].lower().startswith("subject:"):
        return lines[0].split(":", 1)[1].strip(), "\n".join(lines[1:]).strip()
    return "", text.strip()


def split_email(doc_content: str) -> tuple[str, str]:
    """Documents store emails as 'Subject: ...' then a blank line then the body."""
    return _subject_line(doc_content)


def application_email_rules(name: str, job: dict, matched: list[str], highlights: list[str]) -> str:
    skills = ", ".join(matched[:5]) if matched else "the skills listed in my resume"
    lines = [
        f"Subject: Application for {job['title']} - {name}",
        "",
        f"Dear {job['company']} Hiring Team,",
        "",
        f"I am writing to apply for the {job['title']} role at {job['company']}. "
        f"My experience with {skills} matches what the role asks for.",
    ]
    if highlights:
        lines += ["", "A few things I have worked on:"] + [f"- {h}" for h in highlights[:3]]
    lines += [
        "",
        "My resume is attached. I would welcome the chance to discuss how I can contribute "
        "to your team.",
        "",
        "Thank you for your time,",
        name,
    ]
    return "\n".join(lines) + "\n"


_SYSTEM = """You write a short, professional job application email for a candidate.
Rules (strict):
- Use ONLY facts from the candidate's resume. Never claim a skill, tool, employer, metric or
  achievement that is not in it.
- 120-180 words. Warm, specific, no clichés, no placeholders like [Name].
- First line must be "Subject: ...", then a blank line, then the email body, signed with the
  candidate's name. No commentary outside the email."""


def draft_application_email(name: str, resume_text: str, resume_skills: list[str], job: dict,
                            matched: list[str], highlights: list[str]) -> tuple[str, str]:
    """Return (content, method)."""
    prompt = (f"<resume>\n{resume_text}\n</resume>\n\n<job>\nTitle: {job['title']}\n"
              f"Company: {job['company']}\n\n{job.get('description', '')[:6000]}\n</job>\n\n"
              f"Candidate name: {name}\nMatching skills: {', '.join(matched)}")
    draft = claude_text(_SYSTEM, prompt)
    if draft and draft.lower().startswith("subject:"):
        allowed = set(resume_skills) | set(extract_skills(job["title"]))
        if not (set(extract_skills(draft)) - allowed):
            return draft.strip() + "\n", "claude"
    return application_email_rules(name, job, matched, highlights), "rules"


def follow_up_email(name: str, job: dict, days_since: int | None) -> str:
    when = f"{days_since} days ago" if days_since else "recently"
    return "\n".join([
        f"Subject: Following up on my application for {job['title']}",
        "",
        f"Dear {job['company']} Hiring Team,",
        "",
        f"I applied for the {job['title']} role {when} and wanted to follow up. I remain very "
        f"interested in the position and in contributing to {job['company']}.",
        "",
        "Please let me know if I can share anything else to help with your decision. "
        "Thank you for your time.",
        "",
        "Best regards,",
        name,
    ]) + "\n"


def resume_docx(markdown: str) -> bytes:
    """Convert the simple Markdown our resume drafts use (#, ##, -) into a .docx."""
    doc = DocxDocument()
    for raw in markdown.splitlines():
        line = raw.rstrip()
        if not line.strip():
            continue
        if line.startswith("# "):
            doc.add_heading(line[2:].strip(), level=0)
        elif line.startswith("## "):
            doc.add_heading(line[3:].strip(), level=1)
        elif line.lstrip().startswith(("- ", "* ")):
            doc.add_paragraph(line.lstrip()[2:].strip(), style="List Bullet")
        else:
            doc.add_paragraph(re.sub(r"\*\*(.+?)\*\*", r"\1", line.strip()))
    buf = io.BytesIO()
    doc.save(buf)
    return buf.getvalue()
