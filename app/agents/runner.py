"""Start and resume Supervisor runs, and keep the agent_runs table in sync."""

from __future__ import annotations

import logging
import uuid
from collections.abc import Callable
from functools import lru_cache

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.types import Command
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.agents.graph import build_graph
from app.config import get_settings
from app.models import AgentRun, Approval, ApprovalDecision, RunStatus

log = logging.getLogger(__name__)
SessionFactory = Callable[[], Session]


def _make_checkpointer():
    url = get_settings().database_url
    if url.startswith("postgresql"):
        from langgraph.checkpoint.postgres import PostgresSaver
        from psycopg.rows import dict_row
        from psycopg_pool import ConnectionPool

        conninfo = url.replace("postgresql+psycopg://", "postgresql://", 1)
        pool = ConnectionPool(conninfo, max_size=10, open=True,
                              kwargs={"autocommit": True, "prepare_threshold": 0,
                                      "row_factory": dict_row})
        saver = PostgresSaver(pool)
        saver.setup()
        return saver
    return InMemorySaver()


@lru_cache
def get_graph():
    return build_graph(_make_checkpointer())


def _config(run_id: str, session_factory: SessionFactory) -> dict:
    return {"configurable": {"thread_id": run_id, "session_factory": session_factory}}


def _sync(db: Session, run: AgentRun, graph, config: dict) -> AgentRun:
    snap = graph.get_state(config)
    values = snap.values
    run.plan = values.get("plan", {})
    run.results = values.get("results", [])
    run.summary = values.get("summary", "")
    run.execution = values.get("execution", [])
    run.status = RunStatus.AWAITING_APPROVAL if "await_approval" in (snap.next or ()) \
        else RunStatus.COMPLETED
    db.commit()
    return run


def start_run(db: Session, session_factory: SessionFactory, user_id: int, command: str,
              graph=None) -> AgentRun:
    graph = graph or get_graph()
    run = AgentRun(id=str(uuid.uuid4()), user_id=user_id, command=command)
    db.add(run)
    db.commit()
    config = _config(run.id, session_factory)
    try:
        graph.invoke({"user_id": user_id, "command": command}, config)
    except Exception as e:  # keep a record of failed runs
        log.exception("run %s failed", run.id)
        db.rollback()
        run.status, run.error = RunStatus.FAILED, f"{type(e).__name__}: {e}"
        db.commit()
        return run
    db.refresh(run)
    return _sync(db, run, graph, config)


def pending_approvals(db: Session, run_id: str) -> list[Approval]:
    return list(db.scalars(select(Approval).where(
        Approval.run_id == run_id, Approval.decision == ApprovalDecision.PENDING)))


def resume_if_ready(db: Session, session_factory: SessionFactory, run: AgentRun,
                    graph=None) -> AgentRun:
    """Resume a paused run once every approval in it has a decision."""
    if run.status != RunStatus.AWAITING_APPROVAL or pending_approvals(db, run.id):
        return run
    graph = graph or get_graph()
    config = _config(run.id, session_factory)
    try:
        graph.invoke(Command(resume=True), config)
    except Exception as e:
        log.exception("resume of run %s failed", run.id)
        db.rollback()
        run.status, run.error = RunStatus.FAILED, f"{type(e).__name__}: {e}"
        db.commit()
        return run
    db.refresh(run)
    return _sync(db, run, graph, config)
