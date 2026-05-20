"""Workspace-scoped artifact download service."""

import re
from dataclasses import dataclass
from typing import Dict, Optional, Tuple


class ArtifactAccessError(ValueError):
    """Raised when artifact download input is invalid or unauthorized."""


class ArtifactNotFoundError(LookupError):
    """Raised when an artifact is not visible to the caller."""


@dataclass(frozen=True)
class ArtifactRecord:
    artifact_id: str
    workspace_id: str
    filename: str
    content: bytes
    content_type: str = "application/octet-stream"


class ArtifactStore:
    def __init__(self):
        self._artifacts: Dict[Tuple[str, str], ArtifactRecord] = {}

    def add(self, artifact: ArtifactRecord) -> None:
        key = (artifact.workspace_id, artifact.artifact_id)
        self._artifacts[key] = artifact

    def get_for_workspace(
        self,
        workspace_id: str,
        artifact_id: str,
    ) -> Optional[ArtifactRecord]:
        return self._artifacts.get((workspace_id, artifact_id))

    def clear(self) -> None:
        self._artifacts.clear()


class ArtifactDownloadService:
    _SAFE_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")
    _READ_ROLES = {"reader", "writer", "admin"}

    def __init__(self, store: ArtifactStore):
        self.store = store

    def download(
        self,
        artifact_id: str,
        workspace_id: str,
        role: str,
    ) -> ArtifactRecord:
        artifact_id = self._validate_identifier(artifact_id, "artifact_id")
        workspace_id = self._validate_identifier(workspace_id, "workspace_id")
        role = (role or "").strip().lower()

        if role not in self._READ_ROLES:
            raise ArtifactAccessError(
                "role is not allowed to download artifacts"
            )

        artifact = self.store.get_for_workspace(workspace_id, artifact_id)
        if artifact is None:
            raise ArtifactNotFoundError("artifact not found")
        return artifact

    @classmethod
    def _validate_identifier(cls, value: str, field: str) -> str:
        value = (value or "").strip()
        if not cls._SAFE_ID.fullmatch(value):
            raise ArtifactAccessError(f"{field} is malformed")
        return value
