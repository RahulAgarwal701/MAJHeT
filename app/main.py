from contextlib import asynccontextmanager
from pathlib import Path

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.agents.runner import get_graph
from app.api.routes import applications, auth, commands, insights, jobs, users

FRONTEND_DIST = Path(__file__).parent / "frontend_dist"
# All API routes live under /api; every other path is a page of the web app.
API_PREFIXES = ("api", "docs", "redoc", "openapi.json", "assets")


@asynccontextmanager
async def lifespan(app: FastAPI):
    # Build the Supervisor graph (and create LangGraph's checkpoint tables) at
    # startup. Doing it lazily inside a request deadlocks on Postgres, because
    # the checkpointer's CREATE INDEX CONCURRENTLY waits on the request's own
    # open transaction.
    get_graph()
    yield


app = FastAPI(
    title="MAJHeT",
    description="Multi-Agent Job Helper: autonomous job search & career operations.",
    version="1.0.0",
    lifespan=lifespan,
)
for r in (auth.router, users.router, commands.router, jobs.router, applications.router, insights.router):
    app.include_router(r, prefix="/api")


@app.get("/api/health", tags=["meta"])
@app.get("/health", include_in_schema=False)
def health() -> dict:
    return {"status": "ok"}


@app.get("/dashboard", include_in_schema=False)
@app.get("/dashboard/", include_in_schema=False)
def old_dashboard() -> RedirectResponse:
    return RedirectResponse("/")


# Web app (React, built into app/frontend_dist by `npm run build` in frontend/).
if (FRONTEND_DIST / "assets").is_dir():
    app.mount("/assets", StaticFiles(directory=FRONTEND_DIST / "assets"), name="assets")


@app.get("/{path:path}", include_in_schema=False)
def web_app(path: str):
    if path.split("/", 1)[0] in API_PREFIXES:
        raise HTTPException(404, "Not found")
    index = FRONTEND_DIST / "index.html"
    if not index.exists():
        raise HTTPException(404, "The web app isn't built yet. Run: cd frontend && npm install && npm run build")
    candidate = (FRONTEND_DIST / path).resolve()
    if path and candidate.is_file() and FRONTEND_DIST.resolve() in candidate.parents:
        return FileResponse(candidate)  # favicon.svg and other top-level files
    return FileResponse(index)  # client-side routes (/jobs, /login, ...)
