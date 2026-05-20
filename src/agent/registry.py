"""Agent Registry — Manages agent lifecycle and metadata."""

import time
import uuid
from enum import Enum
from typing import Any, Dict, List, Optional, Tuple


class AgentStatus(Enum):
    PENDING = "pending"
    RUNNING = "running"
    PAUSED = "paused"
    STOPPED = "stopped"
    FAILED = "failed"
    TERMINATED = "terminated"


class AgentRegistry:
    UNROUTABLE_STATUSES = {
        AgentStatus.PAUSED.value,
        AgentStatus.STOPPED.value,
        AgentStatus.FAILED.value,
        AgentStatus.TERMINATED.value,
    }

    def __init__(self, storage_backend: str = "memory"):
        self.storage_backend = storage_backend
        self._agents: Dict[str, Dict[str, Any]] = {}
        self._index: Dict[str, List[str]] = {}
        self._route_cache: Dict[Tuple[str, Optional[str], bool], str] = {}
        self._audit_records: List[Dict[str, Any]] = []

    def register(
        self,
        name: str,
        agent_type: str,
        config: Optional[Dict] = None,
    ) -> str:
        agent_id = str(uuid.uuid4())
        timestamp = time.time()
        config = config or {}
        self._agents[agent_id] = {
            "id": agent_id,
            "name": name,
            "type": agent_type,
            "status": AgentStatus.PENDING.value,
            "config": config,
            "health": self._initial_health(config, timestamp),
            "created_at": timestamp,
            "updated_at": timestamp,
            "version": "1.0.0",
            "metrics": {"tasks_completed": 0, "errors": 0, "uptime": 0},
        }
        group = agent_type.split(".")[0]
        if group not in self._index:
            self._index[group] = []
        self._index[group].append(agent_id)
        self._invalidate_route_cache("register", agent_type)
        return agent_id

    def get(self, agent_id: str) -> Optional[Dict[str, Any]]:
        return self._agents.get(agent_id)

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
        return list(agents)

    def update_status(self, agent_id: str, status: AgentStatus) -> bool:
        if agent_id not in self._agents:
            return False
        self._agents[agent_id]["status"] = status.value
        self._agents[agent_id]["updated_at"] = time.time()
        self._invalidate_route_cache(
            "status_update",
            self._agents[agent_id]["type"],
        )
        return True

    def update_health(
        self,
        agent_id: str,
        healthy: bool,
        reason: Optional[str] = None,
    ) -> bool:
        if agent_id not in self._agents:
            return False
        agent = self._agents[agent_id]
        agent["health"] = {
            "healthy": bool(healthy),
            "reason": reason,
            "updated_at": time.time(),
        }
        agent["updated_at"] = time.time()
        self._invalidate_route_cache("health_update", agent["type"])
        return True

    def resolve(
        self,
        agent_type: str,
        required_capability: Optional[str] = None,
        include_unhealthy: bool = False,
    ) -> Optional[Dict[str, Any]]:
        cache_key = (agent_type, required_capability, include_unhealthy)
        cached_agent_id = self._route_cache.get(cache_key)
        if cached_agent_id and cached_agent_id in self._agents:
            return self._agents[cached_agent_id]

        for agent in self._agents.values():
            if agent["type"] != agent_type:
                continue
            if (
                required_capability
                and required_capability not in self._capabilities(agent)
            ):
                self._record_route_deferral(agent, "capability_mismatch")
                continue
            if not include_unhealthy and not self._is_routable(agent):
                self._record_route_deferral(agent, "handler_not_healthy")
                continue
            self._route_cache[cache_key] = agent["id"]
            return agent
        return None

    def delete(self, agent_id: str) -> bool:
        if agent_id not in self._agents:
            return False
        agent = self._agents.pop(agent_id)
        group = agent["type"].split(".")[0]
        if group in self._index and agent_id in self._index[group]:
            self._index[group].remove(agent_id)
        self._invalidate_route_cache("delete", agent["type"])
        return True

    def count(self) -> int:
        return len(self._agents)

    def audit_records(self) -> List[Dict[str, Any]]:
        return list(self._audit_records)

    def _initial_health(
        self,
        config: Dict[str, Any],
        timestamp: float,
    ) -> Dict[str, Any]:
        health_config = config.get("health", {})
        if isinstance(health_config, dict):
            healthy = bool(
                health_config.get("healthy", config.get("healthy", True))
            )
            reason = health_config.get("reason")
        else:
            healthy = bool(health_config)
            reason = None
        return {
            "healthy": healthy,
            "reason": reason,
            "updated_at": timestamp,
        }

    def _capabilities(self, agent: Dict[str, Any]) -> List[str]:
        capabilities = agent.get("config", {}).get("capabilities", [])
        return list(capabilities) if isinstance(capabilities, list) else []

    def _is_routable(self, agent: Dict[str, Any]) -> bool:
        return (
            agent.get("status") not in self.UNROUTABLE_STATUSES
            and agent.get("health", {}).get("healthy") is True
        )

    def _record_route_deferral(
        self,
        agent: Dict[str, Any],
        reason: str,
    ) -> None:
        self._audit_records.append({
            "action": "route_deferred",
            "reason": reason,
            "agent_type": agent["type"],
            "agent_id": agent["id"],
            "status": agent["status"],
            "healthy": agent.get("health", {}).get("healthy") is True,
        })

    def _invalidate_route_cache(self, action: str, agent_type: str) -> None:
        if self._route_cache:
            self._audit_records.append({
                "action": "route_cache_invalidated",
                "reason": action,
                "agent_type": agent_type,
            })
        self._route_cache.clear()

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
