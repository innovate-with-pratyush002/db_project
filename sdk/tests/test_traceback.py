"""Tests for application caller traceback resolution."""

from db_analyzer_sdk.traceback_utils import get_application_caller


def helper_function_caller():
    """Simulates an application function calling a database operation."""
    return get_application_caller()


def test_caller_resolves_application_frame():
    """Verify get_application_caller captures the calling test function and line number."""
    file_path, line_number = helper_function_caller()
    assert file_path is not None
    assert "test_traceback.py" in file_path
    assert line_number is not None
    assert line_number > 0
