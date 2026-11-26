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
| 2 | LangGraph Supervisor, natural-language command endpoint, approval gate | Done |
| 3 | JD Analyzer, Skill Gap (+ learning plan), Resume agents with reviewable drafts | Next |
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

To run the same suite against Postgres:

```bash
docker compose exec db psql -U majhet -c 'CREATE DATABASE majhet_test'
TEST_DATABASE_URL=postgresql+psycopg://majhet:majhet@localhost:5433/majhet_test uv run pytest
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

## Supervisor API (Phase 2)

| Method | Path | Purpose |
|---|---|---|
| POST | `/users/{id}/commands` | Natural-language command, e.g. `{"text": "Find 20 entry-level AI/ML jobs in India and prepare applications for the top 5"}` |
| GET | `/users/{id}/runs[/{run_id}]` | Past runs: plan, each agent's result, summary, status |
| GET | `/users/{id}/approvals` | Actions waiting for your decision (`?decision=approved` etc. for history) |
| POST | `/users/{id}/approvals/{aid}/decision` | `{"decision": "approved" \| "rejected", "comment": ""}` |

How a run works: the Supervisor plans the command into steps (with Claude when
`ANTHROPIC_API_KEY` is set, otherwise with a keyword planner), calls each
specialist agent in order, and consolidates the results. If any agent proposes
an irreversible action (like submitting an application), the run **pauses**
with status `awaiting_approval`. It resumes only after you decide on every
proposal, and only approved items are acted on. Paused runs are checkpointed in
Postgres, so they survive a server restart.

In Phase 2, the Job Discovery, JD Analyzer, Skill Gap, Resume and Interview
agents are wired in but report "arrives in Phase N". Approved applications are
marked `approved`; actually sending them (from your own email account) arrives
in Phase 5.

## Secrets

API keys go only in your local `.env` (gitignored). See `.env.example`:
add `ANTHROPIC_API_KEY=...` there to let Claude plan commands.
