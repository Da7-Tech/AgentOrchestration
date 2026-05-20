import logging

from fastapi.testclient import TestClient

from src.api.server import create_app


def test_cors_preflight_short_circuits_before_auth():
    client = TestClient(create_app())

    response = client.options(
        "/api/v2/agents",
        headers={
            "Origin": "https://console.example",
            "Access-Control-Request-Method": "GET",
        },
    )

    assert response.status_code == 200
    assert (
        response.headers["access-control-allow-origin"]
        == "https://console.example"
    )
    assert "GET" in response.headers["access-control-allow-methods"]


def test_non_preflight_options_still_requires_auth():
    client = TestClient(create_app())

    response = client.options(
        "/api/v2/agents",
        headers={"Origin": "https://console.example"},
    )

    assert response.status_code == 401
    assert response.text == "Unauthorized"
    assert "access-control-allow-origin" in response.headers


def test_real_cors_request_still_requires_auth():
    client = TestClient(create_app())

    response = client.get(
        "/api/v2/agents",
        headers={"Origin": "https://console.example"},
    )

    assert response.status_code == 401
    assert response.text == "Unauthorized"
    assert "access-control-allow-origin" in response.headers


def test_authenticated_cors_request_reaches_handler():
    client = TestClient(create_app())

    response = client.get(
        "/api/v2/agents",
        headers={
            "Origin": "https://console.example",
            "Authorization": "Bearer test-token",
        },
    )

    assert response.status_code == 200
    assert "agents" in response.json()
    assert "access-control-allow-origin" in response.headers


def test_authenticated_request_logs_without_sensitive_headers(caplog):
    client = TestClient(create_app())
    secret_token = "Bearer sensitive-token-value"

    with caplog.at_level(logging.INFO, logger="src.api.middleware"):
        response = client.get(
            "/api/v2/agents",
            headers={
                "Origin": "https://console.example",
                "Authorization": secret_token,
            },
        )

    assert response.status_code == 200
    assert "GET /api/v2/agents 200" in caplog.text
    assert secret_token not in caplog.text
    assert "Authorization" not in caplog.text


def test_preflight_and_auth_rejections_skip_stateful_rate_limit():
    client = TestClient(create_app())
    preflight_headers = {
        "Origin": "https://console.example",
        "Access-Control-Request-Method": "GET",
    }
    real_request_headers = {"Origin": "https://console.example"}

    for _ in range(105):
        preflight = client.options(
            "/api/v2/agents",
            headers=preflight_headers,
        )
        rejected = client.get(
            "/api/v2/agents",
            headers=real_request_headers,
        )

        assert preflight.status_code == 200
        assert rejected.status_code == 401

    authenticated = client.get(
        "/api/v2/agents",
        headers={
            "Origin": "https://console.example",
            "Authorization": "Bearer test-token",
        },
    )

    assert authenticated.status_code == 200
