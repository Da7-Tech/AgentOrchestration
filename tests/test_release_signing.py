import json
import subprocess
import sys
from pathlib import Path

import pytest
import yaml

from scripts.verify_release_signing import (
    ReleaseSigningError,
    validate_manifest,
)


WORKFLOW = Path(".github/workflows/release.yml")
VERIFIER = Path("scripts/verify_release_signing.py")


def load_workflow():
    with WORKFLOW.open(encoding="utf-8") as handle:
        return yaml.safe_load(handle)


def test_release_signing_uses_tag_specific_concurrency_group():
    workflow = load_workflow()
    job = workflow["jobs"]["sign-release-artifacts"]

    assert job["concurrency"]["group"] == (
        "release-signing-${{ inputs.tag || github.ref_name }}"
    )


def test_release_signing_never_cancels_in_progress_tags():
    workflow = load_workflow()
    job = workflow["jobs"]["sign-release-artifacts"]

    assert job["concurrency"]["cancel-in-progress"] is False


def test_release_signing_summary_check_is_wired_to_verifier():
    workflow = load_workflow()
    steps = workflow["jobs"]["sign-release-artifacts"]["steps"]
    verifier_steps = [
        step for step in steps
        if "python scripts/verify_release_signing.py" in step.get("run", "")
    ]

    assert verifier_steps


def test_release_workflow_builds_manifest_before_verification():
    workflow = load_workflow()
    steps = workflow["jobs"]["sign-release-artifacts"]["steps"]
    step_names = [step.get("name") for step in steps]

    assert "Sign release artifacts" in step_names
    assert "Verify release signing manifest" in step_names
    assert step_names.index("Sign release artifacts") < step_names.index(
        "Verify release signing manifest"
    )


def test_release_workflow_cleans_partial_state_on_cancel_or_failure():
    workflow = load_workflow()
    steps = workflow["jobs"]["sign-release-artifacts"]["steps"]
    cleanup_steps = [
        step for step in steps
        if step.get("name") == "Cleanup partial signing state"
    ]

    assert cleanup_steps
    cleanup = cleanup_steps[0]
    assert cleanup["if"] == "${{ always() && (cancelled() || failure()) }}"
    assert "dist/release/*.sig" in cleanup["run"]
    assert "signing-manifest.json" in cleanup["run"]


def test_release_cleanup_runs_after_manifest_verification():
    workflow = load_workflow()
    steps = workflow["jobs"]["sign-release-artifacts"]["steps"]
    step_names = [step.get("name") for step in steps]

    verify_index = step_names.index("Verify release signing manifest")
    cleanup_index = step_names.index("Cleanup partial signing state")

    assert verify_index < cleanup_index


def test_partial_signing_manifest_fails():
    error = "partial release signing state"
    with pytest.raises(ReleaseSigningError, match=error):
        validate_manifest({
            "artifacts": [
                {
                    "name": "agent-orchestrator.tar.gz",
                    "digest": "sha256:abc123",
                    "signature": "",
                    "signed": False,
                }
            ]
        })


def test_complete_signing_manifest_passes():
    validate_manifest({
        "artifacts": [
            {
                "name": "agent-orchestrator.tar.gz",
                "digest": "sha256:abc123",
                "signature": "agent-orchestrator.tar.gz.sig",
                "signed": True,
            }
        ]
    })


def test_verifier_exits_nonzero_for_partial_manifest(tmp_path):
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps({
            "artifacts": [
                {
                    "name": "agent-orchestrator.tar.gz",
                    "digest": "sha256:abc123",
                    "signed": True,
                }
            ]
        }),
        encoding="utf-8",
    )

    result = subprocess.run(
        [sys.executable, str(VERIFIER), str(manifest)],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 1
    assert "partial release signing state" in result.stdout


def test_verifier_exits_zero_for_complete_manifest(tmp_path):
    signature = tmp_path / "agent-orchestrator.tar.gz.sig"
    signature.write_text(
        "sha256:abc123  agent-orchestrator.tar.gz\n",
        encoding="utf-8",
    )
    manifest = tmp_path / "manifest.json"
    manifest.write_text(
        json.dumps({
            "artifacts": [
                {
                    "name": "agent-orchestrator.tar.gz",
                    "digest": "sha256:abc123",
                    "signature": signature.name,
                    "signed": True,
                }
            ]
        }),
        encoding="utf-8",
    )

    result = subprocess.run(
        [sys.executable, str(VERIFIER), str(manifest)],
        check=False,
        capture_output=True,
        text=True,
    )

    assert result.returncode == 0
    assert "release signing verification passed" in result.stdout
