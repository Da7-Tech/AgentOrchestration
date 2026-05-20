from fastapi.testclient import TestClient

from src.api.approvals import HumanStep, RunRecord
from src.api.routes import approval_store
from src.api.server import create_app


AUTH_HEADERS = {"Authorization": "Bearer test-token"}


def setup_function():
    approval_store.clear()


def client():
    return TestClient(create_app())


def add_run(state="waiting_for_human", step_state="pending"):
    step = HumanStep(step_id="step-a", state=step_state)
    run = RunRecord(
        run_id="run-a",
        workspace_id="workspace-a",
        state=state,
        steps={step.step_id: step},
    )
    approval_store.add(run)
    return run, step


def test_approval_succeeds_for_waiting_run_and_operator():
    run, step = add_run()

    response = client().post(
        "/api/v2/runs/run-a/steps/step-a/approve",
        headers={
            **AUTH_HEADERS,
            "X-Workspace-Id": "workspace-a",
            "X-Workspace-Role": "operator",
            "X-Actor-Id": "operator-a",
        },
    )

    assert response.status_code == 200
    assert response.json()["state"] == "approved"
    assert response.json()["approved_by"] == "operator-a"
    assert run.steps["step-a"].state == "approved"
    assert step.approved_by == "operator-a"


def test_approval_requires_authorization():
    add_run()

    response = client().post(
        "/api/v2/runs/run-a/steps/step-a/approve",
        headers={
            "X-Workspace-Id": "workspace-a",
            "X-Workspace-Role": "operator",
        },
    )

    assert response.status_code == 401


def test_malformed_workspace_rejected_before_lookup(monkeypatch):
    add_run()

    def forbidden_lookup(workspace_id, run_id):
        raise AssertionError("malformed input must not perform lookup")

    monkeypatch.setattr(approval_store, "get_for_workspace", forbidden_lookup)

    response = client().post(
        "/api/v2/runs/run-a/steps/step-a/approve",
        headers={
            **AUTH_HEADERS,
            "X-Workspace-Id": "../workspace-a",
            "X-Workspace-Role": "operator",
        },
    )

    assert response.status_code == 400
    assert "workspace_id" in response.json()["detail"]


def test_unsupported_role_rejected_before_lookup(monkeypatch):
    add_run()

    def forbidden_lookup(workspace_id, run_id):
        raise AssertionError("role failure must not perform lookup")

    monkeypatch.setattr(approval_store, "get_for_workspace", forbidden_lookup)

    response = client().post(
        "/api/v2/runs/run-a/steps/step-a/approve",
        headers={
            **AUTH_HEADERS,
            "X-Workspace-Id": "workspace-a",
            "X-Workspace-Role": "viewer",
        },
    )

    assert response.status_code == 403
    assert "role" in response.json()["detail"]


def test_wrong_run_state_rejected_before_mutation():
    run, step = add_run(state="running")

    response = client().post(
        "/api/v2/runs/run-a/steps/step-a/approve",
        headers={
            **AUTH_HEADERS,
            "X-Workspace-Id": "workspace-a",
            "X-Workspace-Role": "operator",
        },
    )

    assert response.status_code == 409
    assert run.state == "running"
    assert step.state == "pending"
    assert step.approved_by is None
