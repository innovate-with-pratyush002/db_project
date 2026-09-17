import uuid
from datetime import datetime, timezone
import pytest
from httpx import AsyncClient
from sqlalchemy import select

from app.database.models import (
    AnalysisRun,
    AnalysisStatus,
    Finding,
    FindingType,
    Query,
    QueryExecution,
)
from app.services.analysis_service import run_analysis_pipeline
from tests.conftest import test_db_sessionmaker as session_factory


@pytest.mark.asyncio
async def test_query_ingest_with_valid_api_key(async_client: AsyncClient):
    """Verify backend accepts telemetry batches with valid project API key."""
    # 1. Create project to obtain valid API key
    project_res = await async_client.post(
        "/api/v1/projects",
        json={"name": "Ingestion Test Project"}
    )
    assert project_res.status_code == 201
    api_key = project_res.json()["api_key"]
    project_id = project_res.json()["id"]

    # 2. Ingest telemetry batch
    batch_payload = {
        "queries": [
            {
                "raw_sql": "SELECT * FROM orders WHERE id = $1",
                "parameters": [101],
                "execution_time_ms": 4.2,
                "call_location_file": "app/orders.py",
                "call_location_line": 24,
            },
            {
                "raw_sql": "SELECT * FROM users WHERE email = $1",
                "parameters": ["[REDACTED_EMAIL]"],
                "execution_time_ms": 1.1,
                "call_location_file": "app/auth.py",
                "call_location_line": 68,
            },
        ]
    }

    ingest_res = await async_client.post(
        "/api/v1/queries/ingest",
        json=batch_payload,
        headers={"X-API-Key": api_key},
    )
    assert ingest_res.status_code == 202
    data = ingest_res.json()
    assert data["status"] == "accepted"
    assert data["project_id"] == project_id
    assert data["queries_received"] == 2


@pytest.mark.asyncio
async def test_query_ingest_with_invalid_api_key(async_client: AsyncClient):
    """Verify backend rejects telemetry batches with missing or invalid API keys."""
    batch_payload = {
        "queries": [
            {
                "raw_sql": "SELECT 1",
                "execution_time_ms": 0.5,
            }
        ]
    }

    # Missing key
    res1 = await async_client.post("/api/v1/queries/ingest", json=batch_payload)
    assert res1.status_code == 401

    # Invalid key
    res2 = await async_client.post(
        "/api/v1/queries/ingest",
        json=batch_payload,
        headers={"X-API-Key": "dba_invalid_key_123"},
    )
    assert res2.status_code == 401


@pytest.mark.asyncio
async def test_query_ingest_persists_unassigned_queries_to_database(async_client: AsyncClient):
    """Verify POST /queries/ingest without analysis_run_id actually persists queries and executions to DB."""
    # 1. Create project
    project_res = await async_client.post(
        "/api/v1/projects",
        json={"name": "Persistence Ingest Project"}
    )
    assert project_res.status_code == 201
    api_key = project_res.json()["api_key"]
    project_id = project_res.json()["id"]

    # 2. Ingest telemetry batch without analysis_run_id
    batch_payload = {
        "queries": [
            {
                "raw_sql": "SELECT * FROM orders WHERE id = 101",
                "execution_time_ms": 4.5,
                "call_location_file": "app/orders.py",
                "call_location_line": 24,
            },
            {
                "raw_sql": "SELECT * FROM orders WHERE id = 102",
                "execution_time_ms": 3.8,
                "call_location_file": "app/orders.py",
                "call_location_line": 24,
            },
            {
                "raw_sql": "SELECT * FROM users WHERE email = 'alice@example.com'",
                "execution_time_ms": 1.2,
                "call_location_file": "app/auth.py",
                "call_location_line": 68,
            },
        ]
    }

    ingest_res = await async_client.post(
        "/api/v1/queries/ingest",
        json=batch_payload,
        headers={"X-API-Key": api_key},
    )
    assert ingest_res.status_code == 202
    data = ingest_res.json()
    assert data["status"] == "accepted"
    assert data["project_id"] == project_id
    assert data["queries_received"] == 3

    # 3. Directly query DB to confirm rows in queries and query_executions
    async with session_factory() as session:
        # Check queries catalog
        q_stmt = select(Query).where(Query.project_id == project_id)
        queries = list((await session.execute(q_stmt)).scalars().all())
        # The 2 orders queries should deduplicate into 1 normalized pattern, plus 1 user query = 2 patterns
        assert len(queries) == 2
        patterns = {q.normalized_pattern for q in queries}
        assert "SELECT * FROM orders WHERE id = ?" in patterns
        assert "SELECT * FROM users WHERE email = ?" in patterns

        # Check query_executions table
        exec_stmt = (
            select(QueryExecution)
            .join(Query, QueryExecution.query_id == Query.id)
            .where(Query.project_id == project_id)
        )
        executions = list((await session.execute(exec_stmt)).scalars().all())
        assert len(executions) == 3

        # All executions MUST have analysis_run_id is None
        for exec_item in executions:
            assert exec_item.analysis_run_id is None
            assert exec_item.execution_time_ms > 0
            assert exec_item.call_location_file is not None


