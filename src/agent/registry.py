"""Agent Registry — Manages agent lifecycle and metadata."""

import copy
import time
import uuid
from dataclasses import dataclass
from enum import Enum
from typing import Any, Dict, List, Optional, Set


class AgentStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPED = "stopped"
    FAILED = "failed"
    TERMINATED = "terminated"


class RegistryResolutionError(RuntimeError):
    """Raised when a pinned registry resolution is no longer safe to use."""


@dataclass(frozen=True)
class AgentResolution:
    agent_id: str
    name: str
    agent_type: str
    status: str
    config: Dict[str, Any]
    handler_generation: int
    resolved_at: float

    def to_agent_dict(self) -> Dict[str, Any]:
        return {
            "id": self.agent_id,
            "name": self.name,
            "type": self.agent_type,
            "status": self.status,
            "config": copy.deepcopy(self.config),
            "handler_generation": self.handler_generation,
        }


class AgentRegistry:
    TERMINAL_STATUSES = {
        AgentStatus.STOPPED.value,
        AgentStatus.FAILED.value,
        AgentStatus.TERMINATED.value,
    }

    def __init__(self, storage_backend: str = "memory"):
        self.storage_backend = storage_backend
        self._agents: Dict[str, Dict[str, Any]] = {}
        self._index: Dict[str, List[str]] = {}
        self._registry_generation = 0
        self._handler_generation = 0
        self._resolution_audit: List[Dict[str, Any]] = []

    def register(
        self,
        name: str,
        agent_type: str,
        config: Optional[Dict] = None,
    ) -> str:
        agent_id = str(uuid.uuid4())
        timestamp = time.time()
        self._registry_generation += 1
        self._handler_generation += 1
        self._agents[agent_id] = {
            "id": agent_id,
            "name": name,
            "type": agent_type,
            "status": AgentStatus.PENDING.value,
            "config": copy.deepcopy(config or {}),
            "created_at": timestamp,
            "updated_at": timestamp,
            "version": "1.0.0",
            "registry_generation": self._registry_generation,
            "handler_generation": self._handler_generation,
            "metrics": {"tasks_completed": 0, "errors": 0, "uptime": 0},
        }
        group = agent_type.split(".")[0]
        if group not in self._index:
            self._index[group] = []
        self._index[group].append(agent_id)
        return agent_id

    def get(self, agent_id: str) -> Optional[Dict[str, Any]]:
        agent = self._agents.get(agent_id)
        return copy.deepcopy(agent) if agent else None

    def list(
        self,
        status: Optional[AgentStatus] = None,
        group: Optional[str] = None,
    ) -> List[Dict[str, Any]]:
        agents = self._agents.values()
        if status:
            agents = [a for a in agents if a["status"] == status.value]
        if group:
            agent_ids = self._index.get(group, [])
            agents = [a for a in agents if a["id"] in agent_ids]
        return [copy.deepcopy(agent) for agent in agents]

    def update_status(self, agent_id: str, status: AgentStatus) -> bool:
        if agent_id not in self._agents:
            return False
        self._registry_generation += 1
        agent = self._agents[agent_id]
        agent["status"] = status.value
        agent["updated_at"] = time.time()
        agent["registry_generation"] = self._registry_generation
        return True

    def update_handler(
        self,
        agent_id: str,
        agent_type: Optional[str] = None,
        config: Optional[Dict] = None,
    ) -> bool:
        if agent_id not in self._agents:
            return False

        agent = self._agents[agent_id]
        old_group = agent["type"].split(".")[0]
        new_type = agent_type or agent["type"]
        new_group = new_type.split(".")[0]

        if new_group != old_group:
            if old_group in self._index:
                self._index[old_group] = [
                    item for item in self._index[old_group] if item != agent_id
                ]
            if agent_id not in self._index.setdefault(new_group, []):
                self._index[new_group].append(agent_id)

        self._registry_generation += 1
        self._handler_generation += 1
        agent["type"] = new_type
        if config is not None:
            agent["config"] = copy.deepcopy(config)
        agent["updated_at"] = time.time()
        agent["registry_generation"] = self._registry_generation
        agent["handler_generation"] = self._handler_generation
        return True

    def delete(self, agent_id: str) -> bool:
        if agent_id not in self._agents:
            return False
        self._registry_generation += 1
        self._handler_generation += 1
        agent = self._agents.pop(agent_id)
        group = agent["type"].split(".")[0]
        if group in self._index and agent_id in self._index[group]:
            self._index[group].remove(agent_id)
        return True

    def count(self) -> int:
        return len(self._agents)

    def resolve_for_attempt(self, agent_id: str) -> AgentResolution:
        agent = self._agents.get(agent_id)
        if not agent:
            self._record_resolution_decision(
                agent_id,
                "reject",
                "missing_agent",
            )
            raise RegistryResolutionError(
                "agent resolution rejected: missing_agent"
            )
        if agent["status"] in self.TERMINAL_STATUSES:
            self._record_resolution_decision(
                agent_id,
                "reject",
                "terminal_status",
                current_status=agent["status"],
            )
            raise RegistryResolutionError(
                "agent resolution rejected: terminal_status"
            )

        resolution = AgentResolution(
            agent_id=agent["id"],
            name=agent["name"],
            agent_type=agent["type"],
            status=agent["status"],
            config=copy.deepcopy(agent["config"]),
            handler_generation=agent["handler_generation"],
            resolved_at=time.time(),
        )
        self._record_resolution_decision(
            agent_id,
            "accept",
            "resolved",
            handler_generation=resolution.handler_generation,
        )
        return resolution

    def validate_attempt_resolution(
        self,
        resolution: AgentResolution,
        expected_statuses: Optional[Set[AgentStatus]] = None,
    ) -> None:
        agent = self._agents.get(resolution.agent_id)
        if not agent:
            self._record_resolution_decision(
                resolution.agent_id,
                "reject",
                "agent_removed",
                handler_generation=resolution.handler_generation,
            )
            raise RegistryResolutionError(
                "agent resolution stale: agent_removed"
            )

        if agent["status"] in self.TERMINAL_STATUSES:
            self._record_resolution_decision(
                resolution.agent_id,
                "reject",
                "terminal_status",
                current_status=agent["status"],
                handler_generation=resolution.handler_generation,
            )
            raise RegistryResolutionError(
                "agent resolution stale: terminal_status"
            )

        expected_values = {
            status.value for status in expected_statuses or set()
        }
        if expected_values and agent["status"] not in expected_values:
            self._record_resolution_decision(
                resolution.agent_id,
                "reject",
                "unexpected_status",
                current_status=agent["status"],
                handler_generation=resolution.handler_generation,
            )
            raise RegistryResolutionError(
                "agent resolution stale: unexpected_status"
            )

        if agent["handler_generation"] != resolution.handler_generation:
            self._record_resolution_decision(
                resolution.agent_id,
                "reject",
                "handler_generation_changed",
                handler_generation=resolution.handler_generation,
                current_generation=agent["handler_generation"],
            )
            raise RegistryResolutionError(
                "agent resolution stale: handler_generation_changed"
            )

        if agent["type"] != resolution.agent_type:
            self._record_resolution_decision(
                resolution.agent_id,
                "reject",
                "handler_type_changed",
                handler_generation=resolution.handler_generation,
                current_generation=agent["handler_generation"],
            )
            raise RegistryResolutionError(
                "agent resolution stale: handler_type_changed"
            )

    def resolution_audit_events(self) -> List[Dict[str, Any]]:
        return copy.deepcopy(self._resolution_audit)

    def _record_resolution_decision(
        self,
        agent_id: str,
        decision: str,
        reason: str,
        handler_generation: Optional[int] = None,
        current_generation: Optional[int] = None,
        current_status: Optional[str] = None,
    ) -> None:
        event = {
            "agent_id": agent_id,
            "decision": decision,
            "reason": reason,
            "timestamp": time.time(),
        }
        if handler_generation is not None:
            event["handler_generation"] = handler_generation
        if current_generation is not None:
            event["current_generation"] = current_generation
        if current_status is not None:
            event["current_status"] = current_status
        self._resolution_audit.append(event)

