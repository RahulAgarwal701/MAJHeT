"""Skill gap aggregation and learning plans.

Gaps are aggregated across the analysed jobs: a skill missing from many
high-fit jobs is a better use of study time than one missing from a single job.
"""

from __future__ import annotations

from dataclasses import dataclass

# Curated starting points. Links are official documentation only.
RESOURCES: dict[str, dict] = {
    "Python": {"weeks": 3, "resource": "docs.python.org/3/tutorial", "project": "CLI tool that parses and summarises CSV data"},
    "Java": {"weeks": 4, "resource": "dev.java/learn", "project": "REST service with Spring Boot and JUnit tests"},
    "SQL": {"weeks": 2, "resource": "postgresql.org/docs/current/tutorial.html", "project": "Write 30 analytical queries (joins, window functions) on a public dataset"},
    "PostgreSQL": {"weeks": 2, "resource": "postgresql.org/docs/current/tutorial.html", "project": "Design a normalised schema with indexes and EXPLAIN-tuned queries"},
    "Machine Learning": {"weeks": 6, "resource": "scikit-learn.org/stable/tutorial", "project": "End-to-end tabular model with cross-validation and a written error analysis"},
    "Deep Learning": {"weeks": 6, "resource": "pytorch.org/tutorials", "project": "Train and evaluate a CNN or transformer on a public dataset"},
    "PyTorch": {"weeks": 3, "resource": "pytorch.org/tutorials", "project": "Re-implement a small model from a paper and match its reported metric"},
    "TensorFlow": {"weeks": 3, "resource": "tensorflow.org/tutorials", "project": "Train and export a model with Keras and TF Serving"},
    "scikit-learn": {"weeks": 2, "resource": "scikit-learn.org/stable/tutorial", "project": "Pipeline + GridSearchCV on a classification problem"},
    "NLP": {"weeks": 4, "resource": "huggingface.co/learn", "project": "Fine-tune a text classifier and publish an evaluation report"},
    "LLMs": {"weeks": 3, "resource": "ai.google.dev/gemini-api/docs", "project": "Build an LLM feature with structured outputs and an eval set"},
    "RAG": {"weeks": 2, "resource": "ai.google.dev/gemini-api/docs", "project": "RAG chatbot over your own documents with retrieval quality metrics"},
    "LangChain": {"weeks": 2, "resource": "python.langchain.com", "project": "Tool-using assistant with LangChain"},
    "LangGraph": {"weeks": 2, "resource": "langchain-ai.github.io/langgraph", "project": "Multi-agent workflow with a human approval step"},
    "Vector Databases": {"weeks": 1, "resource": "github.com/pgvector/pgvector", "project": "Semantic search over 10k documents with pgvector"},
    "FastAPI": {"weeks": 1, "resource": "fastapi.tiangolo.com/tutorial", "project": "CRUD API with auth, tests and OpenAPI docs"},
    "Docker": {"weeks": 1, "resource": "docs.docker.com/get-started", "project": "Containerise an API + database with docker compose"},
    "Kubernetes": {"weeks": 3, "resource": "kubernetes.io/docs/tutorials", "project": "Deploy a service with a Deployment, Service and HPA on kind"},
    "AWS": {"weeks": 3, "resource": "docs.aws.amazon.com", "project": "Deploy an API on AWS with S3 and a managed database"},
    "GCP": {"weeks": 3, "resource": "cloud.google.com/docs", "project": "Deploy an API on Cloud Run with Cloud SQL"},
    "Azure": {"weeks": 3, "resource": "learn.microsoft.com/azure", "project": "Deploy an API on Azure App Service"},
    "Git": {"weeks": 1, "resource": "git-scm.com/book", "project": "Contribute a small fix to an open-source repo via pull request"},
    "Data Structures & Algorithms": {"weeks": 8, "resource": "a structured DSA course or book", "project": "Solve 150 problems across arrays, trees, graphs and DP"},
    "Spring Boot": {"weeks": 3, "resource": "spring.io/guides", "project": "REST service with JPA and integration tests"},
    "React": {"weeks": 3, "resource": "react.dev/learn", "project": "Dashboard UI that consumes your own API"},
}
DEFAULT_RESOURCE = {"weeks": 2, "resource": "the official documentation", "project": "Small project that uses it end to end"}


@dataclass
class GapItem:
    skill: str
    priority: str  # high | medium
    jobs_missing: int
    job_ids: list[int]


def aggregate_gaps(analyses: list[dict]) -> list[GapItem]:
    """analyses: [{"job_id", "missing_required", "missing_nice_to_have"}]."""
    req: dict[str, list[int]] = {}
    nice: dict[str, list[int]] = {}
    for a in analyses:
        for s in a.get("missing_required", []):
            req.setdefault(s, []).append(a["job_id"])
        for s in a.get("missing_nice_to_have", []):
            nice.setdefault(s, []).append(a["job_id"])
    items = [GapItem(s, "high", len(ids), ids) for s, ids in req.items()]
    items += [GapItem(s, "medium", len(ids), ids) for s, ids in nice.items() if s not in req]
    return sorted(items, key=lambda g: (g.priority != "high", -g.jobs_missing, g.skill))


def learning_plan(gaps: list[GapItem], max_items: int = 8) -> dict:
    steps, week = [], 1
    for g in gaps[:max_items]:
        r = RESOURCES.get(g.skill, DEFAULT_RESOURCE)
        steps.append({
            "skill": g.skill,
            "priority": g.priority,
            "why": f"Missing from {g.jobs_missing} of the analysed job(s)",
            "start_week": week,
            "weeks": r["weeks"],
            "resource": r["resource"],
            "project": r["project"],
        })
        week += r["weeks"]
    return {"total_weeks": week - 1, "steps": steps}


def plan_markdown(plan: dict, title: str) -> str:
    lines = [f"# {title}", "", f"Estimated total: about {plan['total_weeks']} weeks.", ""]
    for i, s in enumerate(plan["steps"], 1):
        lines += [
            f"## {i}. {s['skill']} ({s['priority']} priority, weeks {s['start_week']}"
            f"-{s['start_week'] + s['weeks'] - 1})",
            f"- Why: {s['why']}",
            f"- Learn from: {s['resource']}",
            f"- Prove it: {s['project']}",
            "",
        ]
    if not plan["steps"]:
        lines.append("No skill gaps found for the analysed jobs.")
    return "\n".join(lines).strip() + "\n"
