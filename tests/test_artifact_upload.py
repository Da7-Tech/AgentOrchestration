from fastapi.testclient import TestClient

from src.api import artifacts
from src.api.artifacts import artifact_store
from src.api.server import create_app


AUTH_HEADERS = {"Authorization": "Bearer test-token"}


def make_client() -> TestClient:
    artifact_store.clear()
    return TestClient(create_app())


def test_authorized_artifact_upload_stores_payload():
    client = make_client()

    response = client.post(
        "/api/v2/artifacts/report-2026/upload",
        content=b"artifact-bytes",
        headers=AUTH_HEADERS,
    )

    assert response.status_code == 200
    assert response.json()["size"] == len(b"artifact-bytes")
    stored = artifact_store.get("report-2026")
    assert stored is not None
    assert stored.payload == b"artifact-bytes"


def test_unauthorized_upload_does_not_mutate_store():
    client = make_client()

    response = client.post(
        "/api/v2/artifacts/blocked/upload",
        content=b"artifact-bytes",
    )

    assert response.status_code == 401
    assert artifact_store.count() == 0


def test_malformed_content_length_fails_before_mutation():
    client = make_client()

    response = client.post(
        "/api/v2/artifacts/bad-length/upload",
        content=b"artifact-bytes",
        headers={**AUTH_HEADERS, "Content-Length": "not-a-number"},
    )

    assert response.status_code == 400
    assert artifact_store.count() == 0


def test_declared_oversized_upload_fails_before_mutation(monkeypatch):
    monkeypatch.setattr(artifacts, "MAX_ARTIFACT_UPLOAD_BYTES", 8)
    client = make_client()

    response = client.post(
        "/api/v2/artifacts/too-large/upload",
        content=b"small",
        headers={**AUTH_HEADERS, "Content-Length": "9"},
    )

    assert response.status_code == 413
    assert artifact_store.count() == 0


def test_streamed_oversized_upload_fails_without_mutation(monkeypatch):
    monkeypatch.setattr(artifacts, "MAX_ARTIFACT_UPLOAD_BYTES", 8)
    client = make_client()

    def body():
        yield b"1234"
        yield b"56789"

    response = client.post(
        "/api/v2/artifacts/streamed/upload",
        content=body(),
        headers=AUTH_HEADERS,
    )

    assert response.status_code == 413
    assert artifact_store.count() == 0


def test_empty_upload_fails_without_mutation():
    client = make_client()

    response = client.post(
        "/api/v2/artifacts/empty/upload",
        content=b"",
        headers=AUTH_HEADERS,
    )

    assert response.status_code == 400
    assert artifact_store.count() == 0


def test_invalid_artifact_id_fails_before_mutation():
    client = make_client()

    response = client.post(
        "/api/v2/artifacts/../secret/upload",
        content=b"artifact-bytes",
        headers=AUTH_HEADERS,
    )

    assert response.status_code in {404, 422}
    assert artifact_store.count() == 0


def test_workspace_artifact_upload_scopes_storage():
    client = make_client()

    response = client.post(
        "/api/v2/workspaces/workspace-a/artifacts/report/upload",
        content=b"workspace-bytes",
        headers=AUTH_HEADERS,
    )

    assert response.status_code == 200
    stored = artifact_store.get("report", workspace_id="workspace-a")
    assert stored is not None
    assert stored.payload == b"workspace-bytes"
    assert artifact_store.get("report") is None