# 2019-01-29T11:24:49 update

# 2019-04-09T13:38:38 update

# 2019-04-11T11:24:12 update

# 2019-06-26T17:03:48 update

# 2019-07-03T14:55:48 update

# 2019-07-18T18:18:47 update

# 2019-11-05T11:27:19 update

# 2019-11-20T11:35:05 update

# 2019-11-23T15:28:54 update

# 2020-03-13T09:23:07 update

# 2020-03-30T19:31:18 update

# 2020-04-22T15:03:30 update

# 2020-07-21T10:00:48 update

# 2020-09-10T09:02:08 update

# 2020-09-10T13:39:12 update

# 2020-09-22T16:27:52 update

# 2020-10-15T10:33:14 update

# 2021-05-13T11:15:56 update

# 2021-07-07T14:57:13 update

# 2021-07-13T15:15:19 update

# 2021-07-27T10:18:16 update

# 2022-03-11T15:24:11 update

# 2022-09-22T13:24:20 update

# 2022-11-01T12:20:40 update

# 2023-01-30T12:32:27 update

# 2023-03-10T09:43:50 update

# 2023-05-10T14:28:01 update

# 2023-05-11T20:04:46 update

# 2023-05-30T17:00:59 update

# 2023-07-13T17:54:32 update

# 2023-07-20T19:04:20 update

# 2023-07-31T17:00:02 update

# 2023-09-05T19:42:07 update

# 2024-01-02T10:29:47 update

# 2024-09-17T12:45:29 update

# 2024-09-17T11:51:01 update

# 2024-11-06T18:20:15 update

# 2025-01-12T15:13:14 update

# 2025-01-14T20:24:39 update

# 2025-03-26T20:21:27 update

# 2025-04-10T18:27:06 update

# 2025-06-19T20:34:58 update

# 2025-06-21T20:23:53 update

# 2025-06-24T20:30:30 update

# 2025-07-03T13:28:03 update

# 2025-07-24T17:42:21 update

# 2025-08-19T17:42:23 update

# 2025-08-21T11:06:52 update

# 2025-10-24T09:10:08 update

# 2025-12-18T19:34:38 update

# 2026-02-06T11:22:22 update

# 2026-02-13T15:42:04 update

# 2026-04-10T08:16:30 update

# 2026-04-29T18:16:11 update
