"""Shared agent config update guards."""

import re
from typing import Any, Dict, Optional


_ETAG_RE = re.compile(r'^"([0-9]+)"$')


class AgentConfigUpdateError(Exception):
    def __init__(self, status_code: int, detail: str):
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


def format_config_etag(version: int) -> str:
    return f'"{version}"'


def _parse_if_match(if_match: Optional[str]) -> int:
    if if_match is None:
        raise AgentConfigUpdateError(428, "If-Match header is required")

    match = _ETAG_RE.fullmatch(if_match.strip())
    if not match:
        raise AgentConfigUpdateError(
            400,
            "If-Match must be a quoted numeric ETag",
        )

    return int(match.group(1))


def _validate_request(agent_id: str, payload: Any) -> Dict[str, Any]:
    if not isinstance(agent_id, str) or not agent_id.strip():
        raise AgentConfigUpdateError(
            400,
            "agent_id must be a non-empty string",
        )

    if not isinstance(payload, dict):
        raise AgentConfigUpdateError(400, "request body must be an object")

    config = payload.get("config")
    if not isinstance(config, dict):
        raise AgentConfigUpdateError(400, "config must be an object")

    return dict(config)


def update_agent_config(
    registry: Any,
    agent_id: str,
    payload: Any,
    if_match: Optional[str],
) -> Dict[str, Any]:
    config = _validate_request(agent_id, payload)
    expected_version = _parse_if_match(if_match)

    result = registry.update_config(
        agent_id,
        config,
        expected_config_version=expected_version,
    )

    if result is None:
        raise AgentConfigUpdateError(404, "Agent not found")

    if not result["updated"]:
        raise AgentConfigUpdateError(412, "Agent config ETag is stale")

    return result["agent"]
