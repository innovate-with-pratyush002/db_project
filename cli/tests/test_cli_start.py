"""Unit tests for db-analyzer start and analyze commands."""

import json
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest
from typer.testing import CliRunner

from db_analyzer_cli.main import app

runner = CliRunner()

VALID_CONFIG_YAML = """target_database:
  host: "db.production.internal"
  port: 5432
  database: "app_production"
  username: "readonly_analyzer"
  password: "SuperSecretPassword123!"

project:
  name: "test-service"
"""

PLACEHOLDER_CONFIG_YAML = """target_database:
  host: "REPLACE_WITH_YOUR_DB_HOST"
  port: 5432
  database: "REPLACE_WITH_DB_NAME"
  username: "REPLACE_WITH_READONLY_USER"
  password: "REPLACE_WITH_PASSWORD"

project:
  name: "test-service"
"""


@pytest.fixture
def initialized_project(tmp_path):
    """Set up a project directory with valid config.yaml and .credentials."""
    project_dir = tmp_path / "my_project"
    project_dir.mkdir()
    analyzer_dir = project_dir / ".db-analyzer"
    analyzer_dir.mkdir()

    (analyzer_dir / "config.yaml").write_text(VALID_CONFIG_YAML, encoding="utf-8")
    (analyzer_dir / ".credentials").write_text(
        json.dumps({
            "project_id": "proj_123456",
            "api_key": "dba_proj_123456_supersecretkey",
        }),
        encoding="utf-8",
    )
    return project_dir


def test_start_successful_run(initialized_project):
    """Verify successful run syncs DB config, triggers analysis, and prints summary block with backend dashboard URL."""
    mock_analysis_data = {
        "analysis_run_id": "run_987",
        "status": "COMPLETED",
        "total_queries_analyzed": 137,
        "findings_summary": {
            "HIGH": 2,
            "MEDIUM": 7,
            "LOW": 5,
            "HEALTHY": 123,
        },
        "dashboard_url": "https://app.dbanalyzer.io/reports/rep_xyz?token=signed_jwt_token_123",
    }

    with patch("db_analyzer_cli.commands.analyze.update_target_database") as mock_update, \
         patch("db_analyzer_cli.commands.analyze.trigger_and_await_analysis") as mock_trigger:
        mock_update.return_value = {"status": "ok"}
        mock_trigger.return_value = mock_analysis_data

        result = runner.invoke(app, ["start", "--dir", str(initialized_project)])
        assert result.exit_code == 0

        # Verify DB config was sent
        mock_update.assert_called_once_with(
            "proj_123456",
            "dba_proj_123456_supersecretkey",
            {
                "host": "db.production.internal",
                "port": 5432,
                "database": "app_production",
                "user": "readonly_analyzer",
                "password": "SuperSecretPassword123!",
            },
        )

        # Verify analysis was triggered
        mock_trigger.assert_called_once_with("proj_123456", "dba_proj_123456_supersecretkey")

        # Verify summary block output format
        output = result.output
        assert "========================================" in output
        assert "Database Performance Analysis" in output
        assert "Queries Analyzed: 137" in output
        assert "HIGH      2" in output
        assert "MEDIUM    7" in output
        assert "LOW       5" in output
        assert "HEALTHY   123" in output
        assert "----------------------------------------" in output
        assert "Analysis completed." in output
        assert "View detailed report:" in output
        assert "https://app.dbanalyzer.io/reports/rep_xyz?token=signed_jwt_token_123" in output

        # Verify raw API key is never printed
        assert "dba_proj_123456_supersecretkey" not in output
        assert "Traceback" not in output


def test_analyze_command_alias(initialized_project):
    """Verify db-analyzer analyze behaves identically to db-analyzer start."""
    mock_analysis_data = {
        "status": "COMPLETED",
        "total_queries_analyzed": 50,
        "findings_summary": {"HIGH": 0, "MEDIUM": 1, "LOW": 2, "HEALTHY": 47},
        "dashboard_url": "https://app.dbanalyzer.io/reports/run_abc",
    }

    with patch("db_analyzer_cli.commands.analyze.update_target_database") as mock_update, \
         patch("db_analyzer_cli.commands.analyze.trigger_and_await_analysis") as mock_trigger:
        mock_update.return_value = {"status": "ok"}
        mock_trigger.return_value = mock_analysis_data

        result = runner.invoke(app, ["analyze", "--dir", str(initialized_project)])
        assert result.exit_code == 0
        assert "Queries Analyzed: 50" in result.output
        assert "https://app.dbanalyzer.io/reports/run_abc" in result.output


