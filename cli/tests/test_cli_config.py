"""Tests for CLI configuration and backend client helper."""

import json
from unittest.mock import MagicMock, patch
import urllib.error

import pytest

from db_analyzer_cli.client import register_project
from db_analyzer_cli.config import (
    BACKEND_URL,
    BACKEND_URL_OVERRIDE_ENV,
    get_backend_url,
)


def test_cli_config_defaults(monkeypatch):
    """Verify default backend URL and override environment variable."""
    assert BACKEND_URL == "https://api.dbanalyzer.io/v1"
    assert BACKEND_URL_OVERRIDE_ENV == "DB_ANALYZER_BACKEND_URL_OVERRIDE"

    monkeypatch.delenv(BACKEND_URL_OVERRIDE_ENV, raising=False)
    assert get_backend_url() == "https://api.dbanalyzer.io/v1"


def test_cli_config_override(monkeypatch):
    """Verify internal developer override env var."""
    monkeypatch.setenv(BACKEND_URL_OVERRIDE_ENV, "http://localhost:8000/api/v1/")
    assert get_backend_url() == "http://localhost:8000/api/v1"


def test_register_project_success():
    """Verify register_project parses project_id and api_key from backend response."""
    mock_response = MagicMock()
    mock_response.status = 201
    mock_response.read.return_value = json.dumps({
        "id": "proj_xyz_789",
        "name": "my-service",
        "api_key": "dba_proj_xyz_789_sec",
    }).encode("utf-8")

    with patch("urllib.request.urlopen") as mock_urlopen:
        mock_urlopen.return_value.__enter__.return_value = mock_response

        proj_id, api_key = register_project("my-service")
        assert proj_id == "proj_xyz_789"
        assert api_key == "dba_proj_xyz_789_sec"

        # Verify request parameters
        req = mock_urlopen.call_args[0][0]
        assert req.get_method() == "POST"
        assert req.get_full_url().endswith("/projects/register")
        payload = json.loads(req.data.decode("utf-8"))
        assert payload["name"] == "my-service"


def test_register_project_http_error():
    """Verify HTTPError is caught and raised without exposing sensitive URLs."""
    http_error = urllib.error.HTTPError("http://example.com/api/v1/projects/register", 400, "Bad Request", {}, None)
    with patch("urllib.request.urlopen", side_effect=http_error):
        with pytest.raises(RuntimeError) as exc_info:
            register_project("bad-project")
        assert "HTTP 400" in str(exc_info.value)
        assert "http://" not in str(exc_info.value)


def test_register_project_url_error():
    """Verify URLError is caught and raised with user-friendly message."""
    url_error = urllib.error.URLError("Connection refused")
    with patch("urllib.request.urlopen", side_effect=url_error):
        with pytest.raises(RuntimeError) as exc_info:
            register_project("offline-project")
        assert "Unable to reach the analyzer backend" in str(exc_info.value)
        assert "http://" not in str(exc_info.value)


def test_register_project_missing_fields():
    """Verify error when response does not contain id or api_key."""
    mock_response = MagicMock()
    mock_response.status = 200
    mock_response.read.return_value = b'{"status": "ok"}'

    with patch("urllib.request.urlopen") as mock_urlopen:
        mock_urlopen.return_value.__enter__.return_value = mock_response
        with pytest.raises(RuntimeError) as exc_info:
            register_project("incomplete-project")
        assert "missing project identifier or API key" in str(exc_info.value)
