from fastapi.testclient import TestClient

import src.api.routes as routes
from src.agent.registry import AgentRegistry
from src.api.server import create_app


AUTH = {"Authorization": "Bearer test-token"}


def make_client(monkeypatch, registry=None):
    registry = registry or AgentRegistry()
    monkeypatch.setattr(routes, "registry", registry)
    return TestClient(create_app()), registry


class TrackingRegistry(AgentRegistry):
    def __init__(self):
        super().__init__()
        self.config_update_calls = 0

    def update_config(self, *args, **kwargs):
        self.config_update_calls += 1
        return super().update_config(*args, **kwargs)


def test_patch_agent_config_requires_authorization(monkeypatch):
    client, registry = make_client(monkeypatch)
    agent_id = registry.register("worker", "worker.processor", {"limit": 1})

    response = client.patch(
        f"/api/v2/agents/{agent_id}/config",
        headers={"If-Match": '"1"'},
        json={"config": {"limit": 2}},
    )

    assert response.status_code == 401
    agent = registry.get(agent_id)
    assert agent["config"] == {"limit": 1}
    assert agent["config_version"] == 1


def test_patch_agent_config_updates_with_current_etag(monkeypatch):
    client, registry = make_client(monkeypatch)
    agent_id = registry.register("worker", "worker.processor", {"limit": 1})

    response = client.patch(
        f"/api/v2/agents/{agent_id}/config",
        headers={**AUTH, "If-Match": '"1"'},
        json={"config": {"limit": 2, "enabled": True}},
    )

    assert response.status_code == 200
    assert response.headers["etag"] == '"2"'
    body = response.json()
    assert body["config"] == {"limit": 2, "enabled": True}
    assert body["config_version"] == 2


def test_patch_agent_config_rejects_stale_etag_without_mutation(monkeypatch):
    client, registry = make_client(monkeypatch)
    agent_id = registry.register("worker", "worker.processor", {"limit": 1})

    first = client.patch(
        f"/api/v2/agents/{agent_id}/config",
        headers={**AUTH, "If-Match": '"1"'},
        json={"config": {"limit": 2}},
    )
    retry = client.patch(
        f"/api/v2/agents/{agent_id}/config",
        headers={**AUTH, "If-Match": '"1"'},
        json={"config": {"limit": 99}},
    )

    assert first.status_code == 200
    assert retry.status_code == 412
    agent = registry.get(agent_id)
    assert agent["config"] == {"limit": 2}
    assert agent["config_version"] == 2


def test_patch_agent_config_requires_if_match_before_mutation(monkeypatch):
    client, registry = make_client(monkeypatch)
    agent_id = registry.register("worker", "worker.processor", {"limit": 1})

    response = client.patch(
        f"/api/v2/agents/{agent_id}/config",
        headers=AUTH,
        json={"config": {"limit": 2}},
    )

    assert response.status_code == 428
    assert registry.get(agent_id)["config"] == {"limit": 1}


def test_patch_agent_config_rejects_malformed_etag(monkeypatch):
    client, registry = make_client(monkeypatch)
    agent_id = registry.register("worker", "worker.processor", {"limit": 1})

    response = client.patch(
        f"/api/v2/agents/{agent_id}/config",
        headers={**AUTH, "If-Match": "1"},
        json={"config": {"limit": 2}},
    )

    assert response.status_code == 400
    assert registry.get(agent_id)["config"] == {"limit": 1}


def test_patch_agent_config_rejects_malformed_body_before_lookup(
    monkeypatch,
):
    registry = TrackingRegistry()
    client, _ = make_client(monkeypatch, registry)
    agent_id = registry.register("worker", "worker.processor", {"limit": 1})

    response = client.patch(
        f"/api/v2/agents/{agent_id}/config",
        headers={**AUTH, "If-Match": '"1"'},
        json={"config": "not-an-object"},
    )

    assert response.status_code == 400
    assert registry.config_update_calls == 0
    assert registry.get(agent_id)["config"] == {"limit": 1}


def test_patch_agent_config_returns_not_found_without_mutation(
    monkeypatch,
):
    client, registry = make_client(monkeypatch)
    agent_id = registry.register("worker", "worker.processor", {"limit": 1})

    response = client.patch(
        "/api/v2/agents/missing-agent/config",
        headers={**AUTH, "If-Match": '"1"'},
        json={"config": {"limit": 2}},
    )

    assert response.status_code == 404
    assert registry.get(agent_id)["config"] == {"limit": 1}
