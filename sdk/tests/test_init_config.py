"""Tests for SDK initialization, internal configuration, and credentials discovery."""

import json
import pytest

from db_analyzer_sdk import init_analyzer
from db_analyzer_sdk._internal_config import (
    BACKEND_URL,
    BACKEND_URL_OVERRIDE_ENV,
    get_backend_url,
)


def test_internal_config_defaults(monkeypatch):
    """Verify default backend URL and override environment variable."""
    assert BACKEND_URL == "https://api.dbanalyzer.io/v1"
    assert BACKEND_URL_OVERRIDE_ENV == "DB_ANALYZER_BACKEND_URL_OVERRIDE"

    monkeypatch.delenv(BACKEND_URL_OVERRIDE_ENV, raising=False)
    assert get_backend_url() == "https://api.dbanalyzer.io/v1"


def test_internal_config_override(monkeypatch):
    """Verify developer override via environment variable for local testing."""
    custom_local_url = "http://localhost:8000/api/v1"
    monkeypatch.setenv(BACKEND_URL_OVERRIDE_ENV, custom_local_url)
    assert get_backend_url() == custom_local_url


def test_init_analyzer_missing_credentials_raises_helpful_error(tmp_path):
    """Verify init_analyzer raises a friendly FileNotFoundError when .credentials is missing."""
    empty_dir = tmp_path / "empty_project"
    empty_dir.mkdir()

    with pytest.raises(FileNotFoundError) as exc_info:
        init_analyzer(project_dir=str(empty_dir), enabled=False)

    error_msg = str(exc_info.value)
    assert ".db-analyzer" in error_msg
    assert ".credentials" in error_msg
    assert "db-analyzer init" in error_msg


def test_init_analyzer_empty_credentials_raises_error(tmp_path):
    """Verify init_analyzer raises ValueError when credentials file is empty."""
    creds_dir = tmp_path / ".db-analyzer"
    creds_dir.mkdir()
    (creds_dir / ".credentials").write_text("   \n")

    with pytest.raises(ValueError) as exc_info:
        init_analyzer(project_dir=str(tmp_path), enabled=False)

    assert "empty" in str(exc_info.value).lower()
    assert "db-analyzer init" in str(exc_info.value)


@pytest.mark.parametrize(
    "raw_content,expected_key",
    [
        ("dba_raw_key_12345", "dba_raw_key_12345"),
        ("  dba_trimmed_key_67890  \n", "dba_trimmed_key_67890"),
        ('{"api_key": "dba_json_key_abc"}', "dba_json_key_abc"),
        ('{"apiKey": "dba_json_key_camel"}', "dba_json_key_camel"),
        ("api_key = dba_kv_key_xyz", "dba_kv_key_xyz"),
        ("API_KEY=dba_kv_key_upper", "dba_kv_key_upper"),
    ],
)
def test_init_analyzer_credentials_formats(tmp_path, raw_content, expected_key):
    """Verify various credentials file formats are correctly parsed."""
    creds_dir = tmp_path / ".db-analyzer"
    creds_dir.mkdir(parents=True, exist_ok=True)
    (creds_dir / ".credentials").write_text(raw_content)

    client = init_analyzer(
        project_dir=str(tmp_path),
        enabled=False,
        auto_instrument_sqlalchemy=False,
    )

    assert client.config.api_key == expected_key
    assert client.config.backend_url == BACKEND_URL


def test_init_analyzer_with_override_env(tmp_path, monkeypatch):
    """Verify init_analyzer picks up BACKEND_URL_OVERRIDE_ENV if set."""
    override_url = "http://localhost:8000/api/v1"
    monkeypatch.setenv(BACKEND_URL_OVERRIDE_ENV, override_url)

    creds_dir = tmp_path / ".db-analyzer"
    creds_dir.mkdir()
    (creds_dir / ".credentials").write_text("dba_override_test")

    client = init_analyzer(
        project_dir=str(tmp_path),
        enabled=False,
        auto_instrument_sqlalchemy=False,
    )

    assert client.config.api_key == "dba_override_test"
    assert client.config.backend_url == override_url
