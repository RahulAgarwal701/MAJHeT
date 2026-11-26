# MAJHeT: Multi-Agent Job Helper

An autonomous job search and career operations system. You set up a career
profile once, then give natural-language commands ("find 20 entry-level AI/ML
roles in India and tailor my resume for the top 5"). A Supervisor agent plans
the work and delegates to specialist agents. **Nothing is ever submitted
without your explicit approval**, and every resume or email draft stays
reviewable.

## Status

| Phase | Scope | State |
|---|---|---|
| 1 | Project scaffold, Postgres schema + migrations, resume parsing, profile onboarding API | Done |
| 2 | LangGraph Supervisor, natural-language command endpoint, approval gate | Next |
| 3 | JD Analyzer, Skill Gap (+ learning plan), Resume agents with reviewable drafts | |
| 4 | Job Discovery (public job APIs / RSS) | |
| 5 | Application agent (approval-gated) and Interview agent (questions + answer evaluation) | |
| 6 | Tests, review dashboard | |

## Architecture

```
User ── NL command ──► FastAPI ──► Supervisor (LangGraph)
                                     ├─ Job Discovery
                                     ├─ JD Analyzer
                                     ├─ Resume
                                     ├─ Skill Gap & Learning Plan
                                     ├─ Application   (drafts only)
                                     └─ Interview     (questions + answer scoring)
                                   ▼
                          Consolidated results
                                   ▼
                       Human approval (approvals table)
                                   ▼
                         Application execution
```

PostgreSQL tables: `users`, `career_profiles`, `resumes`, `jobs`,
`job_analyses`, `documents` (versioned drafts), `applications`, `approvals`,
`audit_log`.

## Running locally

Requires Docker and [uv](https://docs.astral.sh/uv/).

```bash
cp .env.example .env          # edit locally; never commit .env
docker compose up -d db       # Postgres 16 + pgvector on localhost:5433
uv sync                       # create .venv and install dependencies
uv run alembic upgrade head   # create tables
uv run uvicorn app.main:app --reload
```

Open http://localhost:8000/docs for the interactive API.

Tests run against in-memory SQLite, no Docker needed:

```bash
uv run pytest
```

## Onboarding API (Phase 1)

| Method | Path | Purpose |
|---|---|---|
| POST | `/users` | Register (`full_name`, `email`) |
| PUT | `/users/{id}/profile` | Save the career profile (roles, locations, experience level, skills, job types, min salary, company preferences) |
| PATCH | `/users/{id}/profile` | Update some profile fields |
| GET | `/users/{id}/profile` | Profile, plus skills detected in the primary resume |
| POST | `/users/{id}/resumes` | Upload a PDF/DOCX resume; it is parsed and becomes the primary resume |
| GET | `/users/{id}/resumes[/{rid}]` | List resumes / view parsed text |

Resume parsing is rule-based for now (text extraction, contact details,
sections, ~45 known skills). An LLM pass will refine it once a provider is
configured.

## Secrets

API keys go only in your local `.env` (gitignored). See `.env.example`.
