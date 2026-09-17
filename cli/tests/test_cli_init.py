"""Unit tests for db-analyzer init command."""

import json
import os
import stat
import subprocess
from pathlib import Path
from unittest.mock import patch

import pytest
from typer.testing import CliRunner

from db_analyzer_cli.commands.init import update_gitignore
from db_analyzer_cli.main import app

runner = CliRunner()


@pytest.fixture
def mock_register():
    """Mock register_project to return dummy credentials without network."""
    with patch("db_analyzer_cli.commands.init.register_project") as mock:
        mock.return_value = ("proj_abc_123", "dba_proj_abc_123_secretkey456")
        yield mock


def test_fresh_init_with_defaults(tmp_path, mock_register):
    """Verify fresh init creates config.yaml, .credentials (0600), updates .gitignore, and outputs success."""
    project_dir = tmp_path / "sample_service"
    project_dir.mkdir()

    result = runner.invoke(app, ["init", "--dir", str(project_dir), "--yes"])
    assert result.exit_code == 0

    mock_register.assert_called_once_with("sample_service")

    # 1. Verify .db-analyzer/config.yaml
    config_file = project_dir / ".db-analyzer" / "config.yaml"
    assert config_file.is_file()
    config_content = config_file.read_text(encoding="utf-8")
    assert "target_database:" in config_content
    assert "host: \"REPLACE_WITH_YOUR_DB_HOST\"" in config_content
    assert "port: 5432" in config_content
    assert "database: \"REPLACE_WITH_DB_NAME\"" in config_content
    assert "username: \"REPLACE_WITH_READONLY_USER\"" in config_content
    assert "password: \"REPLACE_WITH_PASSWORD\"" in config_content
    assert 'name: "sample_service"' in config_content

    # 2. Verify .db-analyzer/.credentials
    creds_file = project_dir / ".db-analyzer" / ".credentials"
    assert creds_file.is_file()
    creds_data = json.loads(creds_file.read_text(encoding="utf-8"))
    assert creds_data["project_id"] == "proj_abc_123"
    assert creds_data["api_key"] == "dba_proj_abc_123_secretkey456"

    # Verify file permissions on POSIX
    file_mode = stat.S_IMODE(os.stat(creds_file).st_mode)
    assert file_mode == 0o600

    # 3. Verify .gitignore created and populated
    gitignore_file = project_dir / ".gitignore"
    assert gitignore_file.is_file()
    git_content = gitignore_file.read_text(encoding="utf-8")
    assert ".db-analyzer/.credentials" in git_content
    assert ".db-analyzer/config.yaml" in git_content

    # 4. Verify friendly terminal output
    output = result.output
    assert "Project registered." in output
    assert "Config created at .db-analyzer/config.yaml" in output
    assert ".db-analyzer/.credentials and config.yaml have been added to .gitignore." in output
    assert "Next step: edit .db-analyzer/config.yaml, then run `db-analyzer start`." in output

    # 5. Guaranteed: Raw API key and backend URL must NEVER be printed
    assert "dba_proj_abc_123_secretkey456" not in output
    assert "http://" not in output
    assert "https://" not in output


def test_fresh_init_custom_project_name(tmp_path, mock_register):
    """Verify init accepts custom project name via option."""
    project_dir = tmp_path / "custom_dir"
    project_dir.mkdir()

    result = runner.invoke(app, ["init", "--dir", str(project_dir), "--name", "my-awesome-db-app"])
    assert result.exit_code == 0
    mock_register.assert_called_once_with("my-awesome-db-app")

    config_content = (project_dir / ".db-analyzer" / "config.yaml").read_text(encoding="utf-8")
    assert 'name: "my-awesome-db-app"' in config_content


def test_reinit_decline_overwrite_preserves_existing(tmp_path, mock_register):
    """Verify re-running init on an already initialized project prompts and aborts on decline."""
    project_dir = tmp_path / "existing_proj"
    project_dir.mkdir()

    analyzer_dir = project_dir / ".db-analyzer"
    analyzer_dir.mkdir()
    creds_file = analyzer_dir / ".credentials"
    original_creds = json.dumps({"project_id": "orig_id", "api_key": "orig_key"})
    creds_file.write_text(original_creds)

    config_file = analyzer_dir / "config.yaml"
    config_file.write_text("custom: config_content")

    # User enters "n" (decline)
    result = runner.invoke(app, ["init", "--dir", str(project_dir)], input="n\n")
    assert result.exit_code == 0

    # Backend registration must NOT be called
    mock_register.assert_not_called()

    # Original files must NOT be modified
    assert creds_file.read_text() == original_creds
    assert config_file.read_text() == "custom: config_content"
    assert "Existing project configuration was kept intact" in result.output


