"""Tests for unauthenticated public magic-link report access (GET /api/v1/public/report/{run_id})."""

import uuid
from datetime import datetime, timezone

from jose import JWTError, jwt
import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.security import (
    create_access_token,
    generate_report_token,
    hash_api_key,
    verify_report_token,
)
from app.database.models import (
    AIExplanation,
    AnalysisRun,
    AnalysisStatus,
    Finding,
    FindingSeverity,
    FindingType,
    Project,
    Recommendation,
)
from tests.conftest import test_db_sessionmaker


async def create_fixture_data():
    """Helper to populate test DB with a project, completed run, and findings."""
    async with test_db_sessionmaker() as db:
        project_id = str(uuid.uuid4())
        raw_key = f"dba_{project_id}_secretkey123"
        project = Project(
            id=project_id,
            name="Report Test Project",
            api_key_hash=hash_api_key(raw_key),
        )
        db.add(project)

        run = AnalysisRun(
            id=str(uuid.uuid4()),
            project_id=project_id,
            status=AnalysisStatus.COMPLETED,
            health_score=85.0,
            total_queries_analyzed=10,
            started_at=datetime.now(timezone.utc),
            completed_at=datetime.now(timezone.utc),
        )
        db.add(run)

        # High severity finding with recommendation & explanation
        finding1 = Finding(
            id=str(uuid.uuid4()),
            analysis_run_id=run.id,
            type=FindingType.N_PLUS_ONE,
            severity=FindingSeverity.HIGH,
            file_path="app/views.py",
            line_number=42,
            details_json={"pattern": "SELECT * FROM users WHERE id = %s", "status": "OPEN"},
        )
        db.add(finding1)

        rec = Recommendation(
            id=str(uuid.uuid4()),
            finding_id=finding1.id,
            recommendation_text="Use selectinload to eagerly load related records.",
            suggested_code="stmt.options(selectinload(User.orders))",
        )
        db.add(rec)

        ai_exp = AIExplanation(
            id=str(uuid.uuid4()),
            finding_id=finding1.id,
            explanation_text="This query runs in a loop for every row fetched.",
            impact_text="Causes high database latency and connection pool exhaustion.",
            model_used="gemini-1.5-flash",
        )
        db.add(ai_exp)

        # Medium severity finding
        finding2 = Finding(
            id=str(uuid.uuid4()),
            analysis_run_id=run.id,
            type=FindingType.MISSING_INDEX,
            severity=FindingSeverity.MEDIUM,
            file_path="app/services.py",
            line_number=100,
            details_json={"table": "orders", "status": "OPEN"},
        )
        db.add(finding2)

        await db.commit()
        return project, run, raw_key


@pytest.mark.asyncio
async def test_public_report_valid_token(async_client: AsyncClient):
    """Verify unauthenticated caller with valid signed token receives complete run findings and health score."""
    project, run, _ = await create_fixture_data()

    token = generate_report_token(project.id, run.id, expires_in_hours=24)

    # Note: No Authorization header or X-API-Key header sent
    response = await async_client.get(f"/api/v1/public/report/{run.id}?token={token}")
    assert response.status_code == 200

    data = response.json()
    assert data["run_id"] == run.id
    assert data["project_id"] == project.id
    assert data["status"] == "COMPLETED"
    assert data["health_score"] == 85.0
    assert data["total_queries_analyzed"] == 10
    assert data["findings_count"] == 2

    # Verify findings summary severity breakdown
    summary = data["findings_summary"]
    assert summary["HIGH"] == 1
    assert summary["MEDIUM"] == 1
    assert summary["LOW"] == 0
    assert summary["HEALTHY"] == 8

    # Verify structured findings details
    findings = data["findings"]
    assert len(findings) == 2

    high_finding = next(f for f in findings if f["severity"] == "HIGH")
    assert high_finding["type"] == "N_PLUS_ONE"
    assert high_finding["file_path"] == "app/views.py"
    assert high_finding["line_number"] == 42
    assert high_finding["explanation"] == "This query runs in a loop for every row fetched."
    assert high_finding["recommendation"] == "Use selectinload to eagerly load related records."
    assert len(high_finding["recommendations"]) == 1
    assert len(high_finding["ai_explanations"]) == 1


@pytest.mark.asyncio
async def test_public_report_expired_token(async_client: AsyncClient):
    """Verify expired magic-link token is rejected with 401 Unauthorized."""
    project, run, _ = await create_fixture_data()

    expired_token = generate_report_token(project.id, run.id, expires_in_hours=-1)

    response = await async_client.get(f"/api/v1/public/report/{run.id}?token={expired_token}")
    assert response.status_code == 401
    assert "Invalid or expired report token" in response.json()["detail"]


