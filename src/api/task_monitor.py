"""Task monitor access that revalidates credentials on every poll."""

from typing import Any, Dict, Optional

from src.api.auth import CredentialStore


TASK_MONITOR_SCOPE = "task_monitor:read"
TASK_MONITOR_ROLES = {"viewer", "operator", "admin"}


class TaskMonitor:
    def __init__(self, credentials: CredentialStore):
        self.credentials = credentials
        self._tasks: Dict[tuple, Dict[str, Any]] = {}
        self._protected_reads = 0

    def register_task(
        self,
        workspace_id: str,
        task_id: str,
        state: str,
        payload: Optional[Dict[str, Any]] = None,
    ) -> None:
        self._tasks[(workspace_id, task_id)] = {
            "workspace_id": workspace_id,
            "task_id": task_id,
            "state": state,
            "payload": dict(payload or {}),
        }

    def poll(
        self,
        workspace_id: str,
        task_id: str,
        headers: Optional[Dict[str, str]] = None,
        cookies: Optional[Dict[str, str]] = None,
        now: Optional[float] = None,
    ) -> Dict[str, Any]:
        principal = self.credentials.revalidate(
            headers,
            cookies,
            workspace_id,
            TASK_MONITOR_SCOPE,
            TASK_MONITOR_ROLES,
            now=now,
        )

        self._protected_reads += 1
        task = self._tasks.get((workspace_id, task_id))
        if not task:
            return {"status": "not_found", "task_id": task_id}
        return {
            "status": "ok",
            "principal_id": principal.principal_id,
            "workspace_id": workspace_id,
            "task_id": task_id,
            "state": task["state"],
            "payload": dict(task["payload"]),
        }

    def protected_read_count(self) -> int:
        return self._protected_reads
