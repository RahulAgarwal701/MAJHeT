from langgraph.checkpoint.memory import InMemorySaver
from sqlalchemy import select

from app.agents import runner
from app.agents.graph import build_graph
from app.models import Application, ApplicationStatus, AuditLog, Job
from tests.test_planner import MAIN_EXAMPLE


def _user(client, email="u@example.com") -> int:
    return client.post("/users", json={"full_name": "U", "email": email}).json()["id"]


def _seed_drafted(client, uid, n=2):
    with client.session_factory() as db:
        ids = []
        for i in range(n):
            job = Job(source="test", external_id=f"{uid}-{i}", title=f"SDE {i}", company=f"Co{i}")
            db.add(job)
            db.flush()
            app_row = Application(user_id=uid, job_id=job.id, status=ApplicationStatus.DRAFTED)
            db.add(app_row)
            db.flush()
            ids.append((job.id, app_row.id))
        db.commit()
        return ids


def _status(client, app_id):
    with client.session_factory() as db:
        return db.get(Application, app_id).status


def test_main_example_routes_through_all_agents(client):
    uid = _user(client)
    r = client.post(f"/users/{uid}/commands", json={"text": MAIN_EXAMPLE})
    assert r.status_code == 201, r.text
    run = r.json()
    assert run["status"] == "completed"
    assert [x["intent"] for x in run["results"]] == [
        "find_jobs", "analyze_jd", "skill_gap", "tailor_resume", "prepare_application"]
    assert run["plan"]["steps"][0]["params"]["count"] == 20
    assert "Job Discovery Agent" in run["summary"]
    assert run["pending_approvals"] == []  # nothing drafted yet, so nothing to approve
    assert client.get(f"/users/{uid}/runs/{run['id']}").json()["id"] == run["id"]
    assert len(client.get(f"/users/{uid}/runs").json()) == 1


def test_track_applications_reads_db(client):
    uid = _user(client)
    _seed_drafted(client, uid, 2)
    run = client.post(f"/users/{uid}/commands", json={"text": "Track my applications."}).json()
    res = run["results"][0]
    assert res["status"] == "done"
    assert res["data"]["counts"] == {"drafted": 2}
    assert "2 application(s)" in res["message"]


def test_unmatched_command_completes_with_message(client):
    uid = _user(client)
    run = client.post(f"/users/{uid}/commands", json={"text": "hello there"}).json()
    assert run["status"] == "completed" and run["results"] == []
    assert "couldn't match" in run["summary"]


def test_approval_gate_pauses_and_respects_decisions(client):
    uid = _user(client)
    (_, a1), (_, a2) = _seed_drafted(client, uid, 2)

    run = client.post(f"/users/{uid}/commands", json={"text": "Submit my applications"}).json()
    assert run["status"] == "awaiting_approval"
    pending = run["pending_approvals"]
    assert [p["target_id"] for p in pending] == [a1, a2]
    assert all(p["action"] == "submit_application" for p in pending)
    assert _status(client, a1) == ApplicationStatus.PENDING_APPROVAL
    assert len(client.get(f"/users/{uid}/approvals").json()) == 2

    # First decision: run stays paused, nothing executed yet.
    r = client.post(f"/users/{uid}/approvals/{pending[0]['id']}/decision", json={"decision": "approved"})
    assert r.status_code == 200
    assert r.json()["status"] == "awaiting_approval"
    assert _status(client, a1) == ApplicationStatus.PENDING_APPROVAL

    # Second decision resumes the run.
    r = client.post(f"/users/{uid}/approvals/{pending[1]['id']}/decision",
                    json={"decision": "rejected", "comment": "not interested"})
    done = r.json()
    assert done["status"] == "completed"
    assert done["pending_approvals"] == []
    assert _status(client, a1) == ApplicationStatus.APPROVED  # approved, but no sender yet
    assert _status(client, a2) == ApplicationStatus.DECLINED_BY_USER
    assert {e["decision"] for e in done["execution"]} == {"approved", "rejected"}
    assert not any(e["sent"] for e in done["execution"])
    assert "1 approved, 1 declined, 0 sent" in done["summary"]

    # Can't decide twice; history is queryable.
    again = client.post(f"/users/{uid}/approvals/{pending[0]['id']}/decision", json={"decision": "rejected"})
    assert again.status_code == 409
    assert len(client.get(f"/users/{uid}/approvals?decision=rejected").json()) == 1