@pytest.mark.asyncio
async def test_analysis_run_picks_up_unassigned_queries_and_produces_findings(async_client: AsyncClient):
    """Verify triggering an analysis run pulls in previously unassigned queries, produces findings, and links executions."""
    # 1. Create project
    project_res = await async_client.post(
        "/api/v1/projects",
        json={"name": "Pickup Analysis Project"}
    )
    assert project_res.status_code == 201
    api_key = project_res.json()["api_key"]
    project_id = project_res.json()["id"]

    # 2. Ingest telemetry that triggers REPEATED_QUERY (6 executions within same transaction)
    t0 = datetime.now(timezone.utc).timestamp()
    queries_payload = [
        {
            "raw_sql": "SELECT * FROM site_settings WHERE key = 'maintenance_mode'",
            "execution_time_ms": 2.5,
            "timestamp": t0 + (i * 0.05),
            "transaction_id": "tx-repeated-ingest-test",
            "call_location_file": "app/settings.py",
            "call_location_line": 42,
        }
        for i in range(6)
    ]
    # Also add an N+1 pattern: 1 parent + 5 children
    queries_payload.append({
        "raw_sql": "SELECT * FROM departments WHERE id = 1",
        "execution_time_ms": 5.0,
        "timestamp": t0 + 1.0,
        "call_location_file": "app/dept.py",
        "call_location_line": 10,
    })
    for i in range(5):
        queries_payload.append({
            "raw_sql": f"SELECT * FROM employees WHERE department_id = {i + 1}",
            "execution_time_ms": 3.0,
            "timestamp": t0 + 1.05 + (i * 0.02),
            "call_location_file": "app/dept.py",
            "call_location_line": 15,
        })

    ingest_res = await async_client.post(
        "/api/v1/queries/ingest",
        json={"queries": queries_payload},
        headers={"X-API-Key": api_key},
    )
    assert ingest_res.status_code == 202
    assert ingest_res.json()["queries_received"] == 12

    # Verify all 12 are initially unassigned in DB
    async with session_factory() as session:
        unassigned_stmt = (
            select(QueryExecution)
            .join(Query, QueryExecution.query_id == Query.id)
            .where(Query.project_id == project_id, QueryExecution.analysis_run_id.is_(None))
        )
        unassigned = list((await session.execute(unassigned_stmt)).scalars().all())
        assert len(unassigned) == 12

        # 3. Create an analysis run and run pipeline
        run = AnalysisRun(id=str(uuid.uuid4()), project_id=project_id, status=AnalysisStatus.PENDING)
        session.add(run)
        await session.commit()
        run_id = run.id

        completed_run = await run_analysis_pipeline(analysis_run_id=run_id, db=session)

        # 4. Verify run stats and findings
        assert completed_run.status == AnalysisStatus.COMPLETED
        assert completed_run.total_queries_analyzed == 12
        assert completed_run.health_score is not None
        assert completed_run.health_score < 100.0  # Deductions for detected issues

        # Verify findings were generated from the ingested queries
        findings_stmt = select(Finding).where(Finding.analysis_run_id == run_id)
        findings = list((await session.execute(findings_stmt)).scalars().all())
        assert len(findings) > 0
        finding_types = {f.type for f in findings}
        assert FindingType.REPEATED_QUERY in finding_types or FindingType.N_PLUS_ONE in finding_types

        # Verify all executions are now linked to run_id
        linked_stmt = (
            select(QueryExecution)
            .join(Query, QueryExecution.query_id == Query.id)
            .where(Query.project_id == project_id, QueryExecution.analysis_run_id == run_id)
        )
        linked = list((await session.execute(linked_stmt)).scalars().all())
        assert len(linked) == 12


