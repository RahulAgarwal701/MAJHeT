from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.agents.runner import get_graph
from app.api.routes import applications, commands, jobs, users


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
    version="0.5.0",
    lifespan=lifespan,
)
app.include_router(users.router)
app.include_router(commands.router)
app.include_router(jobs.router)
app.include_router(applications.router)


@app.get("/health", tags=["meta"])
def health() -> dict:
    return {"status": "ok"}
