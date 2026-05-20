"""Validation helpers for multi-architecture image manifests."""

import argparse
import json
import os
import re
import sys
from typing import (
    Any,
    Dict,
    Iterable,
    List,
    Mapping,
    Optional,
    Sequence,
    Tuple,
)


DEFAULT_REQUIRED_ARCHITECTURES: Tuple[str, ...] = (
    "linux/amd64",
    "linux/arm64",
)
_DIGEST_PATTERN = re.compile(r"^sha256:[0-9a-fA-F]{64}$")
_PASS_VALUES = {
    "pass",
    "passed",
    "success",
    "succeeded",
    "ok",
    "valid",
    "validated",
}


class MultiArchManifestError(ValueError):
    """Raised when manifest publication would include unvalidated digests."""

    def __init__(self, failures: Iterable[str]):
        self.failures = list(failures)
        super().__init__("; ".join(self.failures))


def normalize_architecture(value: str) -> str:
    """Return a stable linux architecture key for release validation."""
    if not isinstance(value, str):
        raise TypeError("architecture must be a string")

    normalized = value.strip().lower()
    aliases = {
        "amd64": "linux/amd64",
        "x86_64": "linux/amd64",
        "linux/x86_64": "linux/amd64",
        "arm64": "linux/arm64",
        "aarch64": "linux/arm64",
        "linux/aarch64": "linux/arm64",
    }
    return aliases.get(normalized, normalized)


def _status_value(record: Mapping[str, Any], *keys: str) -> Any:
    for key in keys:
        if key in record:
            value = record[key]
            if isinstance(value, Mapping):
                for nested_key in ("status", "conclusion", "result"):
                    if nested_key in value:
                        return value[nested_key]
            return value
    return None


def _is_passed(value: Any) -> bool:
    if isinstance(value, bool):
        return value
    if isinstance(value, str):
        return value.strip().lower() in _PASS_VALUES
    return False


def _extract_records(
    payload: Any,
) -> Tuple[List[Mapping[str, Any]], Optional[str], Optional[Sequence[str]]]:
    if isinstance(payload, list):
        return payload, None, None
    if isinstance(payload, Mapping):
        records = (
            payload.get("architectures")
            or payload.get("digests")
            or payload.get("records")
        )
        if isinstance(records, Mapping):
            records = [
                {"architecture": architecture, **record}
                if isinstance(record, Mapping)
                else {"architecture": architecture, "digest": record}
                for architecture, record in records.items()
            ]
        if not isinstance(records, list):
            raise MultiArchManifestError([
                "payload must include an architectures list",
            ])
        required = payload.get("required_architectures")
        image = payload.get("image")
        return records, image if isinstance(image, str) else None, required
    raise MultiArchManifestError(["payload must be a list or object"])