def test_start_placeholder_config_rejection(tmp_path):
    """Verify start command stops with error if config contains REPLACE_WITH_ placeholders."""
    project_dir = tmp_path / "placeholder_proj"
    project_dir.mkdir()
    analyzer_dir = project_dir / ".db-analyzer"
    analyzer_dir.mkdir()

    (analyzer_dir / "config.yaml").write_text(PLACEHOLDER_CONFIG_YAML, encoding="utf-8")
    (analyzer_dir / ".credentials").write_text(
        json.dumps({"project_id": "proj_1", "api_key": "dba_key_1"}),
        encoding="utf-8",
    )

    with patch("db_analyzer_cli.commands.analyze.update_target_database") as mock_update, \
         patch("db_analyzer_cli.commands.analyze.trigger_and_await_analysis") as mock_trigger:
        result = runner.invoke(app, ["start", "--dir", str(project_dir)])

        # Must exit with error
        assert result.exit_code == 1

        # Must NOT call backend
        mock_update.assert_not_called()
        mock_trigger.assert_not_called()

        # Output must clearly explain the error
        output = result.output
        assert "placeholder values" in output
        assert "host" in output
        assert "password" in output
        assert "Traceback" not in output


def test_start_backend_unreachable(initialized_project):
    """Verify unreachable backend prints clean user-friendly error without stack trace."""
    with patch(
        "db_analyzer_cli.commands.analyze.update_target_database",
        side_effect=RuntimeError("Unable to reach the analyzer backend. Please check your network connection."),
    ):
        result = runner.invoke(app, ["start", "--dir", str(initialized_project)])

        assert result.exit_code == 1
        assert "Error: Unable to reach the analyzer backend" in result.output
        assert "Traceback" not in result.output
        assert "http://" not in result.output
        assert "https://" not in result.output


def test_start_missing_config_file(tmp_path):
    """Verify error when .db-analyzer/config.yaml does not exist."""
    empty_proj = tmp_path / "empty_proj"
    empty_proj.mkdir()

    result = runner.invoke(app, ["start", "--dir", str(empty_proj)])
    assert result.exit_code == 1
    assert "Configuration file not found" in result.output
    assert "db-analyzer init" in result.output
    assert "Traceback" not in result.output


def test_start_missing_credentials_file(tmp_path):
    """Verify error when .db-analyzer/.credentials is missing."""
    proj = tmp_path / "no_creds_proj"
    proj.mkdir()
    analyzer_dir = proj / ".db-analyzer"
    analyzer_dir.mkdir()
    (analyzer_dir / "config.yaml").write_text(VALID_CONFIG_YAML, encoding="utf-8")

    result = runner.invoke(app, ["start", "--dir", str(proj)])
    assert result.exit_code == 1
    assert "Credentials file not found" in result.output
    assert "db-analyzer init" in result.output
    assert "Traceback" not in result.output


def test_start_backend_analysis_failure(initialized_project):
    """Verify error when backend analysis run fails."""
    with patch("db_analyzer_cli.commands.analyze.update_target_database") as mock_update, \
         patch(
             "db_analyzer_cli.commands.analyze.trigger_and_await_analysis",
             side_effect=RuntimeError("Analysis run failed on the backend server."),
         ):
        mock_update.return_value = {"status": "ok"}
        result = runner.invoke(app, ["start", "--dir", str(initialized_project)])

        assert result.exit_code == 1
        assert "Error: Analysis run failed on the backend server." in result.output
        assert "Traceback" not in result.output


def test_start_no_new_queries_message(initialized_project):
    """Verify friendly guidance message is printed when no new queries were captured since last run."""
    mock_response = {
        "status": "NO_NEW_QUERIES",
        "new_queries_found": False,
        "message": "No new queries captured since your last analysis run.",
        "previous_run_id": "run_prev_123",
        "previous_report_url": "http://localhost:3000/report/run_prev_123?token=jwt_prev_abc",
    }

    with patch("db_analyzer_cli.commands.analyze.update_target_database") as mock_update, \
         patch("db_analyzer_cli.commands.analyze.trigger_and_await_analysis") as mock_trigger:
        mock_update.return_value = {"status": "ok"}
        mock_trigger.return_value = mock_response

        result = runner.invoke(app, ["start", "--dir", str(initialized_project)])
        assert result.exit_code == 0
        output = result.output

        assert "========================================" in output
        assert "Database Performance Analysis" in output
        assert "No new queries captured since your last analysis run." in output
        assert "This usually means your application hasn't executed any new database" in output
        assert "queries through the SDK since you last ran `db-analyzer start`." in output
        assert "To generate a new report:" in output
        assert "1. Run your application again so it executes some queries" in output
        assert "2. Then run `db-analyzer start` again" in output
        assert "Your previous report is still available:" in output
        assert "http://localhost:3000/report/run_prev_123?token=jwt_prev_abc" in output
        # Should not show misleading 0/0/0/0 summary or generic "Analysis completed."
        assert "Queries Analyzed: 0" not in output
        assert "Analysis completed." not in output
