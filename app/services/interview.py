"""Interview preparation and answer evaluation."""

from __future__ import annotations

import re

from pydantic import BaseModel, Field

from app.llm import claude_structured
from app.services.resume_parser import extract_skills

TECH_QUESTIONS: dict[str, list[str]] = {
    "Python": ["How do lists, tuples, sets and dicts differ, and when would you use each?",
               "Explain generators and when they save memory.",
               "What is the GIL and how does it affect multithreaded Python code?"],
    "Java": ["Explain the difference between an interface and an abstract class.",
             "How does garbage collection work in the JVM?",
             "How does HashMap handle collisions?"],
    "SQL": ["Write a query to find the second-highest salary in a table.",
            "Explain INNER, LEFT and FULL OUTER joins with an example.",
            "What is an index, and when can it make a query slower?"],
    "PostgreSQL": ["How would you diagnose a slow query in PostgreSQL?",
                   "What isolation levels does PostgreSQL support?"],
    "Machine Learning": ["Explain the bias-variance trade-off.",
                         "How do you handle an imbalanced classification dataset?",
                         "Which metrics would you use for a fraud model, and why?"],
    "Deep Learning": ["Why do we use batch normalisation?",
                      "Explain vanishing gradients and two ways to reduce them."],
    "PyTorch": ["Walk through a PyTorch training loop step by step.",
                "What does model.eval() change, and why does it matter?"],
    "NLP": ["How do transformers handle word order?",
            "Compare fine-tuning with prompt-based approaches for a text classifier."],
    "LLMs": ["How would you evaluate an LLM feature before shipping it?",
             "What causes hallucinations and how do you reduce them?"],
    "RAG": ["Design a retrieval-augmented chatbot over company documents.",
            "How do you measure retrieval quality in a RAG system?"],
    "LangGraph": ["How would you add a human approval step to a LangGraph workflow?",
                  "When would you choose a graph-based agent over a simple chain?"],
    "LangChain": ["What problems does LangChain solve, and where can it get in the way?"],
    "FastAPI": ["How does dependency injection work in FastAPI?",
                "How would you handle long-running work triggered by an API request?"],
    "Docker": ["What is the difference between an image and a container?",
               "How do you keep Docker images small?"],
    "Kubernetes": ["Explain Deployments, Services and Ingress.",
                   "How does a rolling update work?"],
    "AWS": ["How would you deploy a web API on AWS with high availability?"],
    "Data Structures & Algorithms": ["Find the longest substring without repeating characters.",
                                     "Detect a cycle in a linked list.",
                                     "Explain when you would use a heap."],
    "Git": ["How do merge and rebase differ? When would you use each?"],
    "JavaScript": ["Explain closures and the event loop."],
    "React": ["How does React decide when to re-render a component?"],
}
GENERIC_TECH = ["Walk me through the most technically challenging project on your resume.",
                "How do you test your code before shipping it?"]
SCENARIO = {
    "ml": ["Your model performs well offline but poorly in production. How do you investigate?",
           "You have one week to ship a baseline model for a new problem. What do you do?"],
    "sde": ["An API you own becomes slow under load. How do you find and fix the bottleneck?",
            "Design a URL shortener. What are the key components and trade-offs?"],
    "data": ["A key business metric dropped 10% overnight. How do you find out why?"],
}
BEHAVIORAL = ["Tell me about yourself.",
              "Describe a time you disagreed with a teammate. What happened?",
              "Tell me about a mistake you made and what you learned.",
              "Describe a project where you had to learn something new quickly.",
              "Why do you want to work here?"]


def _track(title: str) -> str:
    t = title.lower()
    if any(k in t for k in ["machine learning", "ml", "ai", "deep learning", "scientist", "nlp"]):
        return "ml"
    if any(k in t for k in ["data analyst", "analytics", "data scientist"]):
        return "data"
    return "sde"


def prep_plan(job: dict, required: list[str], matched: list[str], missing: list[str]) -> dict:
    focus = list(dict.fromkeys(required + matched))
    technical = [{"skill": s, "question": q} for s in focus for q in TECH_QUESTIONS.get(s, [])[:2]]
    technical = technical[:12] or [{"skill": "General", "question": q} for q in GENERIC_TECH]
    track = _track(job["title"])
    return {
        "technical": technical,
        "scenario": SCENARIO[track] + (SCENARIO["sde"][:1] if track != "sde" else []),
        "behavioral": BEHAVIORAL,
        "revise_first": missing[:5],
        "strengths_to_highlight": matched[:5],
    }


