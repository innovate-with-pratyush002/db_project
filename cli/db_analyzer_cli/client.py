"""Backend API client helpers for CLI operations."""

import json
import time
import urllib.error
import urllib.request
from typing import Any, Dict, Tuple

from db_analyzer_cli.config import get_backend_url


def _make_request(
    endpoint: str,
    method: str = "GET",
    data: bytes | None = None,
    headers: Dict[str, str] | None = None,
    timeout: float = 10.0,
) -> dict[str, Any]:
    """Execute HTTP request with error sanitization."""
    req_headers = {
        "Accept": "application/json",
        "User-Agent": "db-analyzer-cli/0.1.0",
    }
    if headers:
        req_headers.update(headers)
    if data is not None and "Content-Type" not in req_headers:
        req_headers["Content-Type"] = "application/json"

    req = urllib.request.Request(
        endpoint,
        data=data,
        headers=req_headers,
        method=method,
    )

    try:
        with urllib.request.urlopen(req, timeout=timeout) as response:
            if response.status not in (200, 201, 202, 204):
                raise RuntimeError(f"Server returned unexpected status code: {response.status}")
            raw_body = response.read().decode("utf-8")
            return json.loads(raw_body) if raw_body else {}
    except urllib.error.HTTPError as exc:
        if exc.code in (401, 403):
            raise RuntimeError("Authentication failed. Invalid or revoked API key.") from exc
        if exc.code == 404:
            raise RuntimeError("Project or resource not found on backend server.") from exc
        raise RuntimeError(f"Server returned error (HTTP {exc.code})") from exc
    except urllib.error.URLError as exc:
        raise RuntimeError("Unable to reach the analyzer backend. Please check your network connection.") from exc
    except json.JSONDecodeError as exc:
        raise RuntimeError(f"Invalid server response format: {exc}") from exc
    except Exception as exc:
        raise RuntimeError(f"Request failed: {exc}") from exc


def register_project(project_name: str) -> Tuple[str, str]:
    """Register a new project with the backend service.

    Returns:
        Tuple of (project_id, api_key).
    """
    backend_url = get_backend_url()
    endpoint = f"{backend_url}/projects/register"
    payload = json.dumps({"name": project_name}).encode("utf-8")

    data = _make_request(endpoint, method="POST", data=payload)
    project_id = data.get("id") or data.get("project_id")
    api_key = data.get("api_key")

    if not project_id or not api_key:
        raise RuntimeError("Server response missing project identifier or API key.")

    return str(project_id), str(api_key)


def update_target_database(
    project_id: str,
    api_key: str,
    target_db_config: dict[str, Any],
) -> dict[str, Any]:
    """Send target database configuration securely to backend for Fernet encryption and storage."""
    backend_url = get_backend_url()
    endpoint = f"{backend_url}/projects/{project_id}"
    payload = json.dumps({"postgres_connection_config": target_db_config}).encode("utf-8")
    headers = {"X-API-Key": api_key}

    return _make_request(endpoint, method="PUT", data=payload, headers=headers)


def trigger_and_await_analysis(
    project_id: str,
    api_key: str,
    poll_interval: float = 1.0,
    timeout: float = 60.0,
) -> dict[str, Any]:
    """Trigger background analysis and poll until completion.

    Returns:
        Analysis run completion response dictionary.
    """
    backend_url = get_backend_url()
    trigger_endpoint = f"{backend_url}/projects/{project_id}/analyze"
    headers = {"X-API-Key": api_key}

    trigger_data = _make_request(trigger_endpoint, method="POST", data=b"{}", headers=headers)
    run_id = trigger_data.get("analysis_run_id") or trigger_data.get("id")

    # If already completed synchronously (e.g. mock response)
    if trigger_data.get("status") == "COMPLETED":
        return trigger_data

    if not run_id:
        return trigger_data

    status_endpoint = f"{backend_url}/projects/{project_id}/runs/{run_id}"
    start_time = time.time()

    while time.time() - start_time < timeout:
        run_data = _make_request(status_endpoint, method="GET", headers=headers)
        status = run_data.get("status")
        if status == "COMPLETED":
            return run_data
        if status == "FAILED":
            raise RuntimeError("Analysis run failed on the backend server.")

        time.sleep(poll_interval)

    raise RuntimeError("Analysis run timed out waiting for completion.")
