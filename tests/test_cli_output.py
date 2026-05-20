import pytest

from src.cli.main import cli


def test_missing_command_writes_help_to_stderr(capsys):
    exit_code = cli([])

    captured = capsys.readouterr()

    assert exit_code == 1
    assert captured.out == ""
    assert "Available commands" in captured.err
    assert "error: command is required" in captured.err


def test_successful_command_writes_data_to_stdout(capsys):
    exit_code = cli(["status"])

    captured = capsys.readouterr()

    assert exit_code == 0
    assert captured.out == "Checking agent status...\n"
    assert captured.err == ""


def test_argparse_validation_error_stays_on_stderr(capsys):
    with pytest.raises(SystemExit) as exc_info:
        cli(["logs", "agent-1", "--tail", "not-a-number"])

    captured = capsys.readouterr()

    assert exc_info.value.code == 2
    assert captured.out == ""
    assert "invalid int value" in captured.err


def test_deploy_missing_manifest_validation_stays_on_stderr(capsys, tmp_path):
    missing_manifest = tmp_path / "missing-agent.json"

    exit_code = cli(["deploy", str(missing_manifest)])

    captured = capsys.readouterr()

    assert exit_code == 1
    assert captured.out == ""
    assert str(missing_manifest) in captured.err
    assert "manifest not found" in captured.err
