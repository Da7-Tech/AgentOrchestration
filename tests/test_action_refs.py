import importlib.util
from pathlib import Path


SCRIPT_PATH = (
    Path(__file__).resolve().parents[1]
    / "scripts"
    / "validate_action_refs.py"
)
SPEC = importlib.util.spec_from_file_location(
    "validate_action_refs",
    SCRIPT_PATH,
)
validate_action_refs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(validate_action_refs)


def test_scan_action_refs_rejects_mutable_external_action(tmp_path):
    workflow = tmp_path / "ci.yml"
    workflow.write_text(
        "steps:\n"
        "  - uses: actions/checkout@v4\n"
        "  - uses: ./local-action\n"
    )

    violations = validate_action_refs.scan_action_refs([workflow])

    assert len(violations) == 1
    assert violations[0].reference == "actions/checkout@v4"


def test_scan_action_refs_accepts_full_commit_sha(tmp_path):
    workflow = tmp_path / "ci.yml"
    workflow.write_text(
        "steps:\n"
        "  - uses: actions/checkout@34e114876b0b11c390a56381ad16ebd13914f8d5\n"
    )

    assert validate_action_refs.scan_action_refs([workflow]) == []