def validate_multiarch_manifest(
    records: Sequence[Mapping[str, Any]],
    required_architectures: Sequence[str] = DEFAULT_REQUIRED_ARCHITECTURES,
    image: Optional[str] = None,
) -> Dict[str, Any]:
    """Build a publishable manifest from per-architecture validation records.

    Every required architecture must have an explicit digest, passing tests,
    and a passing scan result. The returned manifest intentionally omits
    invalid records so release jobs can publish only known-good digests.
    """
    required = tuple(
        normalize_architecture(arch)
        for arch in required_architectures
    )
    required_set = set(required)
    failures: List[str] = []
    validated: Dict[str, Dict[str, Any]] = {}

    if not records:
        raise MultiArchManifestError([
            "no architecture validation records were provided",
        ])

    for index, record in enumerate(records, start=1):
        architecture_value = (
            record.get("architecture")
            or record.get("platform")
            or record.get("arch")
        )
        if not architecture_value:
            failures.append(f"record {index} is missing architecture")
            continue

        try:
            architecture = normalize_architecture(architecture_value)
        except TypeError:
            failures.append(f"record {index} has a non-string architecture")
            continue

        digest = record.get("digest")
        tests = _status_value(
            record,
            "tests",
            "test",
            "test_status",
            "tests_status",
        )
        scan = _status_value(
            record,
            "scan",
            "security_scan",
            "scan_status",
            "scanner_status",
        )

        if architecture in validated:
            failures.append(f"{architecture} has duplicate validation records")
            continue
        if architecture not in required_set:
            failures.append(
                f"{architecture} is not part of the required release set"
            )
            continue
        if not isinstance(digest, str) or not _DIGEST_PATTERN.match(digest):
            failures.append(f"{architecture} has an invalid sha256 digest")
            continue
        if tests is None:
            failures.append(f"{architecture} is missing test validation")
            continue
        if scan is None:
            failures.append(f"{architecture} is missing scan validation")
            continue
        if not _is_passed(tests):
            failures.append(f"{architecture} did not pass tests")
            continue
        if not _is_passed(scan):
            failures.append(f"{architecture} did not pass scan")
            continue

        validated[architecture] = {
            "architecture": architecture,
            "digest": digest,
            "tests": "passed",
            "scan": "passed",
            "validated": True,
        }

    for architecture in required:
        if architecture not in validated:
            failures.append(
                f"{architecture} is missing from validated release coverage"
            )

    if failures:
        raise MultiArchManifestError(failures)

    architectures = [validated[architecture] for architecture in required]
    manifest: Dict[str, Any] = {
        "required_architectures": list(required),
        "architectures": architectures,
        "digests": {
            item["architecture"]: item["digest"]
            for item in architectures
        },
        "release_ready": True,
    }
    if image:
        manifest["image"] = image
    return manifest


def format_release_summary(manifest: Mapping[str, Any]) -> str:
    """Create a GitHub release summary for validated architecture digests."""
    lines = [
        "### Multi-architecture image validation",
        "",
        "| Architecture | Digest | Tests | Scan |",
        "| --- | --- | --- | --- |",
    ]
    for item in manifest["architectures"]:
        lines.append(
            f"| {item['architecture']} | `{item['digest']}` | "
            f"{item['tests']} | {item['scan']} |"
        )
    return "\n".join(lines) + "\n"


def _failure_summary(failures: Sequence[str]) -> str:
    lines = ["### Multi-architecture image validation failed", ""]
    lines.extend(f"- {failure}" for failure in failures)
    return "\n".join(lines) + "\n"


def _load_json(path: str) -> Any:
    with open(path, "r", encoding="utf-8") as handle:
        return json.load(handle)


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(
        description=(
            "Validate per-architecture image digests before manifest "
            "publication."
        )
    )
    parser.add_argument("input", help="Path to JSON validation records")
    parser.add_argument(
        "--required-architecture",
        action="append",
        dest="required_architectures",
        help="Required architecture, for example linux/amd64",
    )
    parser.add_argument(
        "--summary-file",
        default=os.environ.get("GITHUB_STEP_SUMMARY"),
    )
    parser.add_argument(
        "--output",
        help="Optional path for the validated digest manifest",
    )
    args = parser.parse_args(argv)

    try:
        payload = _load_json(args.input)
        records, image, payload_required = _extract_records(payload)
        required = (
            args.required_architectures
            or payload_required
            or DEFAULT_REQUIRED_ARCHITECTURES
        )
        manifest = validate_multiarch_manifest(records, required, image=image)
    except MultiArchManifestError as error:
        print(
            "Multi-architecture manifest validation failed:",
            file=sys.stderr,
        )
        for failure in error.failures:
            print(f"- {failure}", file=sys.stderr)
        if args.summary_file:
            with open(args.summary_file, "a", encoding="utf-8") as handle:
                handle.write(_failure_summary(error.failures))
        return 1

    output = json.dumps(manifest, indent=2, sort_keys=True)
    if args.output:
        with open(args.output, "w", encoding="utf-8") as handle:
            handle.write(output + "\n")
    else:
        print(output)

    if args.summary_file:
        with open(args.summary_file, "a", encoding="utf-8") as handle:
            handle.write(format_release_summary(manifest))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
