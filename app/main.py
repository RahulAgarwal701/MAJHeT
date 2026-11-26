from contextlib import asynccontextmanager

from pathlib import Path

from fastapi import FastAPI
from fastapi.responses import RedirectResponse
from fastapi.staticfiles import StaticFiles

from app.agents.runner import get_graph
from app.api.routes import applications, auth, commands, insights, jobs, users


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
    version="0.6.0",
    lifespan=lifespan,
)
app.include_router(auth.router)
app.include_router(users.router)
app.include_router(commands.router)
app.include_router(jobs.router)
app.include_router(applications.router)
app.include_router(insights.router)


# Review dashboard (static files, no build step). Local use only: there is no login,
# so run the server on localhost (the default for uvicorn).
app.mount("/dashboard", StaticFiles(directory=Path(__file__).parent / "static", html=True), name="dashboard")


@app.get("/", include_in_schema=False)
def root() -> RedirectResponse:
    return RedirectResponse("/dashboard/")


@app.get("/health", tags=["meta"])
def health() -> dict:
    return {"status": "ok"}