def plan_markdown(job: dict, plan: dict) -> str:
    out = [f"# Interview prep: {job['title']} at {job['company']}", ""]
    if plan["strengths_to_highlight"]:
        out += [f"**Highlight:** {', '.join(plan['strengths_to_highlight'])}"]
    if plan["revise_first"]:
        out += [f"**Revise first (asked for, not on your resume):** {', '.join(plan['revise_first'])}"]
    out += ["", "## Technical"] + [f"- ({q['skill']}) {q['question']}" for q in plan["technical"]]
    out += ["", "## Scenario"] + [f"- {q}" for q in plan["scenario"]]
    out += ["", "## Behavioral (answer with Situation, Task, Action, Result)"] + [f"- {q}" for q in plan["behavioral"]]
    out += ["", f"## Before the interview",
            f"- Read {job['company']}'s recent product and engineering news.",
            "- Prepare two questions to ask them about the team and the role.",
            "- Practise answers out loud, then score them with the answer evaluator."]
    return "\n".join(out) + "\n"


class AnswerEvaluation(BaseModel):
    score: int = Field(ge=0, le=10)
    strengths: list[str]
    weak_areas: list[str]
    tips: list[str]
    evaluator: str = "rules"


_STAR = {"situation": r"\b(when|while|during|at my|in my|project|internship|team)\b",
         # "I <did something>": a past-tense verb or a common irregular one.
         "action": r"\bi\s+(?!(?:was|had|used to|needed|wanted|liked|loved)\b)(\w+ed|built|wrote|rewrote|"
                   r"led|made|ran|found|set up|took|drove|chose|gave|began|broke|fixed|shipped)\b",
         "result": r"\b(result|outcome|so that|which (led|reduced|improved|increased)|learned|"
                   r"reduced|improved|increased|saved)\b"}


def evaluate_rules(question: str, answer: str) -> AnswerEvaluation:
    a = answer.strip()
    words = len(a.split())
    strengths, weak, tips = [], [], []
    score = 5.0

    if words < 40:
        score -= 2; weak.append("Too short to show depth")
        tips.append("Aim for 1-2 minutes spoken (about 150-250 words).")
    elif words > 400:
        score -= 1; weak.append("Long; key points may get lost")
        tips.append("Lead with the answer, then support it with one example.")
    else:
        score += 1; strengths.append("Good length")

    behavioral = bool(re.search(r"\b(tell me about a|describe a (time|situation|project)|time (when )?you|"
                                r"example of|give me an example)\b", question, re.I))
    hits = {k for k, p in _STAR.items() if re.search(p, a, re.I)}
    if behavioral:
        if len(hits) == 3:
            score += 2; strengths.append("Clear situation, action and result")
        else:
            missing = {"situation", "action", "result"} - hits
            score -= 1; weak.append(f"Missing STAR parts: {', '.join(sorted(missing))}")
            tips.append("Structure it as Situation, Task, Action (what *you* did), Result.")

    q_skills, a_skills = set(extract_skills(question)), set(extract_skills(a))
    if q_skills:
        if q_skills & a_skills:
            score += 1; strengths.append(f"Addresses {', '.join(sorted(q_skills & a_skills))} directly")
        else:
            score -= 1; weak.append("Doesn't engage with the technology the question asks about")
    if re.search(r"\d", a):
        score += 1; strengths.append("Uses concrete numbers")
    else:
        tips.append("Add a concrete number (latency, accuracy, users, time saved).")
    if re.search(r"\b(i think|maybe|kind of|sort of|i guess)\b", a, re.I):
        score -= 0.5; weak.append("Hedging language weakens the answer")
    if not re.search(r"\bi\b", a, re.I) and behavioral:
        weak.append("Says what the team did; make your own contribution clear")
    return AnswerEvaluation(score=max(0, min(10, round(score))), strengths=strengths,
                            weak_areas=weak, tips=tips)


_SYSTEM = """You are an interview coach. Score the candidate's answer from 0 to 10 for this
question (and job, if given). Judge correctness, structure (STAR for behavioral questions),
specificity and relevance. strengths and weak_areas: short, concrete points. tips: actionable
improvements. Be honest but encouraging."""


def evaluate_answer(question: str, answer: str, job_title: str | None = None) -> AnswerEvaluation:
    prompt = f"Job: {job_title or 'not specified'}\n\n<question>\n{question}\n</question>\n\n<answer>\n{answer}\n</answer>"
    result = claude_structured(_SYSTEM, prompt, AnswerEvaluation, effort="medium")
    if result is not None:
        result.evaluator = "claude"
        return result
    return evaluate_rules(question, answer)
