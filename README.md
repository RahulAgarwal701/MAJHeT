# MAJHeT: Multi-Agent Job Helper Tool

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
| 3 | JD Analyzer, Skill Gap (+ learning plan), Resume agents with reviewable drafts | Done |
| 4 | Job Discovery (public career boards + Remotive) | Done |
| 5 | Application agent (approval-gated sending), follow-ups, Interview agent (questions + answer evaluation) | Done |
| 6 | Review dashboard | Done |
| 7 | Gemini (free tier), accounts and login, new React web app | Done |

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

Requires Docker, [uv](https://docs.astral.sh/uv/) and Node.js 20+.

```bash
cp .env.example .env              # edit locally; never commit .env
docker compose up -d db           # Postgres 16 + pgvector on localhost:5433
uv sync                           # Python dependencies
uv run alembic upgrade head       # create / update tables
cd frontend && npm install && npm run build && cd ..   # build the web app (once, and after UI changes)
uv run uvicorn app.main:app       # http://localhost:8000
```

Open **http://localhost:8000**, create an account, upload your resume and set
your profile. The API is under `/api` (docs at http://localhost:8000/docs).

For UI development with hot reload, run the API as above and, in another
terminal, `cd frontend && npm run dev` (http://localhost:5173, proxies `/api`).

### Tests

```bash
uv run pytest                     # backend (in-memory SQLite, no Docker needed)
cd frontend && npm test && npm run typecheck   # web app
```

Backend tests against Postgres:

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

How a run works: the Supervisor plans the command into steps (with Gemini when
`GEMINI_API_KEY` is set, otherwise with a keyword planner), calls each
specialist agent in order, and consolidates the results. If any agent proposes
an irreversible action (like submitting an application), the run **pauses**
with status `awaiting_approval`. It resumes only after you decide on every
proposal, and only approved items are acted on. Paused runs are checkpointed in
Postgres, so they survive a server restart.


## Analysis, skill gaps and tailored resumes (Phase 3)

| Method | Path | Purpose |
|---|---|---|
| POST | `/jobs` | Add a job by hand (title, company, description, ...) |
| GET | `/jobs[/{id}]` | List / view jobs |
| GET | `/users/{id}/analyses` | Fit analyses (`?job_id=`) |
| GET | `/users/{id}/documents` | Drafts: tailored resumes, learning plans (`?kind=&status=&job_id=`) |
| PUT | `/users/{id}/documents/{doc_id}` | Save your edits as a new version (original kept) |
| POST | `/users/{id}/documents/{doc_id}/decision` | Approve or reject a draft |

- **JD Analyzer** pulls required and nice-to-have skills, years of experience and
  education from each description (Gemini refines this when a key is set), then
  scores fit deterministically so rankings are explainable:
  `70% required skills + 10% nice-to-have + 20% experience`.
- **Skill Gap** combines what's missing across the jobs you care about, ranks it
  (required and frequently missing first) and saves a week-by-week learning
  plan as a draft.
- **Resume** drafts a tailored resume per job. It reorders and emphasises what
  is already in your resume and **never adds skills you don't have**; a Gemini
  rewrite that mentions any unlisted skill is thrown away automatically.

Commands that use these: "Analyze this job description: ...", "Analyze job 3",
"What are my skill gaps?", "Tailor my resume for job 3", or the full pipeline
("...rank them, identify skill gaps, and prepare tailored resumes for the top 5").

## Job discovery (Phase 4)

"Find jobs matching my profile" (or the full pipeline command) searches:

- **Company career boards** with public APIs: Greenhouse (Groww, Razorpay, Druva,
  HackerRank, InMobi, Rubrik, Databricks, Zscaler, Sigmoid, Observe.AI) and Lever
  (Zeta, Paytm, Meesho, CRED). Change the lists with `GREENHOUSE_BOARDS` /
  `LEVER_COMPANIES` in `.env` (the slug is the last part of the company's
  `boards.greenhouse.io/<slug>` or `jobs.lever.co/<slug>` URL).
- **Remotive** remote jobs (`REMOTIVE_ENABLED=false` to turn off). Per Remotive's
  terms, each listing keeps its Remotive link and source, and the API is called
  at most every 6 hours.

Results are filtered by your roles, locations (Indian cities and states count
as "India"; remote jobs must be open to India), experience level (seniors /
"II" / "Lead" titles are dropped for freshers and entry-level titles are
boosted), internship vs full-time, and companies you want to avoid. Duplicates
are merged and every source is cached (60 minutes by default) so we stay polite.
The JD Analyzer then ranks exactly the jobs that were found in that run.

"Find jobs similar to job 12" compares skills and titles to surface related openings.

## Applications, follow-ups and interviews (Phase 5)

| Method | Path | Purpose |
|---|---|---|
| GET | `/users/{id}/applications[/{app_id}]` | Applications with their email and resume drafts and a delivery log |
| PATCH | `/users/{id}/applications/{app_id}` | Set the address to apply to, add notes, or record progress (`submitted`, `interviewing`, `offer`, `rejected`, `withdrawn`) |
| GET | `/users/{id}/email-settings` | Where approved emails go right now (never shows secrets) |
| POST | `/users/{id}/interview/evaluate` | Score a practice answer: `{"question", "answer", "job_id"?}` |

**Applying.** "Apply to job 12", or "...prepare application emails for the top 5",
drafts an application email plus a tailored resume per job and pauses for your
approval. After you approve:

- If the posting explicitly says to apply by email, the email is sent from your
  account with your tailored resume attached as a .docx.
- Otherwise (most career-board jobs), you get the job's apply link. Addresses
  meant for accommodation requests, questions or privacy are never used.

**Email safety switch (`EMAIL_MODE` in `.env`):**

| Mode | What happens on approval |
|---|---|
| `dry_run` (default) | Nothing is sent. Each email is saved to `outbox/` as a .eml file you can open |
| `redirect` | Sent, but only to `EMAIL_REDIRECT_TO` (your own inbox), subject marked `[TEST, would go to ...]` |
| `live` | Sent to the employer, and the application becomes `submitted` |

Only `live` delivery marks an application as submitted. Rejecting an approval
never sends anything.

**Follow-ups.** "Prepare a follow-up email" drafts one for your oldest
submitted application; with an address on file it goes through the same
approval and email modes.

**Interview prep.** "Prepare me for a Google SDE interview" or "Interview prep
for job 12" saves a plan with technical questions for the job's skills,
scenario and behavioral questions, and what to revise first. Score your
practice answers with `/interview/evaluate` (Gemini when a key is set,
otherwise rule-based: structure, specifics, relevance, length).

## Web app

React + TypeScript + Vite, styled with Tailwind CSS and animated with Motion,
data via TanStack Query, charts with Recharts. Pages:

- **Login / Create account:** accounts with hashed passwords; sessions are an
  httpOnly cookie. Each person only ever sees their own data.
- **Overview:** your numbers, application pipeline, fit chart, skills to work
  on and recent activity.
- **Ask the crew:** plain-language commands with a live agent timeline.
- **Approvals:** email and tailored resume side by side, edit first, then
  approve or reject. Items from one request are applied together.
- **Jobs:** analysed jobs ranked by fit, with matched and missing skills.
- **Companies:** every career board the crew watches, open roles, roles in
  India, roles that fit you, and a one-click "find my roles here".
- **Applications:** board and list views; record progress yourself.
- **Drafts:** edit resumes, emails and plans; edits become new versions and
  pending approvals switch to your edit.
- **Interview:** score a practice answer with strengths, weak spots and tips.
- **Profile:** resume drag-and-drop and job preferences.

The header always shows the email mode (dry run / test / LIVE).

## Secrets

API keys and passwords go only in your local `.env` (gitignored). The login
session key is created automatically in `.secret_key` (also gitignored). See
`.env.example`: add a free `GEMINI_API_KEY=...` (from aistudio.google.com/apikey) to let Gemini plan and draft, and
`SMTP_*` (with a Gmail App Password) when you want to send email.
