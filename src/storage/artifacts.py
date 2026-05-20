"""Artifact backup restore validation."""

import gzip
import hashlib
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable, List, Mapping, Optional


Downloader = Callable[[Mapping[str, Any]], bytes]


@dataclass(frozen=True)
class ArtifactRestoreFailure:
    artifact_id: str
    reason: str


@dataclass(frozen=True)
class BackupValidationResult:
    passed: bool
    sampled: int
    restored: int
    failures: List[ArtifactRestoreFailure] = field(default_factory=list)


def sha256_digest(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _artifact_id(record: Mapping[str, Any], index: int) -> str:
    value = record.get("artifact_id") or record.get("id") or record.get("key")
    if isinstance(value, str) and value:
        return value
    return f"artifact-{index}"


def _compressed_payload(
    record: Mapping[str, Any],
    downloader: Optional[Downloader],
) -> bytes:
    payload = record.get("compressed_payload")
    if payload is None:
        payload = record.get("compressed_data")
    if payload is None:
        payload = record.get("payload")
    if payload is None and downloader:
        payload = downloader(record)
    if not isinstance(payload, bytes):
        raise ValueError("compressed payload is missing")
    return payload


def _restore(
    record: Mapping[str, Any],
    downloader: Optional[Downloader],
) -> bytes:
    compression = str(record.get("compression", "gzip")).lower()
    payload = _compressed_payload(record, downloader)
    if compression not in {"gzip", "gz"}:
        raise ValueError("unsupported compression")
    return gzip.decompress(payload)


def validate_compressed_artifact_backups(
    records: Iterable[Mapping[str, Any]],
    downloader: Optional[Downloader] = None,
    sample_size: Optional[int] = None,
) -> BackupValidationResult:
    """Sample compressed artifacts and compare restored metadata digests."""
    sampled_records = list(records)
    if sample_size is not None:
        sampled_records = sampled_records[:sample_size]

    failures: List[ArtifactRestoreFailure] = []
    restored_count = 0

    for index, record in enumerate(sampled_records, start=1):
        artifact_id = _artifact_id(record, index)
        expected_digest = record.get("digest") or record.get("sha256")
        try:
            restored = _restore(record, downloader)
        except Exception:
            failures.append(
                ArtifactRestoreFailure(artifact_id, "restore_failed")
            )
            continue

        restored_count += 1
        if not isinstance(expected_digest, str):
            failures.append(
                ArtifactRestoreFailure(artifact_id, "missing_digest")
            )
            continue
        if sha256_digest(restored) != expected_digest:
            failures.append(
                ArtifactRestoreFailure(artifact_id, "digest_mismatch")
            )

    return BackupValidationResult(
        passed=not failures,
        sampled=len(sampled_records),
        restored=restored_count,
        failures=failures,
    )
