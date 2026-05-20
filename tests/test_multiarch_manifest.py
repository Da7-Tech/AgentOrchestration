import json

import pytest

from src.common.multiarch_manifest import (
    MultiArchManifestError,
    format_release_summary,
    main,
    validate_multiarch_manifest,
)


VALID_AMD64 = "sha256:" + ("a" * 64)
VALID_ARM64 = "sha256:" + ("b" * 64)


def valid_records():
    return [
        {
            "architecture": "amd64",
            "digest": VALID_AMD64,
            "tests": "passed",
            "scan": "success",
        },
        {
            "architecture": "linux/arm64",
            "digest": VALID_ARM64,
            "test_status": True,
            "scan_status": {"conclusion": "passed"},
        },
    ]


def test_builds_manifest_with_only_validated_architecture_digests():
    manifest = validate_multiarch_manifest(
        valid_records(),
        image="ghcr.io/acme/agent",
    )

    assert manifest["release_ready"] is True
    assert manifest["image"] == "ghcr.io/acme/agent"
    assert manifest["digests"] == {
        "linux/amd64": VALID_AMD64,
        "linux/arm64": VALID_ARM64,
    }
    assert [item["validated"] for item in manifest["architectures"]] == [
        True,
        True,
    ]


def test_missing_scan_result_fails_manifest_publication():
    records = valid_records()
    records[1].pop("scan_status")

    with pytest.raises(MultiArchManifestError) as error:
        validate_multiarch_manifest(records)

    assert "linux/arm64 is missing scan validation" in error.value.failures
    assert (
        "linux/arm64 is missing from validated release coverage"
        in error.value.failures
    )


def test_missing_required_architecture_fails_release():
    with pytest.raises(MultiArchManifestError) as error:
        validate_multiarch_manifest(valid_records()[:1])

    assert (
        "linux/arm64 is missing from validated release coverage"
        in error.value.failures
    )


def test_failed_tests_are_not_allowed_into_manifest():
    records = valid_records()
    records[0]["tests"] = "failed"

    with pytest.raises(MultiArchManifestError) as error:
        validate_multiarch_manifest(records)

    assert "linux/amd64 did not pass tests" in error.value.failures


def test_release_summary_lists_each_architecture_digest_and_status():
    manifest = validate_multiarch_manifest(valid_records())
    summary = format_release_summary(manifest)

    assert (
        "| linux/amd64 | `" + VALID_AMD64 + "` | passed | passed |"
        in summary
    )
    assert (
        "| linux/arm64 | `" + VALID_ARM64 + "` | passed | passed |"
        in summary
    )


def test_cli_writes_validated_manifest_and_summary(tmp_path):
    input_file = tmp_path / "validation.json"
    output_file = tmp_path / "manifest.json"
    summary_file = tmp_path / "summary.md"
    input_file.write_text(
        json.dumps({
            "image": "ghcr.io/acme/agent",
            "architectures": valid_records(),
        }),
        encoding="utf-8",
    )

    result = main(
        [
            str(input_file),
            "--output",
            str(output_file),
            "--summary-file",
            str(summary_file),
        ]
    )

    assert result == 0
    manifest = json.loads(output_file.read_text(encoding="utf-8"))
    assert manifest["release_ready"] is True
    assert "linux/amd64" in summary_file.read_text(encoding="utf-8")
