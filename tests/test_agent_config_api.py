from fastapi.testclient import TestClient

from src.agent import AgentRegistry
from src.api import routes
from src.api.server import create_app


class TrackingRegistry(AgentRegistry):
    def __init__(self):
        super().__init__()
        self.get_calls = 0

    def get(self, agent_id):
        self.get_calls += 1
        return super().get(agent_id)


def _client_with_registry(registry=None):
    routes.registry = registry or AgentRegistry()
    return TestClient(create_app()), routes.registry


def test_batch_update_agent_config_requires_authorization():
    client, registry = _client_with_registry()
    agent_id = registry.register(
        "worker",
        "worker.processor",
        {"limit": 1},
    )

    response = client.patch(
        "/api/v2/agents/config/batch",
        json={"updates": [{"agent_id": agent_id, "config": {"limit": 2}}]},
    )

    assert response.status_code == 401
    assert registry.get(agent_id)["config"] == {"limit": 1}


def test_batch_update_agent_config_updates_authorized_request():
    client, registry = _client_with_registry()
    agent_id = registry.register(
        "worker",
        "worker.processor",
        {"limit": 1, "region": "us"},
    )

    response = client.patch(
        "/api/v2/agents/config/batch",
        headers={"Authorization": "Bearer test-token"},
        json={"updates": [{"agent_id": agent_id, "config": {"limit": 2}}]},
    )

    assert response.status_code == 200
    assert response.json() == {"updated": [agent_id], "count": 1}
    assert registry.get(agent_id)["config"] == {
        "limit": 2,
        "region": "us",
    }


def test_batch_update_agent_config_rejects_malformed_before_lookup():
    registry = TrackingRegistry()
    client, _ = _client_with_registry(registry)

    response = client.patch(
        "/api/v2/agents/config/batch",
        headers={"Authorization": "Bearer test-token"},
        json={"updates": [{"agent_id": "agent-1", "config": "bad"}]},
    )

    assert response.status_code == 400
    assert registry.get_calls == 0


def test_batch_update_agent_config_is_atomic_when_agent_missing():
    client, registry = _client_with_registry()
    agent_id = registry.register(
        "worker",
        "worker.processor",
        {"limit": 1},
    )

    response = client.patch(
        "/api/v2/agents/config/batch",
        headers={"Authorization": "Bearer test-token"},
        json={
            "updates": [
                {"agent_id": agent_id, "config": {"limit": 2}},
                {"agent_id": "missing-agent", "config": {"limit": 3}},
            ]
        },
    )

    assert response.status_code == 404
    assert registry.get(agent_id)["config"] == {"limit": 1}
