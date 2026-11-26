from types import SimpleNamespace

import anthropic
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


def test_pasted_jd_captured():
    jd = "We need a Python developer with FastAPI, PostgreSQL and 1 year of experience building APIs."
    p = plan_with_rules(f"Analyze this job description: {jd}", PROFILE).steps[0].params
    assert p.job_description == jd


def test_unrelated_text_gives_empty_plan():
    assert intents("hello there", {}) == []


class FakeMessages:
    def __init__(self, result=None, exc=None):
        self.result, self.exc, self.calls = result, exc, []

    def parse(self, **kwargs):
        self.calls.append(kwargs)
        if self.exc:
            raise self.exc
        return self.result


def _fake_client(monkeypatch, messages):
    monkeypatch.setattr(planner, "get_claude", lambda: SimpleNamespace(messages=messages))


def test_claude_plan_used_when_available(monkeypatch):
    plan = CommandPlan(steps=[PlanStep(intent=Intent.INTERVIEW_PREP,
                                       params=StepParams(companies=["Google"]))],
                       summary="Interview prep for Google")
    msgs = FakeMessages(SimpleNamespace(stop_reason="end_turn", parsed_output=plan))
    _fake_client(monkeypatch, msgs)
    out = plan_command("Get me ready for Google", PROFILE)
    assert out.planner == "claude"
    assert out.steps[0].intent == Intent.INTERVIEW_PREP
    call = msgs.calls[0]
    assert call["model"] == "claude-opus-5-5"
    assert call["output_format"] is CommandPlan
    assert "Get me ready for Google" in call["messages"][0]["content"]


@pytest.mark.parametrize("result,exc", [
    (SimpleNamespace(stop_reason="refusal", parsed_output=None), None),
    (SimpleNamespace(stop_reason="end_turn", parsed_output=CommandPlan(steps=[], summary="x")), None),
    (None, anthropic.APIConnectionError(request=None)),
])
def test_falls_back_to_rules(monkeypatch, result, exc):
    _fake_client(monkeypatch, FakeMessages(result, exc))
    out = plan_command("Track my applications.", PROFILE)
    assert out.planner == "rules"
    assert [s.intent for s in out.steps] == [Intent.TRACK_APPLICATIONS]