@pytest.mark.asyncio
async def test_public_report_tampered_token(async_client: AsyncClient):
    """Verify tampered JWT signature is rejected with 401 Unauthorized."""
    project, run, _ = await create_fixture_data()

    token = generate_report_token(project.id, run.id, expires_in_hours=24)
    tampered_token = token[:-5] + "abcde"

    response = await async_client.get(f"/api/v1/public/report/{run.id}?token={tampered_token}")
    assert response.status_code == 401
    assert "Invalid or expired report token" in response.json()["detail"]


@pytest.mark.asyncio
async def test_public_report_cross_run_rejection(async_client: AsyncClient):
    """Verify a valid token for Run A cannot be used to view Run B (403 Forbidden)."""
    project, run_a, _ = await create_fixture_data()

    # Create a second run for the same project
    async with test_db_sessionmaker() as db:
        run_b = AnalysisRun(
            id=str(uuid.uuid4()),
            project_id=project.id,
            status=AnalysisStatus.COMPLETED,
            health_score=90.0,
            total_queries_analyzed=5,
            started_at=datetime.now(timezone.utc),
            completed_at=datetime.now(timezone.utc),
        )
        db.add(run_b)
        await db.commit()

    token_a = generate_report_token(project.id, run_a.id, expires_in_hours=24)

    # Attempt to view run_b using token_a
    response = await async_client.get(f"/api/v1/public/report/{run_b.id}?token={token_a}")
    assert response.status_code == 403
    assert "Token does not grant access to this analysis run" in response.json()["detail"]


@pytest.mark.asyncio
async def test_public_report_token_separation(async_client: AsyncClient):
    """Verify strict secret & scope separation between dashboard login tokens and report link tokens."""
    project, run, _ = await create_fixture_data()

    # Create a dashboard user login token signed with JWT_SECRET_KEY
    dashboard_token = create_access_token({"sub": "user_123", "role": "admin"})

    # Attempt to use dashboard login token on public report endpoint
    response = await async_client.get(f"/api/v1/public/report/{run.id}?token={dashboard_token}")
    assert response.status_code == 401

    # Verify a report link token fails when decoded with JWT_SECRET_KEY
    report_token = generate_report_token(project.id, run.id)
    with pytest.raises(JWTError):
        jwt.decode(report_token, settings.JWT_SECRET_KEY, algorithms=["HS256"])


@pytest.mark.asyncio
async def test_public_report_nonexistent_run(async_client: AsyncClient):
    """Verify valid token for a nonexistent run returns 404."""
    project_id = str(uuid.uuid4())
    fake_run_id = str(uuid.uuid4())
    token = generate_report_token(project_id, fake_run_id, expires_in_hours=24)

    response = await async_client.get(f"/api/v1/public/report/{fake_run_id}?token={token}")
    assert response.status_code == 404
    assert "Analysis run not found" in response.json()["detail"]


@pytest.mark.asyncio
async def test_analysis_run_response_includes_magic_link(async_client: AsyncClient):
    """Verify GET /api/v1/analysis-runs/{run_id} returns report_url, dashboard_url, and findings_summary."""
    project, run, raw_key = await create_fixture_data()

    headers = {"X-API-Key": raw_key}
    response = await async_client.get(f"/api/v1/analysis-runs/{run.id}", headers=headers)
    assert response.status_code == 200

    data = response.json()
    assert "report_url" in data
    assert "dashboard_url" in data
    assert data["report_url"] is not None
    assert "/report/" in data["report_url"]
    assert "?token=" in data["report_url"]
    assert data["dashboard_url"] == data["report_url"]

    # Verify findings_summary populated
    assert "findings_summary" in data
    assert data["findings_summary"]["HIGH"] == 1
    assert data["findings_summary"]["MEDIUM"] == 1
    assert data["findings_summary"]["LOW"] == 0
    assert data["findings_summary"]["HEALTHY"] == 8


@pytest.mark.asyncio
async def test_public_report_rate_limiting(async_client: AsyncClient):
    """Verify rate limit (60/hour) blocks excessive unauthenticated requests."""
    project, run, _ = await create_fixture_data()
    token = generate_report_token(project.id, run.id, expires_in_hours=24)

    # 60 allowed requests per hour
    hit_429 = False
    for i in range(65):
        res = await async_client.get(f"/api/v1/public/report/{run.id}?token={token}")
        if res.status_code == 429:
            hit_429 = True
            break
        assert res.status_code == 200

    assert hit_429, "Expected to hit 429 Too Many Requests after 60 requests"
