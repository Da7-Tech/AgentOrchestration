import sys

import pytest

from src.cli.main import cli


def test_cli_rejects_unsupported_output_mode_before_command_logic(
    monkeypatch,
    capsys,
):
    monkeypatch.setattr(sys, "argv", ["ao", "status", "--output", "xml"])

    with pytest.raises(SystemExit) as exc_info:
        cli()

    captured = capsys.readouterr()
    assert exc_info.value.code == 2
    assert "invalid choice" in captured.err
    assert "xml" in captured.err
    assert "Checking agent status" not in captured.out


@pytest.mark.parametrize("mode", ["json", "yaml", "table", "text"])
def test_cli_accepts_supported_output_modes_after_subcommand(
    mode,
    monkeypatch,
    capsys,
):
    monkeypatch.setattr(sys, "argv", ["ao", "status", "--output", mode])

    cli()

    captured = capsys.readouterr()
    assert "Checking agent status..." in captured.out
    assert captured.err == ""