def test_approvals_scoped_to_user(client):
    a, b = _user(client, "a@x.com"), _user(client, "b@x.com")
    _seed_drafted(client, a, 1)
    run = client.post(f"/users/{a}/commands", json={"text": "Submit my applications"}).json()
    aid = run["pending_approvals"][0]["id"]
    assert client.post(f"/users/{b}/approvals/{aid}/decision", json={"decision": "approved"}).status_code == 404
    assert client.get(f"/users/{b}/runs/{run['id']}").status_code == 404
    assert client.get(f"/users/{b}/approvals").json() == []
    assert client.post(f"/users/{a}/approvals/{aid}/decision", json={"decision": "maybe"}).status_code == 422


def test_job_id_filter_and_top_n(client):
    uid = _user(client)
    seeded = _seed_drafted(client, uid, 3)
    job_id = seeded[1][0]
    run = client.post(f"/users/{uid}/commands", json={"text": f"Submit the application for job {job_id}"}).json()
    assert [p["target_id"] for p in run["pending_approvals"]] == [seeded[1][1]]


def test_command_validation(client):
    uid = _user(client)
    assert client.post(f"/users/{uid}/commands", json={"text": "hi"}).status_code == 422
    assert client.post("/users/999/commands", json={"text": "Track my applications"}).status_code == 404


def test_sender_called_only_after_approval(client):
    """With a real sender plugged in, approved applications become SUBMITTED."""
    sent = []

    class FakeSender:
        def send(self, db, application):
            sent.append(application.id)
            return {"sent": True}

    graph = build_graph(InMemorySaver(), sender=FakeSender())
    uid = _user(client)
    (_, a1), (_, a2) = _seed_drafted(client, uid, 2)
    with client.session_factory() as db:
        run = runner.start_run(db, client.session_factory, uid, "Submit my applications", graph=graph)
        assert run.status.value == "awaiting_approval"
        assert sent == []  # nothing sent before approval
        pend = runner.pending_approvals(db, run.id)
        from app.models import ApprovalDecision
        pend[0].decision = ApprovalDecision.APPROVED
        pend[1].decision = ApprovalDecision.REJECTED
        db.commit()
        run = runner.resume_if_ready(db, client.session_factory, run, graph=graph)
        assert run.status.value == "completed"
    assert sent == [a1]
    assert _status(client, a1) == ApplicationStatus.SUBMITTED
    assert _status(client, a2) == ApplicationStatus.DECLINED_BY_USER


def test_resume_does_nothing_while_pending(client):
    uid = _user(client)
    (_, a1), = _seed_drafted(client, uid, 1)
    with client.session_factory() as db:
        run = runner.start_run(db, client.session_factory, uid, "Submit my applications")
        run = runner.resume_if_ready(db, client.session_factory, run)
        assert run.status.value == "awaiting_approval"
    assert _status(client, a1) == ApplicationStatus.PENDING_APPROVAL


def test_audit_trail_for_run(client):
    uid = _user(client)
    _seed_drafted(client, uid, 1)
    run = client.post(f"/users/{uid}/commands", json={"text": "Submit my applications"}).json()
    client.post(f"/users/{uid}/approvals/{run['pending_approvals'][0]['id']}/decision", json={"decision": "approved"})
    with client.session_factory() as db:
        actions = [r.action for r in db.scalars(select(AuditLog).where(AuditLog.user_id == uid).order_by(AuditLog.id))]
    assert actions == ["user.created", "agent.prepare_application", "approval.requested",
                       "approval.approved", "submit_application.executed"]


def test_failed_run_is_recorded(client, monkeypatch):
    from app.agents import graph as graph_mod

    def boom(*a, **k):
        raise RuntimeError("planner exploded")

    monkeypatch.setattr(graph_mod, "plan_command", boom)
    uid = _user(client)
    run = client.post(f"/users/{uid}/commands", json={"text": "Track my applications"}).json()
    assert run["status"] == "failed"
    assert "planner exploded" in run["error"]
