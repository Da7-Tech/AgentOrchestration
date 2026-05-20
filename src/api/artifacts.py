"""Shared artifact ingestion service for API upload routes."""

from dataclasses import dataclass
import re
from typing import Dict, Optional, Tuple

from fastapi import HTTPException, Request


MAX_ARTIFACT_UPLOAD_BYTES = 10 * 1024 * 1024
_IDENTIFIER_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,127}$")


@dataclass(frozen=True)
class ArtifactRecord:
    artifact_id: str
    workspace_id: Optional[str]
    payload: bytes

    @property
    def size(self) -> int:
        return len(self.payload)


class ArtifactStore:
    def __init__(self):
        self._artifacts: Dict[Tuple[str, str], ArtifactRecord] = {}

    def put(self, record: ArtifactRecord) -> None:
        key = self._key(record.workspace_id, record.artifact_id)
        self._artifacts[key] = record

    def get(
        self,
        artifact_id: str,
        workspace_id: Optional[str] = None,
    ) -> Optional[ArtifactRecord]:
        return self._artifacts.get(self._key(workspace_id, artifact_id))

    def count(self) -> int:
        return len(self._artifacts)

    def clear(self) -> None:
        self._artifacts.clear()

    @staticmethod
    def _key(workspace_id: Optional[str], artifact_id: str) -> Tuple[str, str]:
        return (workspace_id or "global", artifact_id)


artifact_store = ArtifactStore()


def _validate_identifier(kind: str, value: str) -> None:
    if not value or not _IDENTIFIER_RE.fullmatch(value):
        raise HTTPException(status_code=422, detail=f"Invalid {kind}")


def _declared_content_length(request: Request) -> Optional[int]:
    header = request.headers.get("content-length")
    if header is None:
        return None

    try:
        declared = int(header)
    except ValueError as exc:
        raise HTTPException(
            status_code=400,
            detail="Malformed Content-Length",
        ) from exc

    if declared < 0:
        raise HTTPException(status_code=400, detail="Malformed Content-Length")
    if declared > MAX_ARTIFACT_UPLOAD_BYTES:
        raise HTTPException(
            status_code=413,
            detail="Artifact upload too large",
        )
    return declared


async def ingest_artifact_upload(
    request: Request,
    artifact_id: str,
    workspace_id: Optional[str] = None,
    store: ArtifactStore = artifact_store,
) -> Dict:
    _validate_identifier("artifact_id", artifact_id)
    if workspace_id is not None:
        _validate_identifier("workspace_id", workspace_id)

    _declared_content_length(request)

    chunks = []
    total = 0
    async for chunk in request.stream():
        if not chunk:
            continue
        total += len(chunk)
        if total > MAX_ARTIFACT_UPLOAD_BYTES:
            raise HTTPException(
                status_code=413,
                detail="Artifact upload too large",
            )
        chunks.append(chunk)

    if total == 0:
        raise HTTPException(
            status_code=400,
            detail="Artifact payload is required",
        )

    record = ArtifactRecord(
        artifact_id=artifact_id,
        workspace_id=workspace_id,
        payload=b"".join(chunks),
    )
    store.put(record)
    return {
        "artifact_id": artifact_id,
        "workspace_id": workspace_id,
        "size": record.size,
        "status": "stored",
    }
