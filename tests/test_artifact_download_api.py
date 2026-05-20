from fastapi.testclient import TestClient

from src.api.artifacts import ArtifactRecord
from src.api.routes import artifact_store
from src.api.server import create_app


AUTH_HEADERS = {"Authorization": "Bearer test-token"}


def setup_function():
    artifact_store.clear()


def client():
    return TestClient(create_app())


def test_download_artifact_in_active_workspace():
    artifact_store.add(
        ArtifactRecord(
            artifact_id="build-log",
            workspace_id="workspace-a",
            filename="build.log",
            content=b"ok",
            content_type="text/plain",
        )
    )

    response = client().get(
        "/api/v2/artifacts/build-log/download",
        headers={
            **AUTH_HEADERS,
            "X-Workspace-Id": "workspace-a",
            "X-Workspace-Role": "reader",
        },
    )

    assert response.status_code == 200
    assert response.content == b"ok"
    assert response.headers["x-artifact-id"] == "build-log"
    assert response.headers["x-workspace-id"] == "workspace-a"


def test_cross_workspace_artifact_lookup_returns_404():
    artifact_store.add(
        ArtifactRecord(
            artifact_id="build-log",
            workspace_id="workspace-a",
            filename="build.log",
            content=b"secret",
        )
    )

    response = client().get(
        "/api/v2/artifacts/build-log/download",
        headers={
            **AUTH_HEADERS,
            "X-Workspace-Id": "workspace-b",
            "X-Workspace-Role": "reader",
        },
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Artifact not found"


def test_download_artifact_requires_authorization():
    artifact_store.add(
        ArtifactRecord(
            artifact_id="build-log",
            workspace_id="workspace-a",
            filename="build.log",
            content=b"ok",
        )
    )

    response = client().get(
        "/api/v2/artifacts/build-log/download",
        headers={
            "X-Workspace-Id": "workspace-a",
            "X-Workspace-Role": "reader",
        },
    )

    assert response.status_code == 401


def test_download_artifact_rejects_malformed_workspace_before_lookup(
    monkeypatch,
):
    def forbidden_lookup(workspace_id, artifact_id):
        raise AssertionError(
            "malformed requests must not perform artifact lookup"
        )

    monkeypatch.setattr(artifact_store, "get_for_workspace", forbidden_lookup)

    response = client().get(
        "/api/v2/artifacts/build-log/download",
        headers={
            **AUTH_HEADERS,
            "X-Workspace-Id": "../workspace-a",
            "X-Workspace-Role": "reader",
        },
    )

    assert response.status_code == 400
    assert "workspace_id" in response.json()["detail"]


def test_download_artifact_rejects_unsupported_role_before_lookup(
    monkeypatch,
):
    def forbidden_lookup(workspace_id, artifact_id):
        raise AssertionError(
            "unsupported roles must not perform artifact lookup"
        )

    monkeypatch.setattr(artifact_store, "get_for_workspace", forbidden_lookup)

    response = client().get(
        "/api/v2/artifacts/build-log/download",
        headers={
            **AUTH_HEADERS,
            "X-Workspace-Id": "workspace-a",
            "X-Workspace-Role": "guest",
        },
    )

    assert response.status_code == 400
    assert "role" in response.json()["detail"]
