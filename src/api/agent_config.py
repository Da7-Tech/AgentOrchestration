"""Shared agent configuration update service."""

from dataclasses import dataclass
from typing import Any, Dict, List

from src.agent import AgentRegistry


@dataclass(frozen=True)
class AgentConfigBatchError(Exception):
    status_code: int
    detail: str


def _validate_updates(payload: Dict[str, Any]) -> List[Dict[str, Any]]:
    if not isinstance(payload, dict):
        raise AgentConfigBatchError(400, "Request body must be an object")

    updates = payload.get("updates")
    if not isinstance(updates, list) or not updates:
        raise AgentConfigBatchError(400, "updates must be a non-empty list")

    seen = set()
    normalized = []
    for index, update in enumerate(updates):
        if not isinstance(update, dict):
            raise AgentConfigBatchError(
                400,
                f"updates[{index}] must be an object",
            )

        agent_id = update.get("agent_id")
        if not isinstance(agent_id, str) or not agent_id.strip():
            raise AgentConfigBatchError(
                400,
                f"updates[{index}].agent_id must be a non-empty string",
            )

        if agent_id in seen:
            raise AgentConfigBatchError(
                400,
                f"duplicate update for agent {agent_id}",
            )
        seen.add(agent_id)

        config = update.get("config")
        if not isinstance(config, dict):
            raise AgentConfigBatchError(
                400,
                f"updates[{index}].config must be an object",
            )

        normalized.append({"agent_id": agent_id, "config": dict(config)})
    return normalized


def batch_update_agent_config(
    registry: AgentRegistry,
    payload: Dict[str, Any],
) -> Dict[str, Any]:
    updates = _validate_updates(payload)

    agents = {}
    for update in updates:
        agent_id = update["agent_id"]
        agent = registry.get(agent_id)
        if agent is None:
            raise AgentConfigBatchError(404, f"Agent {agent_id} not found")
        agents[agent_id] = agent

    original_configs = {
        agent_id: dict(agent.get("config", {}))
        for agent_id, agent in agents.items()
    }

    try:
        for update in updates:
            agent_id = update["agent_id"]
            agents[agent_id]["config"] = {
                **agents[agent_id].get("config", {}),
                **update["config"],
            }
    except Exception:
        for agent_id, config in original_configs.items():
            agents[agent_id]["config"] = config
        raise

    return {
        "updated": [update["agent_id"] for update in updates],
        "count": len(updates),
    }
