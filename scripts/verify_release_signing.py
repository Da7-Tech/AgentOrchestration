"""Validate release signing manifests before publishing summaries."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional


class ReleaseSigningError(ValueError):
    """Raised when a release signing manifest is incomplete."""


def _missing(value: Any) -> bool:
    return value is None or value == "" or value is False


def _artifacts(manifest: Dict[str, Any]) -> List[Dict[str, Any]]:
    artifacts = manifest.get("artifacts")
    if not isinstance(artifacts, list) or not artifacts:
        message = "manifest must include at least one artifact"
        raise ReleaseSigningError(message)
    for artifact in artifacts:
        if not isinstance(artifact, dict):
            raise ReleaseSigningError("artifact entries must be objects")
    return artifacts


def validate_manifest(
    manifest: Dict[str, Any],
    base_path: Optional[Path] = None,
) -> None:
    """Fail if any release artifact is not fully signed."""
    partial: List[str] = []
    for artifact in _artifacts(manifest):
        name = str(artifact.get("name") or "<unnamed>")
        required_fields: Iterable[str] = ("digest", "signature")
        missing_fields = [
            field
            for field in required_fields
            if _missing(artifact.get(field))
        ]
        if artifact.get("signed") is not True:
            missing_fields.append("signed")
        signature = artifact.get("signature")
        signature_missing = (
            base_path is not None
            and signature
            and not (base_path / signature).is_file()
        )
        if signature_missing:
            missing_fields.append("signature file")
        if missing_fields:
            partial.append(f"{name}: missing {', '.join(missing_fields)}")

    if partial:
        raise ReleaseSigningError(
            "partial release signing state: " + "; ".join(partial)
        )


def load_manifest(path: Path) -> Dict[str, Any]:
    try:
        with path.open(encoding="utf-8") as handle:
            manifest = json.load(handle)
    except FileNotFoundError as exc:
        raise ReleaseSigningError(f"manifest not found: {path}") from exc
    except json.JSONDecodeError as exc:
        message = f"invalid signing manifest JSON: {path}: {exc.msg}"
        raise ReleaseSigningError(message) from exc

    if not isinstance(manifest, dict):
        raise ReleaseSigningError("manifest root must be an object")
    return manifest


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("manifest", type=Path)
    args = parser.parse_args()

    try:
        validate_manifest(
            load_manifest(args.manifest),
            base_path=args.manifest.parent,
        )
    except ReleaseSigningError as exc:
        print(f"release signing verification failed: {exc}")
        return 1

    print("release signing verification passed")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
