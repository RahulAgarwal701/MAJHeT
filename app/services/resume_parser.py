"""Deterministic resume parsing (PDF/DOCX -> text -> structured fields).

This is a rule-based first pass. An LLM-backed parser can refine the result
in a later phase, but this keeps onboarding working with no API key.
"""

from __future__ import annotations

import io
import re
from dataclasses import asdict, dataclass, field

from docx import Document as DocxDocument
from pypdf import PdfReader

PDF_TYPES = {"application/pdf"}
DOCX_TYPES = {"application/vnd.openxmlformats-officedocument.wordprocessingml.document"}


class UnsupportedResumeError(ValueError):
    pass


# Canonical skill name -> regex alternatives (matched case-insensitively on word boundaries).
SKILL_PATTERNS: dict[str, list[str]] = {
    "Python": [r"python"],
    "Java": [r"java(?!\s*script)"],
    "JavaScript": [r"javascript", r"\bjs\b"],
    "TypeScript": [r"typescript"],
    "C++": [r"c\+\+", r"cpp"],
    "C": [r"\bc\b(?![+#])"],
    "Go": [r"golang"],
    "SQL": [r"sql"],
    "PostgreSQL": [r"postgres(?:ql)?"],
    "MySQL": [r"mysql"],
    "MongoDB": [r"mongo(?:db)?"],
    "Redis": [r"redis"],
    "Machine Learning": [r"machine\s+learning", r"\bml\b"],
    "Deep Learning": [r"deep\s+learning", r"\bdl\b"],
    "NLP": [r"\bnlp\b", r"natural\s+language\s+processing"],
    "Computer Vision": [r"computer\s+vision", r"\bopencv\b"],
    "Generative AI": [r"generative\s+ai", r"gen\s?ai"],
    "LLMs": [r"\bllms?\b", r"large\s+language\s+models?"],
    "RAG": [r"\brag\b", r"retrieval[-\s]augmented"],
    "LangChain": [r"langchain"],
    "LangGraph": [r"langgraph"],
    "CrewAI": [r"crew\s?ai"],
    "PyTorch": [r"pytorch"],
    "TensorFlow": [r"tensorflow"],
    "Keras": [r"keras"],
    "scikit-learn": [r"scikit[-\s]?learn", r"sklearn"],
    "Pandas": [r"pandas"],
    "NumPy": [r"numpy"],
    "Hugging Face": [r"hugging\s?face", r"transformers"],
    "FastAPI": [r"fastapi"],
    "Flask": [r"flask"],
    "Django": [r"django"],
    "Spring Boot": [r"spring\s?boot"],
    "Node.js": [r"node(?:\.?js)?\b"],
    "React": [r"react(?:\.?js)?"],
    "Docker": [r"docker"],
    "Kubernetes": [r"kubernetes", r"\bk8s\b"],
    "AWS": [r"\baws\b", r"amazon\s+web\s+services"],
    "GCP": [r"\bgcp\b", r"google\s+cloud"],
    "Azure": [r"azure"],
    "Git": [r"\bgit\b", r"github"],
    "Linux": [r"linux"],
    "REST APIs": [r"rest(?:ful)?\s+apis?"],
    "Data Structures & Algorithms": [r"data\s+structures", r"\bdsa\b", r"algorithms"],
    "Vector Databases": [r"vector\s+(?:db|database)s?", r"pinecone", r"faiss", r"chroma(?:db)?", r"pgvector"],
}

_COMPILED = {
    name: re.compile("|".join(rf"(?<![\w+#.]){p}(?![\w+#])" for p in pats), re.IGNORECASE)
    for name, pats in SKILL_PATTERNS.items()
}

SECTION_HEADINGS = {
    "summary": ["summary", "profile", "objective", "about me"],
    "education": ["education", "academics", "academic background"],
    "experience": ["experience", "work experience", "professional experience", "internships", "employment"],
    "projects": ["projects", "personal projects", "academic projects"],
    "skills": ["skills", "technical skills", "core competencies", "tech stack"],
    "certifications": ["certifications", "certificates", "courses"],
    "achievements": ["achievements", "awards", "honors", "accomplishments"],
}
_HEADING_LOOKUP = {h: key for key, hs in SECTION_HEADINGS.items() for h in hs}

EMAIL_RE = re.compile(r"[\w.+-]+@[\w-]+\.[\w.-]+")
PHONE_RE = re.compile(r"\+?\(?\d[\d\s().-]{8,16}\d")
URL_RE = re.compile(r"(?:https?://)?(?:www\.)?(?:linkedin\.com|github\.com)/[\w\-/.%]+", re.IGNORECASE)


@dataclass
class ParsedResume:
    name: str | None = None
    emails: list[str] = field(default_factory=list)
    phones: list[str] = field(default_factory=list)
    links: list[str] = field(default_factory=list)
    skills: list[str] = field(default_factory=list)
    sections: dict[str, str] = field(default_factory=dict)

    def to_dict(self) -> dict:
        return asdict(self)


def extract_text(data: bytes, content_type: str, filename: str = "") -> str:
    lower = filename.lower()
    if content_type in PDF_TYPES or lower.endswith(".pdf"):
        reader = PdfReader(io.BytesIO(data))
        return "\n".join((page.extract_text() or "") for page in reader.pages)
    if content_type in DOCX_TYPES or lower.endswith(".docx"):
        doc = DocxDocument(io.BytesIO(data))
        parts = [p.text for p in doc.paragraphs]
        for table in doc.tables:
            for row in table.rows:
                parts.append(" | ".join(cell.text for cell in row.cells))
        return "\n".join(parts)
    raise UnsupportedResumeError("Only PDF and DOCX resumes are supported.")


def extract_skills(text: str) -> list[str]:
    return [name for name, rx in _COMPILED.items() if rx.search(text)]


def split_sections(text: str) -> dict[str, str]:
    sections: dict[str, list[str]] = {}
    current: str | None = None
    for line in text.splitlines():
        key = _HEADING_LOOKUP.get(line.strip().strip(":").lower())
        if key:
            current = key
            sections.setdefault(current, [])
        elif current:
            sections[current].append(line)
    return {k: "\n".join(v).strip() for k, v in sections.items() if "\n".join(v).strip()}


def _guess_name(text: str) -> str | None:
    for line in text.splitlines():
        line = line.strip()
        if not line:
            continue
        if EMAIL_RE.search(line) or any(ch.isdigit() for ch in line):
            return None
        words = line.split()
        if 1 < len(words) <= 4 and all(w[:1].isalpha() for w in words):
            return line
        return None
    return None


def _dedupe(items: list[str]) -> list[str]:
    return list(dict.fromkeys(i.strip() for i in items if i.strip()))


def parse_text(text: str) -> ParsedResume:
    phones = [p for p in PHONE_RE.findall(text) if 10 <= sum(c.isdigit() for c in p) <= 15]
    return ParsedResume(
        name=_guess_name(text),
        emails=_dedupe(EMAIL_RE.findall(text)),
        phones=_dedupe(phones),
        links=_dedupe(URL_RE.findall(text)),
        skills=extract_skills(text),
        sections=split_sections(text),
    )


def parse_resume(data: bytes, content_type: str, filename: str = "") -> tuple[str, ParsedResume]:
    text = extract_text(data, content_type, filename)
    return text, parse_text(text)
