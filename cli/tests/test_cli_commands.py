"""Tests for CLI top-level commands and help."""

from typer.testing import CliRunner

from db_analyzer_cli.main import app

runner = CliRunner()


def test_cli_help():
    """Verify db-analyzer top level help shows all commands."""
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    assert "init" in result.output
    assert "start" in result.output
    assert "analyze" in result.output
    assert "status" in result.output
    assert "report" in result.output


def test_cli_stub_commands():
    """Verify stub commands inform user of upcoming implementation."""
    for cmd in ["status", "report"]:
        res = runner.invoke(app, [cmd])
        assert res.exit_code == 0
        assert "Phase 3" in res.output
