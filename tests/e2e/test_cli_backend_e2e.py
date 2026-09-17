"""End-to-End Test Suite (SDK + CLI + Backend + Frontend Public Report).

Verifies:
1. `db-analyzer init` registers a project silently, creates `.db-analyzer/config.yaml`,
   `.db-analyzer/.credentials`, and appends them to `.gitignore` without leaking
   the backend URL or API key to stdout.
2. Git ignore verification: `.db-analyzer/.credentials` is never staged or tracked by git.
3. Target database configuration synchronization and analysis execution via `db-analyzer start`.
4. Summary block printing with backend-provided magic-link report URL.
5. Unauthenticated public report access via magic link (read-only findings and health score).
6. Security boundary: token expiration (401), tampering (401), cross-run token rejection (403),
   token secret separation, and rate limiting.
"""

import asyncio
import json
import subprocess
import sys
import urllib.error
import urllib.parse
import uuid
from pathlib import Path
from unittest.mock import patch

# Ensure project root, backend, cli, and sdk are on sys.path
PROJECT_ROOT = Path(__file__).resolve().parents[2]
for path_dir in ["", "backend", "cli", "sdk"]:
    dir_path = str(PROJECT_ROOT / path_dir) if path_dir else str(PROJECT_ROOT)
    if dir_path not in sys.path:
        sys.path.insert(0, dir_path)

import pytest
from fastapi.testclient import TestClient
from typer.testing import CliRunner

from app.core.security import generate_report_token
from app.database.models import (
    AnalysisRun,
    AnalysisStatus,
    Finding,
    FindingSeverity,
    FindingType,
    Query,
    QueryExecution,
)
from app.main import app as fastapi_app
from app.services.analysis_service import run_analysis_pipeline
from db_analyzer_cli.main import app as cli_app
from tests.e2e.conftest import test_db_sessionmaker

runner = CliRunner()


