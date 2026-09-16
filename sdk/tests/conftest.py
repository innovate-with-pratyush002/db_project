"""Shared fixtures for SDK tests."""

import pytest


@pytest.fixture
def project_dir(tmp_path):
    """Create a temporary project directory with valid .db-analyzer/.credentials."""
    creds_dir = tmp_path / ".db-analyzer"
    creds_dir.mkdir(parents=True, exist_ok=True)
    (creds_dir / ".credentials").write_text("dba_test_key")
    return str(tmp_path)
