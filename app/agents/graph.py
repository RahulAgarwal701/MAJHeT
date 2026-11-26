"""Supervisor graph (LangGraph).

    supervisor ──► <specialist agent> ──► supervisor ──► ... ──► consolidate
                                                                     │
                                         (any proposals?) ──no──► END
                                                │ yes
                                         request_approval
                                                │
                                         await_approval   ◄── pauses here (interrupt)
                                                │              until the user decides
                                             execute ──► END

The graph never submits anything on its own: `execute` acts only on approvals
the user marked "approved" in the database through the API.
"""

from __future__ import annotations

import operator
from datetime import datetime, timezone
from typing import Annotated, Any, Protocol, TypedDict

from langchain_core.runnables import RunnableConfig
from langgraph.graph import END, START, StateGraph
from langgraph.types import interrupt
from sqlalchemy.orm import Session

from app.agents.planner import Intent, StepParams, plan_command
from app.agents.specialists import AGENTS
from app.models import (
    Application,
    ApplicationStatus,
    Approval,
    ApprovalDecision,
    CareerProfile,
)
from app.services import audit


class SupervisorState(TypedDict, total=False):
    user_id: int
    command: str
    plan: dict
    next_step: int
    results: Annotated[list, operator.add]
    approval_ids: list[int]
    execution: list
    summary: str


class ApplicationSender(Protocol):
    def send(self, db: Session, application: Application) -> dict: ...


class NotYetConfiguredSender:
    """Phase 2 placeholder: records approval but sends nothing.

    Phase 5 replaces this with the email sender (your own account, credentials
    from .env). Until then approved applications stay in APPROVED status.
    """

    def send(self, db: Session, application: Application) -> dict:
        return {"sent": False, "reason": "Sending is not set up yet (arrives in Phase 5)."}


def _session(config: RunnableConfig) -> Session:
    return config["configurable"]["session_factory"]()


def _run_id(config: RunnableConfig) -> str:
    return config["configurable"]["thread_id"]


# --------------------------------------------------------------------------- nodes

def supervisor(state: SupervisorState, config: RunnableConfig) -> dict:
    if "plan" in state:
        return {}
    with _session(config) as db:
        profile = db.query(CareerProfile).filter_by(user_id=state["user_id"]).one_or_none()
        profile_dict = {
            "target_roles": profile.target_roles,
            "preferred_locations": profile.preferred_locations,
            "experience_level": profile.experience_level.value,
            "preferred_skills": profile.preferred_skills,
            "job_types": profile.job_types,
            "company_preferences": profile.company_preferences,
        } if profile else {}
    plan = plan_command(state["command"], profile_dict)
    return {"plan": plan.model_dump(mode="json"), "next_step": 0, "results": []}


def route_next(state: SupervisorState) -> str:
    steps = state["plan"]["steps"]
    i = state.get("next_step", 0)
    return steps[i]["intent"] if i < len(steps) else "consolidate"


def _make_agent_node(intent: Intent):
    agent = AGENTS[intent]

    def node(state: SupervisorState, config: RunnableConfig) -> dict:
        i = state["next_step"]
        params = StepParams.model_validate(state["plan"]["steps"][i].get("params") or {})
        with _session(config) as db:
            ctx = {"run_id": _run_id(config), "results": state.get("results", [])}
            result = agent(db, state["user_id"], params, ctx)
            audit.record(db, actor=result["agent"], action=f"agent.{intent.value}",
                         entity_type="agent_run", user_id=state["user_id"],
                         details={"run_id": _run_id(config), "status": result["status"]})
            db.commit()
        return {"results": [result], "next_step": i + 1}

    node.__name__ = intent.value
    return node


def consolidate(state: SupervisorState) -> dict:
    lines = [f"- {r['agent']}: {r['message']}" for r in state.get("results", [])]
    if not lines:
        lines = ["- I couldn't match that request to anything I can do yet."]
    return {"summary": "\n".join(lines)}


