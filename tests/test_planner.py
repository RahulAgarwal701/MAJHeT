import pytest

from app.agents import planner
from app.agents.planner import CommandPlan, Intent, PlanStep, StepParams, plan_command, plan_with_rules

PROFILE = {"target_roles": ["AI/ML Engineer", "SDE"], "preferred_locations": ["Bangalore", "Remote"]}

MAIN_EXAMPLE = (
    "Find 20 entry-level AI/ML Engineer and SDE opportunities in India, preferably in "
    "product-based companies. Analyze their job descriptions, rank them according to my "
    "resume, identify skill gaps, and prepare tailored resumes and application emails for the top 5."
)


def intents(text, profile=PROFILE):
    return [s.intent for s in plan_with_rules(text, profile).steps]


def test_main_example_full_pipeline():
    plan = plan_with_rules(MAIN_EXAMPLE, PROFILE)
    assert [s.intent for s in plan.steps] == [
        Intent.FIND_JOBS, Intent.ANALYZE_JD, Intent.SKILL_GAP,
        Intent.TAILOR_RESUME, Intent.PREPARE_APPLICATION,
    ]
    p = plan.steps[0].params
    assert p.count == 20 and p.top_n == 5
    assert set(p.roles) >= {"AI/ML Engineer", "SDE"}
    assert p.locations == ["India"]
    assert p.company_types == ["product-based"]
    assert p.experience_level == "fresher"
    assert plan.planner == "rules"


@pytest.mark.parametrize("text,expected", [
    ("Find jobs matching my profile.", [Intent.FIND_JOBS]),
    ("Analyze this job description.", [Intent.ANALYZE_JD]),
    ("Tailor my resume for this role.", [Intent.TAILOR_RESUME]),
    ("Prepare me for a Google SDE interview.", [Intent.INTERVIEW_PREP]),
    ("Track my applications.", [Intent.TRACK_APPLICATIONS]),
    ("Prepare a follow-up email.", [Intent.FOLLOW_UP_EMAIL]),
    ("Find jobs similar to this one.", [Intent.FIND_SIMILAR_JOBS]),
    ("What are my skill gaps for data science?", [Intent.SKILL_GAP]),
    ("Submit the applications for job 3 and job 7", [Intent.PREPARE_APPLICATION]),
])
def test_documented_commands(text, expected):
    assert intents(text) == expected


def test_my_profile_fills_roles():
    plan = plan_with_rules("Find jobs matching my profile.", PROFILE)
    assert plan.steps[0].params.roles == ["AI/ML Engineer", "SDE"]


def test_extracts_company_and_job_ids():
    p = plan_with_rules("Prepare me for a Google SDE interview.", PROFILE).steps[0].params
    assert p.companies == ["Google"]
    p = plan_with_rules("Submit the applications for job 3 and job #7", PROFILE).steps[0].params
    assert p.job_ids == [3, 7]


def test_jobs_at_company():
    p = plan_with_rules("Find jobs at Razorpay", PROFILE)
    assert [s.intent for s in p.steps] == [Intent.FIND_JOBS]
    assert p.steps[0].params.companies == ["Razorpay"]


def test_pasted_jd_captured():
    jd = "We need a Python developer with FastAPI, PostgreSQL and 1 year of experience building APIs."
    p = plan_with_rules(f"Analyze this job description: {jd}", PROFILE).steps[0].params
    assert p.job_description == jd


def test_unrelated_text_gives_empty_plan():
    assert intents("hello there", {}) == []


def test_gemini_plan_used_when_available(monkeypatch):
    plan = CommandPlan(steps=[PlanStep(intent=Intent.INTERVIEW_PREP,
                                       params=StepParams(companies=["Google"]))],
                       summary="Interview prep for Google")
    calls = []

    def fake(system, prompt, schema, **kw):
        calls.append((system, prompt, schema))
        return plan

    monkeypatch.setattr(planner, "llm_structured", fake)
    out = plan_command("Get me ready for Google", PROFILE)
    assert out.planner == "gemini"
    assert out.steps[0].intent == Intent.INTERVIEW_PREP
    system, prompt, schema = calls[0]
    assert schema is CommandPlan and "Get me ready for Google" in prompt and "interview_prep" in system


@pytest.mark.parametrize("result", [None, CommandPlan(steps=[], summary="x")])
def test_falls_back_to_rules(monkeypatch, result):
    monkeypatch.setattr(planner, "llm_structured", lambda *a, **k: result)
    out = plan_command("Track my applications.", PROFILE)
    assert out.planner == "rules"
    assert [s.intent for s in out.steps] == [Intent.TRACK_APPLICATIONS]
