import io

from docx import Document

from app.services.resume_parser import extract_skills, parse_resume, parse_text

SAMPLE = """Priya Sharma
priya.sharma@example.com | +91 98765 43210 | linkedin.com/in/priya-sharma | github.com/priyas

Education
B.Tech Computer Science, 2025

Skills
Python, Java, SQL, PostgreSQL, Machine Learning, Deep Learning, PyTorch,
LangGraph, RAG, FastAPI, Docker, Git

Projects
Built a RAG chatbot with LangChain and FAISS.
"""


def test_parse_text_fields():
    p = parse_text(SAMPLE)
    assert p.name == "Priya Sharma"
    assert p.emails == ["priya.sharma@example.com"]
    assert p.phones and "98765" in p.phones[0]
    assert any("linkedin.com/in/priya-sharma" in l for l in p.links)
    assert {"education", "skills", "projects"} <= set(p.sections)
    for skill in ["Python", "Java", "SQL", "PostgreSQL", "Machine Learning", "LangGraph", "RAG", "FastAPI", "LangChain", "Vector Databases"]:
        assert skill in p.skills, skill


def test_skill_false_positives():
    skills = extract_skills("Worked with JavaScript and C# only.")
    assert "Java" not in skills
    assert "C" not in skills
    assert "JavaScript" in skills


def test_parse_docx():
    doc = Document()
    for line in SAMPLE.splitlines():
        doc.add_paragraph(line)
    buf = io.BytesIO()
    doc.save(buf)
    text, parsed = parse_resume(buf.getvalue(), "", "cv.docx")
    assert "Priya Sharma" in text
    assert "FastAPI" in parsed.skills
