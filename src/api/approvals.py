"""Human approval service with run-state guardrails."""

import re
from dataclasses import dataclass, field
from typing import Dict, Optional


class ApprovalAccessError(ValueError):
    """Raised when approval input or caller permissions are invalid."""


class ApprovalNotFoundError(LookupError):
    """Raised when the requested run or step is not visible."""


class ApprovalConflictError(RuntimeError):
    """Raised when the run or step state cannot be approved."""


@dataclass
class HumanStep:
    step_id: str
    step_type: str = "human"
    state: str = "pending"
    approved_by: Optional[str] = None


@dataclass
class RunRecord:
    run_id: str
    workspace_id: str
    state: str
    steps: Dict[str, HumanStep] = field(default_factory=dict)


class ApprovalStore:
    def __init__(self):
        self._runs: Dict[tuple, RunRecord] = {}

    def add(self, run: RunRecord) -> None:
        self._runs[(run.workspace_id, run.run_id)] = run

    def get_for_workspace(
        self,
        workspace_id: str,
        run_id: str,
    ) -> Optional[RunRecord]:
        return self._runs.get((workspace_id, run_id))

    def clear(self) -> None:
        self._runs.clear()


class ApprovalService:
    _SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
    _APPROVER_ROLES = {"operator", "admin"}
    _APPROVABLE_RUN_STATE = "waiting_for_human"

    def __init__(self, store: ApprovalStore):
        self.store = store

    def approve(
        self,
        run_id: str,
        step_id: str,
        workspace_id: str,
        role: str,
        actor: str,
    ) -> HumanStep:
        run_id = self._validate_identifier(run_id, "run_id")
        step_id = self._validate_identifier(step_id, "step_id")
        workspace_id = self._validate_identifier(workspace_id, "workspace_id")
        role = (role or "").strip().lower()
        actor = self._validate_identifier(actor or "operator", "actor")

        if role not in self._APPROVER_ROLES:
            raise ApprovalAccessError("role cannot approve human steps")

        run = self.store.get_for_workspace(workspace_id, run_id)
        if run is None:
            raise ApprovalNotFoundError("run not found")
        if run.state != self._APPROVABLE_RUN_STATE:
            raise ApprovalConflictError("run is not waiting for approval")

        step = run.steps.get(step_id)
        if step is None or step.step_type != "human":
            raise ApprovalNotFoundError("human step not found")
        if step.state != "pending":
            raise ApprovalConflictError("human step is not pending")

        step.state = "approved"
        step.approved_by = actor
        return step

    @classmethod
    def _validate_identifier(cls, value: str, field: str) -> str:
        value = (value or "").strip()
        if not cls._SAFE_ID.fullmatch(value):
            raise ApprovalAccessError(f"{field} is malformed")
        return value
