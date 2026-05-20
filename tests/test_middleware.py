import logging

import pytest
from starlette.responses import Response
from starlette.testclient import TestClient

from src.api.middleware import RateLimitMiddleware
from src.api.server import create_app


class BodyReadingApp:
    def __init__(self):
        self.body_reads = 0
        self.body_bytes = 0
        self.scopes = []

    async def __call__(self, scope, receive, send):
        self.scopes.append(scope)
        assert scope["state"]["rate_limit"]["allowed"] is True
        body = b""
        while True:
            message = await receive()
            if message["type"] == "http.disconnect":
                break
            if message["type"] == "http.request":
                body += message.get("body", b"")
                if not message.get("more_body", False):
                    break

        self.body_reads += 1
        self.body_bytes += len(body)
        response = Response("ok")
        await response(scope, receive, send)


class FailingApp:
    def __init__(self):
        self.scope = None

    async def __call__(self, scope, receive, send):
        self.scope = scope
        assert scope["state"]["rate_limit"]["allowed"] is True
        raise RuntimeError("handler exploded")


def test_create_app_places_rate_limit_first_in_ingress_stack():
    app = create_app()
    assert app.user_middleware[0].cls is RateLimitMiddleware


def test_rate_limit_rejects_before_body_read_and_sets_safe_headers(caplog):
    current_time = [100.0]
    app = BodyReadingApp()
    client = TestClient(
        RateLimitMiddleware(
            app,
            max_requests=1,
            window=60,
            time_provider=lambda: current_time[0],
        )
    )

    accepted = client.post("/api/v2/agents", content=b"first-secret")
    assert accepted.status_code == 200
    assert accepted.headers["x-ratelimit-decision"] == "allowed"
    assert accepted.headers["x-ratelimit-remaining"] == "0"
    assert app.body_reads == 1
    assert app.body_bytes == len(b"first-secret")
    assert "rate_limit" not in app.scopes[0]["state"]

    caplog.set_level(logging.WARNING, logger="src.api.middleware")
    rejected = client.post("/api/v2/agents", content=b"second-secret")

    assert rejected.status_code == 429
    assert rejected.text == "Too many requests"
    assert rejected.headers["x-ratelimit-decision"] == "limited"
    assert rejected.headers["x-ratelimit-remaining"] == "0"
    assert rejected.headers["retry-after"] == "60"
    assert app.body_reads == 1
    assert app.body_bytes == len(b"first-secret")
    assert "before body parsing" in caplog.text
    assert "second-secret" not in caplog.text


def test_rate_limit_state_is_cleared_when_downstream_raises():
    app = FailingApp()
    client = TestClient(
        RateLimitMiddleware(
            app,
            max_requests=5,
            window=60,
            time_provider=lambda: 200.0,
        )
    )

    with pytest.raises(RuntimeError, match="handler exploded"):
        client.get("/api/v2/fail")

    assert app.scope is not None
    assert "rate_limit" not in app.scope["state"]
