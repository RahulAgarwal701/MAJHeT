import pytest

from app.services.resume_parser import (
    UnsupportedResumeError,
    extract_skills,
    parse_resume,
    parse_text,
    split_sections,
)
from tests.pdf_util import make_pdf

PDF_LINES = [
    "Arjun Mehta",
    "arjun.mehta@example.com  +91-91234-56789  github.com/arjunm",
    "Experience",
    "ML Intern at Acme: built FastAPI services with PostgreSQL and Docker.",
    "Skills",
    "Python, PyTorch, scikit-learn, LangGraph, AWS",
]


def test_parse_pdf_end_to_end():
    text, p = parse_resume(make_pdf(PDF_LINES), "application/pdf", "cv.pdf")
    assert "Arjun Mehta" in text
    assert p.name == "Arjun Mehta"
    assert p.emails == ["arjun.mehta@example.com"]
    assert p.phones and "91234" in p.phones[0]
    assert any("github.com/arjunm" in l for l in p.links)
    assert {"experience", "skills"} <= set(p.sections)
    for s in ["Python", "PyTorch", "scikit-learn", "LangGraph", "AWS", "FastAPI", "PostgreSQL", "Docker"]:
        assert s in p.skills, s


def test_pdf_detected_by_extension_when_mime_missing():
    text, _ = parse_resume(make_pdf(["Hello World"]), "", "resume.PDF")
    assert "Hello World" in text


def test_unsupported_type():
    with pytest.raises(UnsupportedResumeError):
        parse_resume(b"plain text", "text/plain", "cv.txt")


def test_corrupt_pdf_raises():
    with pytest.raises(Exception):
        parse_resume(b"%PDF-1.4 garbage", "application/pdf", "cv.pdf")


@pytest.mark.parametrize(
    "text,expected,absent",
    [
        ("Experienced in C++ and Go (golang)", {"C++", "Go"}, {"C"}),
        ("Programming in C and Python", {"C", "Python"}, set()),
        ("Node.js and React.js developer", {"Node.js", "React"}, set()),
        ("Used sklearn and HuggingFace transformers", {"scikit-learn", "Hugging Face"}, set()),
        ("Retrieval-Augmented Generation with pgvector", {"RAG", "Vector Databases"}, set()),
        ("MySQL and NoSQL", {"MySQL"}, {"SQL"}),
        ("Kubernetes (k8s) on GCP", {"Kubernetes", "GCP"}, set()),
        ("A plain sentence with nothing technical", set(), {"Python", "C", "Go"}),
    ],
)
def test_skill_matching(text, expected, absent):
    found = set(extract_skills(text))
    assert expected <= found, found
    assert not (absent & found), found


def test_name_guess_rejects_contact_line_first():
    assert parse_text("john@example.com\nJohn Doe").name is None
    assert parse_text("").name is None
    assert parse_text("RESUME").name is None


def test_phone_rejects_short_numbers_and_years():
    p = parse_text("Graduated 2021 - 2025. Roll no 12345. Call +1 (415) 555-0134")
    assert len(p.phones) == 1 and "555" in p.phones[0]


def test_sections_handle_colons_and_case():
    s = split_sections("TECHNICAL SKILLS:\nPython\nWork Experience\nIntern\nunknown heading\nmore")
    assert s["skills"] == "Python"
    assert s["experience"].startswith("Intern")


def test_dedupes_contacts():
    p = parse_text("a@x.com a@x.com linkedin.com/in/a linkedin.com/in/a")
    assert p.emails == ["a@x.com"]
    assert len(p.links) == 1
