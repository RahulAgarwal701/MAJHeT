import pytest

from app.services import jd_analyzer, resume_tailor
from app.services.jd_analyzer import JDRequirements, extract_requirements, extract_requirements_rules, score_fit
from app.services.resume_tailor import tailor_resume, tailor_rules, unsupported_skills
from app.services.skill_gap import GapItem, aggregate_gaps, learning_plan, plan_markdown

JD = """AI/ML Engineer - Acme Labs
About the role: build LLM-powered products.

Requirements:
- 0-1 years of experience with Python and SQL
- Experience with PyTorch and Machine Learning fundamentals
- B.Tech in Computer Science or related field

Nice to have:
- LangGraph, Docker
- Kubernetes
Familiarity with AWS is a plus.
"""


# ------------------------------------------------------------------ JD analyzer

def test_rules_split_required_and_nice():
    r = extract_requirements_rules(JD)
    assert set(r.required_skills) == {"LLMs", "Python", "SQL", "PyTorch", "Machine Learning"}
    assert set(r.nice_to_have_skills) == {"LangGraph", "Docker", "Kubernetes", "AWS"}
    assert r.min_years == 0
    assert r.education == ["B.Tech"]
    assert r.summary == "AI/ML Engineer - Acme Labs"
    assert r.extractor == "rules"


def test_inline_plus_marker_and_skill_not_duplicated():
    r = extract_requirements_rules("Must have Python.\nPython and Docker experience is a plus.")
    assert r.required_skills == ["Python"]
    assert r.nice_to_have_skills == ["Docker"]


def test_years_parsing_takes_minimum_and_ignores_none():
    assert extract_requirements_rules("3+ years Java, 5 years overall").min_years == 3
    assert extract_requirements_rules("Python developer").min_years is None


def test_score_fit_exact_math():
    req = JDRequirements(required_skills=["Python", "SQL", "PyTorch", "Docker"],
                         nice_to_have_skills=["AWS", "Kubernetes"], min_years=0)
    fit = score_fit(["python", "SQL", "AWS"], req, "fresher")
    # 0.70 * 2/4 + 0.10 * 1/2 + 0.20 * 1.0 = 0.60
    assert fit["fit_score"] == 60.0
    assert fit["matched_skills"] == ["Python", "SQL", "AWS"]
    assert fit["missing_required"] == ["PyTorch", "Docker"]
    assert fit["missing_nice_to_have"] == ["Kubernetes"]


@pytest.mark.parametrize("level,years,expected", [
    ("fresher", 0, 1.0), ("fresher", 1, 1.0), ("fresher", 2, 0.5), ("fresher", 5, 0.0),
    ("senior", 8, 1.0), (None, 5, 1.0), ("mid", None, 1.0),
])
def test_experience_fit(level, years, expected):
    assert jd_analyzer._experience_fit(level, years) == pytest.approx(expected)


def test_no_nice_list_moves_weight_to_required():
    req = JDRequirements(required_skills=["Python", "SQL"])
    assert score_fit(["Python"], req, None)["fit_score"] == 60.0  # 0.80 * 1/2 + 0.20


def test_empty_requirements_score_full():
    assert score_fit([], JDRequirements(), "fresher")["fit_score"] == 100.0


def test_claude_refinement_used_and_fallback(monkeypatch):
    refined = JDRequirements(required_skills=["Python", "Go"], summary="x")
    monkeypatch.setattr(jd_analyzer, "claude_structured", lambda *a, **k: refined)
    out = extract_requirements(JD)
    assert out.extractor == "claude" and out.required_skills == ["Python", "Go"]
    monkeypatch.setattr(jd_analyzer, "claude_structured", lambda *a, **k: JDRequirements())
    assert extract_requirements(JD).extractor == "rules"  # empty refinement ignored
    monkeypatch.setattr(jd_analyzer, "claude_structured", lambda *a, **k: None)
    assert extract_requirements(JD).extractor == "rules"


# ------------------------------------------------------------------ skill gap

def test_aggregate_gaps_priority_and_frequency():
    gaps = aggregate_gaps([
        {"job_id": 1, "missing_required": ["Docker", "AWS"], "missing_nice_to_have": ["Kubernetes"]},
        {"job_id": 2, "missing_required": ["Docker"], "missing_nice_to_have": ["AWS", "Go"]},
    ])
    assert [(g.skill, g.priority, g.jobs_missing) for g in gaps] == [
        ("Docker", "high", 2), ("AWS", "high", 1), ("Go", "medium", 1), ("Kubernetes", "medium", 1)]
    assert gaps[0].job_ids == [1, 2]


