#!/usr/bin/env python3
"""Validate that GitHub Actions workflow refs use immutable commits."""

from dataclasses import dataclass
from pathlib import Path
import re
import sys
from typing import Iterable, List


FULL_COMMIT_SHA = re.compile(r"^[0-9a-f]{40}$")
USES_LINE = re.compile(r"^\s*(?:-\s*)?uses:\s*(?P<value>.+?)\s*$")


@dataclass(frozen=True)
class ActionRefViolation:
    path: Path
    line_number: int
    reference: str
    reason: str


def _workflow_files(root: Path) -> List[Path]:
    if root.is_file():
        return [root]
    return sorted(
        path
        for pattern in ("*.yml", "*.yaml")
        for path in root.rglob(pattern)
        if path.is_file()
    )


def _strip_yaml_scalar(value: str) -> str:
    value = value.split("#", 1)[0].strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
        return value[1:-1].strip()
    return value


def _is_external_action(reference: str) -> bool:
    return not (
        reference.startswith("./")
        or reference.startswith("../")
        or reference.startswith("docker://")
    )


def scan_action_refs(paths: Iterable[Path]) -> List[ActionRefViolation]:
    violations: List[ActionRefViolation] = []
    for path in paths:
        for line_number, line in enumerate(path.read_text().splitlines(), 1):
            match = USES_LINE.match(line)
            if not match:
                continue

            reference = _strip_yaml_scalar(match.group("value"))
            if not reference or not _is_external_action(reference):
                continue

            if "@" not in reference:
                violations.append(
                    ActionRefViolation(
                        path,
                        line_number,
                        reference,
                        "missing immutable commit ref",
                    )
                )
                continue

            ref = reference.rsplit("@", 1)[1]
            if not FULL_COMMIT_SHA.fullmatch(ref):
                violations.append(
                    ActionRefViolation(
                        path,
                        line_number,
                        reference,
                        "ref is not a full 40-character commit SHA",
                    )
                )
    return violations


def main(argv: List[str]) -> int:
    roots = [Path(arg) for arg in argv] or [Path(".github/workflows")]
    files = [
        workflow_file
        for root in roots
        for workflow_file in _workflow_files(root)
    ]
    violations = scan_action_refs(files)
    if not violations:
        print("All external GitHub Actions references are pinned.")
        return 0

    print("Mutable GitHub Actions references found:", file=sys.stderr)
    for violation in violations:
        print(
            f"{violation.path}:{violation.line_number}: "
            f"{violation.reference} ({violation.reason})",
            file=sys.stderr,
        )
    return 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
