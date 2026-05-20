"""Local artifact download cache with digest validation."""

import hashlib
import json
import os
from dataclasses import dataclass
from pathlib import Path
from tempfile import NamedTemporaryFile
from typing import Callable, Optional, Tuple, Union


class ArtifactCacheError(ValueError):
    """Raised when an artifact cache entry cannot be trusted."""


@dataclass(frozen=True)
class CachedArtifact:
    path: Path
    digest: str
    size: int
    cache_hit: bool


Downloader = Callable[[Path], None]


class ArtifactDownloadCache:
    def __init__(self, root: Union[str, Path]):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def get_or_download(
        self,
        artifact_id: str,
        expected_digest: str,
        downloader: Downloader,
    ) -> CachedArtifact:
        digest = _normalize_sha256(expected_digest)
        artifact_path, metadata_path = self._paths_for(artifact_id)

        if self._is_valid_cache_hit(artifact_path, metadata_path, digest):
            return CachedArtifact(
                path=artifact_path,
                digest=digest,
                size=artifact_path.stat().st_size,
                cache_hit=True,
            )

        self._evict(artifact_path, metadata_path)
        self._download_atomically(
            artifact_path,
            metadata_path,
            digest,
            downloader,
        )
        return CachedArtifact(
            path=artifact_path,
            digest=digest,
            size=artifact_path.stat().st_size,
            cache_hit=False,
        )

    def _paths_for(self, artifact_id: str) -> Tuple[Path, Path]:
        if not artifact_id:
            raise ArtifactCacheError("artifact id is required")
        cache_key = hashlib.sha256(artifact_id.encode("utf-8")).hexdigest()
        return (
            self.root / f"{cache_key}.artifact",
            self.root / f"{cache_key}.json",
        )

    def _is_valid_cache_hit(
        self,
        artifact_path: Path,
        metadata_path: Path,
        expected_digest: str,
    ) -> bool:
        metadata = self._read_metadata(metadata_path)
        if metadata is None or not artifact_path.exists():
            return False
        if metadata.get("algorithm") != "sha256":
            return False
        if metadata.get("digest") != expected_digest:
            return False

        try:
            expected_size = metadata.get("size")
            actual_size = artifact_path.stat().st_size
        except OSError:
            return False
        if expected_size != actual_size:
            return False

        try:
            return _sha256_file(artifact_path) == expected_digest
        except OSError:
            return False

    def _download_atomically(
        self,
        artifact_path: Path,
        metadata_path: Path,
        expected_digest: str,
        downloader: Downloader,
    ) -> None:
        tmp_path = _new_temp_path(self.root, ".artifact.tmp.")
        try:
            downloader(tmp_path)
            if not tmp_path.exists():
                raise ArtifactCacheError("downloader did not create artifact")

            actual_digest = _sha256_file(tmp_path)
            if actual_digest != expected_digest:
                raise ArtifactCacheError(
                    "downloaded artifact digest mismatch: "
                    f"expected sha256:{expected_digest}, "
                    f"got sha256:{actual_digest}"
                )

            size = tmp_path.stat().st_size
            os.replace(tmp_path, artifact_path)
            self._write_metadata(metadata_path, expected_digest, size)
        except Exception:
            tmp_path.unlink(missing_ok=True)
            self._evict(artifact_path, metadata_path)
            raise

    def _read_metadata(self, metadata_path: Path) -> Optional[dict]:
        try:
            metadata = json.loads(metadata_path.read_text(encoding="utf-8"))
        except (FileNotFoundError, OSError, json.JSONDecodeError):
            return None
        if not isinstance(metadata, dict):
            return None
        return metadata

    def _write_metadata(
        self,
        metadata_path: Path,
        digest: str,
        size: int,
    ) -> None:
        tmp_path = _new_temp_path(self.root, ".metadata.tmp.")
        payload = {
            "algorithm": "sha256",
            "digest": digest,
            "size": size,
        }
        try:
            tmp_path.write_text(
                json.dumps(payload, sort_keys=True),
                encoding="utf-8",
            )
            os.replace(tmp_path, metadata_path)
        finally:
            tmp_path.unlink(missing_ok=True)

    @staticmethod
    def _evict(artifact_path: Path, metadata_path: Path) -> None:
        artifact_path.unlink(missing_ok=True)
        metadata_path.unlink(missing_ok=True)


def _new_temp_path(root: Path, prefix: str) -> Path:
    with NamedTemporaryFile(dir=root, prefix=prefix, delete=False) as tmp:
        return Path(tmp.name)


def _normalize_sha256(digest: str) -> str:
    value = digest.strip().lower()
    if value.startswith("sha256:"):
        value = value[len("sha256:"):]
    if len(value) != 64:
        raise ArtifactCacheError("expected sha256 digest")
    if any(char not in "0123456789abcdef" for char in value):
        raise ArtifactCacheError("expected sha256 digest")
    return value


def _sha256_file(path: Path) -> str:
    hasher = hashlib.sha256()
    with path.open("rb") as artifact:
        for chunk in iter(lambda: artifact.read(1024 * 1024), b""):
            hasher.update(chunk)
    return hasher.hexdigest()