def needs_approval(state: SupervisorState) -> str:
    has = any(r.get("proposals") for r in state.get("results", []))
    return "request_approval" if has else END


def request_approval(state: SupervisorState, config: RunnableConfig) -> dict:
    ids = []
    with _session(config) as db:
        for r in state["results"]:
            for p in r.get("proposals", []):
                a = Approval(
                    user_id=state["user_id"], run_id=_run_id(config),
                    target_type=p["target_type"], target_id=p["target_id"],
                    action=p["action"], summary=p["summary"], requested_by=r["agent"],
                )
                db.add(a)
                db.flush()
                ids.append(a.id)
        audit.record(db, actor="Supervisor", action="approval.requested", entity_type="agent_run",
                     user_id=state["user_id"], details={"run_id": _run_id(config), "approval_ids": ids})
        db.commit()
    return {"approval_ids": ids}


def await_approval(state: SupervisorState) -> dict:
    # Pauses the run. The API resumes it once every approval has a decision.
    interrupt({"approval_ids": state["approval_ids"]})
    return {}


def make_execute(sender: ApplicationSender):
    def execute(state: SupervisorState, config: RunnableConfig) -> dict:
        outcomes = []
        with _session(config) as db:
            for aid in state.get("approval_ids", []):
                approval = db.get(Approval, aid)
                if approval is None or approval.target_type != "application":
                    continue
                app_row = db.get(Application, approval.target_id)
                if app_row is None:
                    continue
                if approval.decision == ApprovalDecision.APPROVED:
                    app_row.status = ApplicationStatus.APPROVED
                    outcome = sender.send(db, app_row)
                    if outcome.get("sent"):
                        app_row.status = ApplicationStatus.SUBMITTED
                        app_row.submitted_at = datetime.now(timezone.utc)
                elif approval.decision == ApprovalDecision.REJECTED:
                    app_row.status = ApplicationStatus.DECLINED_BY_USER
                    outcome = {"sent": False, "reason": "You declined this application."}
                else:  # still pending: never act
                    outcome = {"sent": False, "reason": "No decision yet."}
                outcomes.append({"approval_id": aid, "application_id": app_row.id,
                                 "decision": approval.decision.value,
                                 "status": app_row.status.value, **outcome})
                audit.record(db, actor="Supervisor", action="application.executed",
                             entity_type="application", entity_id=app_row.id,
                             user_id=state["user_id"], details=outcomes[-1])
            db.commit()
        approved = sum(o["decision"] == "approved" for o in outcomes)
        declined = sum(o["decision"] == "rejected" for o in outcomes)
        sent = sum(bool(o.get("sent")) for o in outcomes)
        extra = f"\n- Approvals: {approved} approved, {declined} declined, {sent} sent."
        return {"execution": outcomes, "summary": state.get("summary", "") + extra}

    return execute


# --------------------------------------------------------------------------- build

def build_graph(checkpointer: Any, sender: ApplicationSender | None = None):
    g = StateGraph(SupervisorState)
    g.add_node("supervisor", supervisor)
    for intent in Intent:
        g.add_node(intent.value, _make_agent_node(intent))
        g.add_edge(intent.value, "supervisor")
    g.add_node("consolidate", consolidate)
    g.add_node("request_approval", request_approval)
    g.add_node("await_approval", await_approval)
    g.add_node("execute", make_execute(sender or NotYetConfiguredSender()))

    g.add_edge(START, "supervisor")
    g.add_conditional_edges("supervisor", route_next,
                            [i.value for i in Intent] + ["consolidate"])
    g.add_conditional_edges("consolidate", needs_approval, ["request_approval", END])
    g.add_edge("request_approval", "await_approval")
    g.add_edge("await_approval", "execute")
    g.add_edge("execute", END)
    return g.compile(checkpointer=checkpointer)