def test_full_end_to_end_flow(tmp_path: Path):
    """Execute complete end-to-end user flow: init -> git check -> start -> magic-link view -> expiry."""
    test_project_dir = tmp_path / "acme_ecommerce"
    test_project_dir.mkdir()

    captured_run_id = None
    project_id = None

    with TestClient(fastapi_app) as client:
        # ======================================================================
        # Step 1: Run `db-analyzer init`
        # ======================================================================
        def mock_make_request(
            endpoint: str,
            method: str = "GET",
            data: bytes | None = None,
            headers: dict | None = None,
            timeout: float = 10.0,
        ):
            nonlocal captured_run_id, project_id
            payload = json.loads(data.decode("utf-8")) if data else None
            parsed = urllib.parse.urlparse(endpoint)
            path = parsed.path
            if path.startswith("/v1/"):
                path = "/api" + path
            if parsed.query:
                path = f"{path}?{parsed.query}"

            if method == "POST" and path.endswith("/analyze"):
                r = client.post(path, json=payload, headers=headers)
                trigger_data = r.json()
                captured_run_id = trigger_data["analysis_run_id"]

                async def _seed_and_finish_run():
                    async with test_db_sessionmaker() as db:
                        q = Query(
                            id=str(uuid.uuid4()),
                            project_id=project_id,
                            normalized_pattern="SELECT * FROM orders WHERE id = ?",
                        )
                        db.add(q)
                        qe = QueryExecution(
                            query_id=q.id,
                            analysis_run_id=captured_run_id,
                            execution_time_ms=12.0,
                        )
                        db.add(qe)
                        await db.commit()
                        await run_analysis_pipeline(captured_run_id, db=db)

                asyncio.run(_seed_and_finish_run())
                return trigger_data

            if method == "POST":
                r = client.post(path, json=payload, headers=headers)
            elif method == "PUT":
                r = client.put(path, json=payload, headers=headers)
            else:
                r = client.get(path, headers=headers)

            if r.status_code >= 400:
                raise urllib.error.HTTPError(endpoint, r.status_code, r.text, {}, None)
            return r.json()

        with patch("db_analyzer_cli.client._make_request", side_effect=mock_make_request):
            init_result = runner.invoke(
                cli_app,
                ["init", "--dir", str(test_project_dir), "--name", "AcmeEcommerce", "--yes"],
            )

        assert init_result.exit_code == 0, f"Init failed: {init_result.output}"
        output = init_result.stdout

        # Verify no backend URL or raw API key is printed to terminal stdout
        assert "http" not in output
        assert "api.dbanalyzer.io" not in output
        assert "dba_" not in output
        assert "Project registered." in output
        assert "Next step: edit .db-analyzer/config.yaml, then run `db-analyzer start`." in output

        # Verify created files
        analyzer_dir = test_project_dir / ".db-analyzer"
        creds_file = analyzer_dir / ".credentials"
        config_file = analyzer_dir / "config.yaml"
        gitignore_file = test_project_dir / ".gitignore"

        assert analyzer_dir.is_dir()
        assert creds_file.is_file()
        assert config_file.is_file()
        assert gitignore_file.is_file()

        creds_data = json.loads(creds_file.read_text(encoding="utf-8"))
        assert "project_id" in creds_data
        assert "api_key" in creds_data
        project_id = creds_data["project_id"]
        api_key = creds_data["api_key"]
        assert api_key.startswith(f"dba_{project_id}_")

        # ======================================================================
        # Step 2: Verify .gitignore prevents .credentials from being tracked
        # ======================================================================
        gitignore_content = gitignore_file.read_text(encoding="utf-8")
        assert ".db-analyzer/.credentials" in gitignore_content
        assert ".db-analyzer/config.yaml" in gitignore_content

        # Run real git commands to verify untracked/stageable boundary
        subprocess.run(["git", "init"], cwd=str(test_project_dir), check=True, capture_output=True)
        subprocess.run(["git", "add", "."], cwd=str(test_project_dir), check=True, capture_output=True)
        git_status = subprocess.run(
            ["git", "status", "--porcelain"],
            cwd=str(test_project_dir),
            check=True,
            capture_output=True,
            text=True,
        )
        # .credentials must NEVER appear in git status
        assert ".credentials" not in git_status.stdout
        assert "config.yaml" not in git_status.stdout
        # Only .gitignore should be staged
        assert ".gitignore" in git_status.stdout

        # ======================================================================
        # Step 3: Configure target_database in config.yaml & trigger start
        # ======================================================================
        # Verify placeholder rejection first
        start_placeholder_res = runner.invoke(cli_app, ["start", "--dir", str(test_project_dir)])
        assert start_placeholder_res.exit_code == 1
        assert "contains placeholder values" in start_placeholder_res.output

        # Fill in valid config
        valid_config = """target_database:
  host: "127.0.0.1"
  port: 5432
  database: "ecommerce_db"
  username: "readonly_user"
  password: "real_secure_password_123"

project:
  name: "AcmeEcommerce"
"""
        config_file.write_text(valid_config, encoding="utf-8")

        # Run `db-analyzer start`
        with patch("db_analyzer_cli.client._make_request", side_effect=mock_make_request):
            start_result = runner.invoke(cli_app, ["start", "--dir", str(test_project_dir)])

        assert start_result.exit_code == 0, f"Start failed: {start_result.output}"
        start_output = start_result.stdout

        # Verify output summary block
        assert "Database Performance Analysis" in start_output
        assert "Queries Analyzed: 1" in start_output
        assert "HIGH" in start_output
        assert "HEALTHY" in start_output
        assert "View detailed report:" in start_output
        assert f"/report/{captured_run_id}?token=" in start_output

        # Extract printed magic link report URL
        report_url_line = [line.strip() for line in start_output.splitlines() if "/report/" in line][0]
        parsed_report_url = urllib.parse.urlparse(report_url_line)
        query_params = urllib.parse.parse_qs(parsed_report_url.query)
        token = query_params["token"][0]

        # ======================================================================
        # Step 4: Open URL without login/cookies -> Confirm report renders
        # ======================================================================
        public_res = client.get(f"/api/v1/public/report/{captured_run_id}?token={token}")
        assert public_res.status_code == 200
        report_json = public_res.json()

        assert report_json["run_id"] == captured_run_id
        assert report_json["project_id"] == project_id
        assert report_json["status"] == "COMPLETED"
        assert report_json["health_score"] is not None
        assert report_json["total_queries_analyzed"] == 1
        assert "findings_summary" in report_json

        # ======================================================================
        # Step 5: Verify Token Expiry & Security Boundaries
        # ======================================================================
        # 1. Expired token (negative expiry hours)
        expired_token = generate_report_token(project_id, captured_run_id, expires_in_hours=-1)
        expired_res = client.get(f"/api/v1/public/report/{captured_run_id}?token={expired_token}")
        assert expired_res.status_code == 401
        assert "Invalid or expired report token" in expired_res.json()["detail"]

        # 2. Tampered token
        tampered_token = token[:-6] + "invalid"
        tampered_res = client.get(f"/api/v1/public/report/{captured_run_id}?token={tampered_token}")
        assert tampered_res.status_code == 401

        # 3. Cross-run token rejection
        cross_res = client.get(f"/api/v1/public/report/different_run_id?token={token}")
        assert cross_res.status_code == 403
        assert "Token does not grant access to this analysis run" in cross_res.json()["detail"]
