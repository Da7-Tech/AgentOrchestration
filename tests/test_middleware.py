from fastapi import FastAPI
from fastapi.testclient import TestClient

from src.api.middleware import AuthMiddleware
from src.api.server import create_app


def test_cors_preflight_bypasses_auth():
    client = TestClient(create_app())

    response = client.options(
        "/api/v2/agents",
        headers={
            "Origin": "https://example.com",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert response.headers["x-auth-decision"] == "cors_preflight"


def test_plain_options_requires_auth():
    client = TestClient(create_app())

    response = client.options("/api/v2/agents")

    assert response.status_code == 401
    assert response.headers["x-auth-decision"] == "missing_bearer"


def test_real_request_with_preflight_headers_still_requires_auth():
    client = TestClient(create_app())

    response = client.get(
        "/api/v2/agents",
        headers={
            "Origin": "https://example.com",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 401
    assert response.headers["x-auth-decision"] == "missing_bearer"


def test_authorized_request_records_sanitized_decision():
    client = TestClient(create_app())

    response = client.get(
        "/api/v2/agents",
        headers={"Authorization": "Bearer test-token"},
    )

    assert response.status_code == 200
    assert response.headers["x-auth-decision"] == "authorized"


def test_exception_path_does_not_poison_next_decision():
    app = FastAPI()
    app.add_middleware(AuthMiddleware)

    @app.get("/api/v2/fail")
    async def fail():
        raise RuntimeError("boom")

    @app.get("/api/v2/ok")
    async def ok():
        return {"ok": True}

    client = TestClient(app, raise_server_exceptions=False)

    failed = client.get(
        "/api/v2/fail",
        headers={"Authorization": "Bearer test-token"},
    )
    assert failed.status_code == 500

    rejected = client.get("/api/v2/ok")
    assert rejected.status_code == 401
    assert rejected.headers["x-auth-decision"] == "missing_bearer"