def test_reinit_confirm_overwrite_recreates(tmp_path, mock_register):
    """Verify re-running init and confirming overwrite registers a new project."""
    project_dir = tmp_path / "reinit_proj"
    project_dir.mkdir()

    analyzer_dir = project_dir / ".db-analyzer"
    analyzer_dir.mkdir()
    creds_file = analyzer_dir / ".credentials"
    creds_file.write_text(json.dumps({"project_id": "old_id", "api_key": "old_key"}))

    # User confirms "y"
    result = runner.invoke(app, ["init", "--dir", str(project_dir), "--name", "new_name"], input="y\n")
    assert result.exit_code == 0

    mock_register.assert_called_once_with("new_name")
    creds_data = json.loads(creds_file.read_text())
    assert creds_data["project_id"] == "proj_abc_123"
    assert creds_data["api_key"] == "dba_proj_abc_123_secretkey456"


def test_reinit_force_flag_skips_confirmation(tmp_path, mock_register):
    """Verify --force flag bypasses overwrite confirmation."""
    project_dir = tmp_path / "forced_proj"
    project_dir.mkdir()

    analyzer_dir = project_dir / ".db-analyzer"
    analyzer_dir.mkdir()
    creds_file = analyzer_dir / ".credentials"
    creds_file.write_text(json.dumps({"project_id": "old_id", "api_key": "old_key"}))

    result = runner.invoke(app, ["init", "--dir", str(project_dir), "--force", "--yes"])
    assert result.exit_code == 0
    mock_register.assert_called_once()
    assert "Project registered." in result.output


def test_gitignore_when_file_does_not_exist(tmp_path):
    """Verify .gitignore is created when missing."""
    project_dir = tmp_path / "git_test_1"
    project_dir.mkdir()

    gitignore_path = project_dir / ".gitignore"
    assert not gitignore_path.exists()

    changed = update_gitignore(project_dir)
    assert changed is True
    assert gitignore_path.is_file()

    content = gitignore_path.read_text(encoding="utf-8")
    assert ".db-analyzer/.credentials" in content
    assert ".db-analyzer/config.yaml" in content


def test_gitignore_when_file_already_exists_appends(tmp_path):
    """Verify .gitignore preserves existing rules and appends new entries."""
    project_dir = tmp_path / "git_test_2"
    project_dir.mkdir()

    gitignore_path = project_dir / ".gitignore"
    gitignore_path.write_text("node_modules/\n*.log\n", encoding="utf-8")

    changed = update_gitignore(project_dir)
    assert changed is True

    content = gitignore_path.read_text(encoding="utf-8")
    assert "node_modules/" in content
    assert "*.log" in content
    assert ".db-analyzer/.credentials" in content
    assert ".db-analyzer/config.yaml" in content


def test_gitignore_no_duplicates_when_already_present(tmp_path):
    """Verify existing entries are not duplicated in .gitignore."""
    project_dir = tmp_path / "git_test_3"
    project_dir.mkdir()

    gitignore_path = project_dir / ".gitignore"
    initial_content = (
        "node_modules/\n"
        ".db-analyzer/.credentials\n"
        ".db-analyzer/config.yaml\n"
    )
    gitignore_path.write_text(initial_content, encoding="utf-8")

    changed = update_gitignore(project_dir)
    assert changed is False
    assert gitignore_path.read_text(encoding="utf-8") == initial_content


def test_gitignore_partial_entry_adds_only_missing(tmp_path):
    """Verify if one entry exists, only the missing entry is appended."""
    project_dir = tmp_path / "git_test_4"
    project_dir.mkdir()

    gitignore_path = project_dir / ".gitignore"
    gitignore_path.write_text(".db-analyzer/.credentials\n", encoding="utf-8")

    changed = update_gitignore(project_dir)
    assert changed is True

    content = gitignore_path.read_text(encoding="utf-8")
    # .credentials should appear only once
    assert content.count(".db-analyzer/.credentials") == 1
    assert ".db-analyzer/config.yaml" in content


def test_backend_error_does_not_reveal_secrets(tmp_path):
    """Verify network or server failures exit gracefully without leaking URLs or keys."""
    project_dir = tmp_path / "fail_proj"
    project_dir.mkdir()

    with patch("db_analyzer_cli.commands.init.register_project", side_effect=RuntimeError("Connection refused")):
        result = runner.invoke(app, ["init", "--dir", str(project_dir), "--yes"])

    assert result.exit_code == 1
    assert "Error: Connection refused" in result.output
    assert "http://" not in result.output
    assert "https://" not in result.output


def test_gitignore_untracked_with_real_git(tmp_path, mock_register):
    """Verify that real git recognizes .credentials and config.yaml as untracked/ignored."""
    project_dir = tmp_path / "git_repo_proj"
    project_dir.mkdir()

    result = runner.invoke(app, ["init", "--dir", str(project_dir), "--yes"])
    assert result.exit_code == 0

    # Initialize git repo in the project directory
    subprocess.run(["git", "init"], cwd=str(project_dir), check=True, capture_output=True)
    subprocess.run(["git", "add", "."], cwd=str(project_dir), check=True, capture_output=True)
    git_status = subprocess.run(
        ["git", "status", "--porcelain"],
        cwd=str(project_dir),
        check=True,
        capture_output=True,
        text=True,
    )

    # .credentials and config.yaml must NEVER appear in git status
    assert ".credentials" not in git_status.stdout
    assert "config.yaml" not in git_status.stdout
    assert ".gitignore" in git_status.stdout