def test_learning_plan_schedule_and_markdown():
    plan = learning_plan([GapItem("Docker", "high", 2, [1, 2]), GapItem("Rust", "medium", 1, [1])])
    assert [s["start_week"] for s in plan["steps"]] == [1, 2]
    assert plan["total_weeks"] == 3  # Docker 1 week + unknown skill default 2 weeks
    assert plan["steps"][0]["resource"] == "docs.docker.com/get-started"
    md = plan_markdown(plan, "Learning plan")
    assert md.startswith("# Learning plan") and "## 1. Docker (high priority, weeks 1-1)" in md
    assert "No skill gaps" in plan_markdown(learning_plan([]), "Plan")


def test_learning_plan_caps_items():
    gaps = [GapItem(f"S{i}", "high", 1, [1]) for i in range(12)]
    assert len(learning_plan(gaps, max_items=8)["steps"]) == 8


# ------------------------------------------------------------------ resume tailor

PARSED = {
    "name": "Priya Sharma", "emails": ["priya@example.com"], "phones": ["+91 98765 43210"],
    "links": ["github.com/priya"], "skills": ["Java", "Python", "SQL", "PyTorch", "Git"],
    "sections": {
        "projects": "- Built a Java inventory app\n- Trained a PyTorch image classifier in Python",
        "education": "B.Tech CSE, 2025",
    },
}
RAW = "Priya Sharma\nProjects\nBuilt a Java inventory app\nTrained a PyTorch image classifier in Python"
JOB = {"title": "ML Engineer", "company": "Acme", "description": JD}
FIT = {"matched_skills": ["Python", "PyTorch", "SQL"], "missing_required": ["Machine Learning"]}


def test_rules_draft_emphasises_matches_without_inventing():
    md = tailor_rules(PARSED, RAW, JOB, FIT, "fresher")
    assert md.startswith("# Priya Sharma\npriya@example.com | +91 98765 43210 | github.com/priya")
    assert "Entry-level candidate targeting the ML Engineer role at Acme" in md
    assert "## Skills\nPython, PyTorch, SQL, Java, Git" in md
    proj = md.split("## Projects\n")[1]
    assert proj.index("PyTorch image classifier") < proj.index("Java inventory")
    assert "Machine Learning" not in md  # missing skill is never added
    assert "## Education\n- B.Tech CSE, 2025" in md


def test_rules_draft_without_sections_keeps_content():
    md = tailor_rules({"skills": [], "sections": {}}, "Name\nDid things with stuff", JOB, {}, None)
    assert "## Details\n- Did things with stuff" in md


def test_unsupported_skills_detection():
    assert unsupported_skills("Python, Docker and Kubernetes", ["Python"]) == ["Docker", "Kubernetes"]


def test_claude_draft_accepted_when_honest(monkeypatch):
    monkeypatch.setattr(resume_tailor, "claude_text",
                        lambda *a, **k: "```markdown\n# Priya\nPython and PyTorch for the ML Engineer role\n```")
    md, method, warnings = tailor_resume(PARSED, RAW, JOB, FIT, "fresher")
    assert method == "claude" and md == "# Priya\nPython and PyTorch for the ML Engineer role\n"
    assert warnings == []


def test_claude_draft_rejected_when_it_invents_skills(monkeypatch):
    monkeypatch.setattr(resume_tailor, "claude_text", lambda *a, **k: "# Priya\nExpert in Python, Docker, AWS")
    md, method, warnings = tailor_resume(PARSED, RAW, JOB, FIT, "fresher")
    assert method == "rules"
    assert "AWS, Docker" in warnings[0]
    assert "Docker" not in md


def test_claude_draft_may_name_skill_in_job_title(monkeypatch):
    monkeypatch.setattr(resume_tailor, "claude_text", lambda *a, **k: "# P\nApplying for Go Developer (golang) role; Python")
    _, method, _ = tailor_resume(PARSED, RAW, {**JOB, "title": "Golang Developer"}, FIT, None)
    assert method == "claude"