@pytest.mark.asyncio
async def test_subsequent_run_does_not_reprocess_completed_queries(async_client: AsyncClient):
    """Verify that a second analysis run does NOT re-process query executions already linked to a prior run."""
    # 1. Create project and ingest telemetry
    project_res = await async_client.post(
        "/api/v1/projects",
        json={"name": "Subsequent Run Project"}
    )
    assert project_res.status_code == 201
    api_key = project_res.json()["api_key"]
    project_id = project_res.json()["id"]

    await async_client.post(
        "/api/v1/queries/ingest",
        json={
            "queries": [
                {"raw_sql": "SELECT * FROM items WHERE id = 1", "execution_time_ms": 2.0},
                {"raw_sql": "SELECT * FROM items WHERE id = 2", "execution_time_ms": 2.5},
            ]
        },
        headers={"X-API-Key": api_key},
    )

    async with session_factory() as session:
        # Run 1
        run1 = AnalysisRun(id=str(uuid.uuid4()), project_id=project_id, status=AnalysisStatus.PENDING)
        session.add(run1)
        await session.commit()
        completed_run1 = await run_analysis_pipeline(analysis_run_id=run1.id, db=session)
        assert completed_run1.total_queries_analyzed == 2

        # Run 2 without any new telemetry ingested
        run2 = AnalysisRun(id=str(uuid.uuid4()), project_id=project_id, status=AnalysisStatus.PENDING)
        session.add(run2)
        await session.commit()
        completed_run2 = await run_analysis_pipeline(analysis_run_id=run2.id, db=session)

        # Run 2 should find 0 unassigned queries
        assert completed_run2.total_queries_analyzed == 0
        assert completed_run2.health_score == 100.0

        # Now ingest 1 new query
        await async_client.post(
            "/api/v1/queries/ingest",
            json={
                "queries": [
                    {"raw_sql": "SELECT * FROM items WHERE id = 3", "execution_time_ms": 1.5},
                ]
            },
            headers={"X-API-Key": api_key},
        )

        # Run 3 should pick up ONLY the 1 new query
        run3 = AnalysisRun(id=str(uuid.uuid4()), project_id=project_id, status=AnalysisStatus.PENDING)
        session.add(run3)
        await session.commit()
        completed_run3 = await run_analysis_pipeline(analysis_run_id=run3.id, db=session)
        assert completed_run3.total_queries_analyzed == 1


@pytest.mark.asyncio
async def test_api_trigger_analyze_end_to_end_with_unassigned_telemetry(async_client: AsyncClient):
    """Verify end-to-end flow via HTTP: ingest telemetry -> trigger analyze -> verify completed run stats."""
    # 1. Create project
    project_res = await async_client.post(
        "/api/v1/projects",
        json={"name": "E2E Background Analysis Project"}
    )
    assert project_res.status_code == 201
    api_key = project_res.json()["api_key"]
    project_id = project_res.json()["id"]

    # 2. Ingest telemetry without analysis_run_id
    ingest_res = await async_client.post(
        "/api/v1/queries/ingest",
        json={
            "queries": [
                {"raw_sql": "SELECT * FROM catalog WHERE id = 10", "execution_time_ms": 3.0},
                {"raw_sql": "SELECT * FROM catalog WHERE id = 20", "execution_time_ms": 4.0},
            ]
        },
        headers={"X-API-Key": api_key},
    )
    assert ingest_res.status_code == 202

    # 3. Trigger analyze endpoint
    analyze_res = await async_client.post(
        f"/api/v1/projects/{project_id}/analyze",
        headers={"X-API-Key": api_key},
    )
    assert analyze_res.status_code == 202
    run_id = analyze_res.json()["analysis_run_id"]

    # 4. Check run status via API
    run_res = await async_client.get(
        f"/api/v1/projects/{project_id}/runs/{run_id}",
        headers={"X-API-Key": api_key},
    )
    assert run_res.status_code == 200
    run_data = run_res.json()
    assert run_data["total_queries_analyzed"] == 2
    assert run_data["status"] == "COMPLETED"

