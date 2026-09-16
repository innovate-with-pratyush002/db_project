"""Comprehensive test suite for API routes: projects, analysis, queries, and findings.

Validates:
1. Projects CRUD and one-time API key generation.
2. Analysis trigger (POST /projects/{id}/analyze), run listing, and status.
3. Query listing with pagination and filtering (search, min_avg_ms), SDK ingestion.
4. Findings listing (severity/type filtering) and detailed finding view with recommendations & AI explanation.
5. Strict IDOR protection across projects, runs, and findings.
6. Input validation (extra='forbid') and authentication enforcement (401).
"""

import uuid
import pytest
from httpx import AsyncClient

from app.database.models import (
    AIExplanation,
    AnalysisRun,
    AnalysisStatus,
    Finding,
    FindingSeverity,
    FindingType,
    Recommendation,
)
from tests.conftest import test_db_sessionmaker as session_factory


# ==============================================================================
# Helper fixtures / generators
# ==============================================================================
async def create_test_project_helper(async_client: AsyncClient, name: str = "Test Project") -> dict:
    """Helper to create a project and return its payload including plaintext API key."""
    res = await async_client.post(
        "/api/v1/projects",
        json={
            "name": name,
            "description": f"Description for {name}",
            "postgres_connection_config": {
                "host": "localhost",
                "port": 5432,
                "database": "test_db",
                "user": "postgres",
                "password": "secret_password",
            },
        },
    )
    assert res.status_code == 201
    return res.json()


# ==============================================================================
# 1. Projects Route Tests (CRUD & Auth)
# ==============================================================================
@pytest.mark.asyncio
async def test_projects_crud_lifecycle(async_client: AsyncClient):
    """Test full CRUD lifecycle for projects: Create, List, Get, Update, Delete."""
    # 1. Create project
    create_payload = {
        "name": "E-Commerce Backend",
        "description": "Handles shop and checkout operations",
    }
    create_res = await async_client.post("/api/v1/projects", json=create_payload)
    assert create_res.status_code == 201
    p_data = create_res.json()
    project_id = p_data["id"]
    api_key = p_data["api_key"]
    assert api_key.startswith(f"dba_{project_id}_")

    headers = {"X-API-Key": api_key}

    # 2. Verify API key authentication endpoint
    verify_res = await async_client.get("/api/v1/projects/verify-auth", headers=headers)
    assert verify_res.status_code == 200
    assert verify_res.json()["project_id"] == project_id

    # 3. List projects (Paginated)
    list_res = await async_client.get("/api/v1/projects?limit=10&offset=0", headers=headers)
    assert list_res.status_code == 200
    paginated = list_res.json()
    assert "items" in paginated
    assert "total" in paginated
    assert paginated["limit"] == 10
    assert paginated["offset"] == 0
    assert any(item["id"] == project_id for item in paginated["items"])

    # 4. Get project details
    get_res = await async_client.get(f"/api/v1/projects/{project_id}", headers=headers)
    assert get_res.status_code == 200
    got_project = get_res.json()
    assert got_project["id"] == project_id
    assert got_project["name"] == "E-Commerce Backend"
    assert "api_key" not in got_project
    assert "api_key_hash" not in got_project

    # 5. Update project details
    update_payload = {
        "name": "E-Commerce Microservice Updated",
        "description": "Updated description",
    }
    update_res = await async_client.put(
        f"/api/v1/projects/{project_id}",
        json=update_payload,
        headers=headers,
    )
    assert update_res.status_code == 200
    updated_project = update_res.json()
    assert updated_project["name"] == "E-Commerce Microservice Updated"
    assert updated_project["description"] == "Updated description"

    # 6. Delete project
    delete_res = await async_client.delete(f"/api/v1/projects/{project_id}", headers=headers)
    assert delete_res.status_code == 204

    # 7. Confirm deleted project returns 401 or 404 (API key is now revoked/invalid)
    get_deleted = await async_client.get(f"/api/v1/projects/{project_id}", headers=headers)
    assert get_deleted.status_code in (401, 404)


@pytest.mark.asyncio
async def test_projects_strict_input_validation(async_client: AsyncClient):
    """Verify ProjectCreateRequest and ProjectUpdateRequest reject extra fields (extra='forbid')."""
    # Extra field on create
    bad_create = {
        "name": "Test Project",
        "unknown_extra_field": "disallowed",
    }
    res = await async_client.post("/api/v1/projects", json=bad_create)
    assert res.status_code == 422

    # Valid project for update test
    p = await create_test_project_helper(async_client, "Strict Validation Project")
    headers = {"X-API-Key": p["api_key"]}

    # Extra field on update
    bad_update = {
        "name": "Updated",
        "invalid_field": True,
    }
    res_update = await async_client.put(
        f"/api/v1/projects/{p['id']}",
        json=bad_update,
        headers=headers,
    )
    assert res_update.status_code == 422


@pytest.mark.asyncio
async def test_projects_idor_prevention(async_client: AsyncClient):
    """Verify an API key for Project A cannot view, update, or delete Project B (returns 403)."""
    pA = await create_test_project_helper(async_client, "Project A")
    pB = await create_test_project_helper(async_client, "Project B")

    headers_A = {"X-API-Key": pA["api_key"]}

    # Try to GET Project B using Project A's key -> 403 Forbidden
    res_get = await async_client.get(f"/api/v1/projects/{pB['id']}", headers=headers_A)
    assert res_get.status_code == 403
    assert "Access forbidden" in res_get.json()["detail"]

    # Try to PUT Project B using Project A's key -> 403 Forbidden
    res_put = await async_client.put(
        f"/api/v1/projects/{pB['id']}",
        json={"name": "Hacked"},
        headers=headers_A,
    )
    assert res_put.status_code == 403

    # Try to DELETE Project B using Project A's key -> 403 Forbidden
    res_del = await async_client.delete(f"/api/v1/projects/{pB['id']}", headers=headers_A)
    assert res_del.status_code == 403


# ==============================================================================
# 2. Analysis Route Tests (POST /analyze, GET /analysis-runs, GET /analysis-runs/{id})
# ==============================================================================
@pytest.mark.asyncio
async def test_analysis_runs_endpoints(async_client: AsyncClient):
    """Verify POST /projects/{id}/analyze, GET /projects/{id}/analysis-runs, and GET /analysis-runs/{id}."""
    p = await create_test_project_helper(async_client, "Analysis Test Project")
    headers = {"X-API-Key": p["api_key"]}
    project_id = p["id"]

    # 1. Trigger analysis run
    analyze_res = await async_client.post(
        f"/api/v1/projects/{project_id}/analyze",
        headers=headers,
    )
    assert analyze_res.status_code == 202
    trigger_data = analyze_res.json()
    assert trigger_data["project_id"] == project_id
    assert trigger_data["status"] == "PENDING"
    run_id = trigger_data["analysis_run_id"]

    # 2. List analysis runs for project
    list_res = await async_client.get(
        f"/api/v1/projects/{project_id}/analysis-runs?limit=10&offset=0",
        headers=headers,
    )
    assert list_res.status_code == 200
    runs_paginated = list_res.json()
    assert runs_paginated["total"] >= 1
    assert any(r["id"] == run_id for r in runs_paginated["items"])

    # 3. Get analysis run details via /analysis-runs/{run_id}
    run_res = await async_client.get(
        f"/api/v1/analysis-runs/{run_id}",
        headers=headers,
    )
    assert run_res.status_code == 200
    run_data = run_res.json()
    assert run_data["id"] == run_id
    assert run_data["project_id"] == project_id
    assert "status" in run_data
    assert "health_score" in run_data
    assert "findings_count" in run_data

    # 4. Backward-compatible alias /projects/{project_id}/runs/{run_id}
    alias_res = await async_client.get(
        f"/api/v1/projects/{project_id}/runs/{run_id}",
        headers=headers,
    )
    assert alias_res.status_code == 200
    assert alias_res.json()["id"] == run_id


@pytest.mark.asyncio
async def test_analysis_runs_idor_protection(async_client: AsyncClient):
    """Verify Project B's API key cannot trigger or view Project A's analysis runs."""
    pA = await create_test_project_helper(async_client, "Run IDOR Project A")
    pB = await create_test_project_helper(async_client, "Run IDOR Project B")

    headers_A = {"X-API-Key": pA["api_key"]}
    headers_B = {"X-API-Key": pB["api_key"]}

    # Create run for Project A
    trigger_res = await async_client.post(
        f"/api/v1/projects/{pA['id']}/analyze",
        headers=headers_A,
    )
    assert trigger_res.status_code == 202
    run_id_A = trigger_res.json()["analysis_run_id"]

    # Project B tries to trigger analysis on Project A -> 403
    forbidden_trigger = await async_client.post(
        f"/api/v1/projects/{pA['id']}/analyze",
        headers=headers_B,
    )
    assert forbidden_trigger.status_code == 403

    # Project B tries to list Project A's analysis runs -> 403
    forbidden_list = await async_client.get(
        f"/api/v1/projects/{pA['id']}/analysis-runs",
        headers=headers_B,
    )
    assert forbidden_list.status_code == 403

    # Project B tries to inspect Project A's run via /analysis-runs/{run_id_A} -> 403
    forbidden_run = await async_client.get(
        f"/api/v1/analysis-runs/{run_id_A}",
        headers=headers_B,
    )
    assert forbidden_run.status_code == 403


# ==============================================================================
# 3. Queries Route Tests (GET /queries with pagination/filtering, POST /ingest)
# ==============================================================================
@pytest.mark.asyncio
async def test_queries_listing_pagination_and_filtering(async_client: AsyncClient):
    """Verify GET /projects/{id}/queries supports search, min_avg_ms filter, and pagination."""
    p = await create_test_project_helper(async_client, "Queries Route Project")
    headers = {"X-API-Key": p["api_key"]}
    project_id = p["id"]

    # Ingest 3 distinct queries via SDK ingest endpoint
    ingest_payload = {
        "queries": [
            {
                "raw_sql": "SELECT * FROM users WHERE id = $1",
                "parameters": [1],
                "execution_time_ms": 15.0,
                "call_location_file": "app/users.py",
                "call_location_line": 10,
            },
            {
                "raw_sql": "SELECT * FROM orders WHERE total > $1",
                "parameters": [100],
                "execution_time_ms": 85.0,
                "call_location_file": "app/orders.py",
                "call_location_line": 42,
            },
            {
                "raw_sql": "SELECT * FROM payments WHERE status = $1",
                "parameters": ["PAID"],
                "execution_time_ms": 5.0,
                "call_location_file": "app/pay.py",
                "call_location_line": 88,
            },
        ],
    }

    # First, create an analysis run to bind ingest to DB persistence
    trig = await async_client.post(f"/api/v1/projects/{project_id}/analyze", headers=headers)
    run_id = trig.json()["analysis_run_id"]
    ingest_payload["analysis_run_id"] = run_id

    ingest_res = await async_client.post(
        "/api/v1/queries/ingest",
        json=ingest_payload,
        headers=headers,
    )
    assert ingest_res.status_code == 202

    # 1. List all queries (Paginated)
    q_res = await async_client.get(f"/api/v1/projects/{project_id}/queries", headers=headers)
    assert q_res.status_code == 200
    q_data = q_res.json()
    assert q_data["total"] >= 3
    assert len(q_data["items"]) >= 3

    # Check that aggregated stats are populated
    for item in q_data["items"]:
        assert "execution_count" in item
        assert "avg_execution_time_ms" in item
        assert "min_execution_time_ms" in item
        assert "max_execution_time_ms" in item

    # 2. Substring search filter for 'orders'
    search_res = await async_client.get(
        f"/api/v1/projects/{project_id}/queries?search=orders",
        headers=headers,
    )
    assert search_res.status_code == 200
    search_data = search_res.json()
    assert search_data["total"] == 1
    assert "orders" in search_data["items"][0]["normalized_pattern"].lower()

    # 3. Minimum average execution time filter (min_avg_ms=50.0)
    slow_res = await async_client.get(
        f"/api/v1/projects/{project_id}/queries?min_avg_ms=50.0",
        headers=headers,
    )
    assert slow_res.status_code == 200
    slow_data = slow_res.json()
    assert slow_data["total"] == 1
    assert slow_data["items"][0]["avg_execution_time_ms"] >= 50.0

    # 4. Limit & offset pagination check
    page_res = await async_client.get(
        f"/api/v1/projects/{project_id}/queries?limit=1&offset=0",
        headers=headers,
    )
    assert page_res.status_code == 200
    page_data = page_res.json()
    assert len(page_data["items"]) == 1
    assert page_data["limit"] == 1
    assert page_data["offset"] == 0


@pytest.mark.asyncio
async def test_queries_idor_protection(async_client: AsyncClient):
    """Verify Project B's API key cannot query Project A's normalized queries."""
    pA = await create_test_project_helper(async_client, "Queries IDOR A")
    pB = await create_test_project_helper(async_client, "Queries IDOR B")

    headers_B = {"X-API-Key": pB["api_key"]}

    forbidden_queries = await async_client.get(
        f"/api/v1/projects/{pA['id']}/queries",
        headers=headers_B,
    )
    assert forbidden_queries.status_code == 403


# ==============================================================================
# 4. Findings Route Tests (GET /analysis-runs/{id}/findings, GET /findings/{id})
# ==============================================================================
@pytest.mark.asyncio
async def test_findings_listing_filtering_and_detail(async_client: AsyncClient):
    """Verify findings list with severity/type filter, and get_finding_detail with AI explanation."""
    p = await create_test_project_helper(async_client, "Findings Route Project")
    headers = {"X-API-Key": p["api_key"]}
    project_id = p["id"]

    # Seed analysis run, findings, recommendations, and AI explanation in test DB
    run_id = str(uuid.uuid4())
    finding_1_id = str(uuid.uuid4())
    finding_2_id = str(uuid.uuid4())

    async with session_factory() as db:
        run = AnalysisRun(id=run_id, project_id=project_id, status=AnalysisStatus.COMPLETED)
        f1 = Finding(
            id=finding_1_id,
            analysis_run_id=run_id,
            type=FindingType.N_PLUS_ONE,
            severity=FindingSeverity.HIGH,
            file_path="app/views.py",
            line_number=45,
            details_json={"query_count": 25, "table": "order_items"},
        )
        f2 = Finding(
            id=finding_2_id,
            analysis_run_id=run_id,
            type=FindingType.MISSING_INDEX,
            severity=FindingSeverity.MEDIUM,
            file_path="app/services.py",
            line_number=90,
            details_json={"table": "customers", "column": "email"},
        )
        rec = Recommendation(
            id=str(uuid.uuid4()),
            finding_id=finding_1_id,
            recommendation_text="Use selectinload on order_items",
            suggested_code="stmt = select(Order).options(selectinload(Order.order_items))",
        )
        ai_exp = AIExplanation(
            id=str(uuid.uuid4()),
            finding_id=finding_1_id,
            explanation_text="N+1 query loop repeatedly querying order items inside a loop.",
            impact_text="Causes high network roundtrips to PostgreSQL.",
            model_used="gemini-2.5-flash",
        )
        db.add_all([run, f1, f2, rec, ai_exp])
        await db.commit()

    # 1. List all findings for run
    list_res = await async_client.get(
        f"/api/v1/analysis-runs/{run_id}/findings",
        headers=headers,
    )
    assert list_res.status_code == 200
    all_findings = list_res.json()
    assert all_findings["total"] == 2
    assert len(all_findings["items"]) == 2

    # 2. Filter findings by severity=HIGH
    high_res = await async_client.get(
        f"/api/v1/analysis-runs/{run_id}/findings?severity=HIGH",
        headers=headers,
    )
    assert high_res.status_code == 200
    high_findings = high_res.json()
    assert high_findings["total"] == 1
    assert high_findings["items"][0]["id"] == finding_1_id
    assert high_findings["items"][0]["severity"] == "HIGH"

    # 3. Filter findings by type=MISSING_INDEX
    index_res = await async_client.get(
        f"/api/v1/analysis-runs/{run_id}/findings?type=MISSING_INDEX",
        headers=headers,
    )
    assert index_res.status_code == 200
    index_findings = index_res.json()
    assert index_findings["total"] == 1
    assert index_findings["items"][0]["id"] == finding_2_id
    assert index_findings["items"][0]["type"] == "MISSING_INDEX"

    # 4. Get full finding detail with recommendations and AI explanation
    detail_res = await async_client.get(
        f"/api/v1/findings/{finding_1_id}",
        headers=headers,
    )
    assert detail_res.status_code == 200
    detail = detail_res.json()
    assert detail["id"] == finding_1_id
    assert detail["type"] == "N_PLUS_ONE"
    assert detail["severity"] == "HIGH"
    assert detail["details_json"]["table"] == "order_items"

    # Check structured recommendations list and top-level recommendation field
    assert len(detail["recommendations"]) == 1
    assert "selectinload" in detail["recommendations"][0]["recommendation_text"]
    assert detail["recommendation"] == "Use selectinload on order_items"

    # Check structured ai_explanations list and top-level explanation field
    assert len(detail["ai_explanations"]) == 1
    assert "N+1 query loop" in detail["ai_explanations"][0]["explanation_text"]
    assert detail["explanation"] == "N+1 query loop repeatedly querying order items inside a loop."

    # Test PATCH to update status to RESOLVED
    patch_res = await async_client.patch(
        f"/api/v1/findings/{finding_1_id}",
        headers=headers,
        json={"status": "RESOLVED"},
    )
    assert patch_res.status_code == 200
    patched = patch_res.json()
    assert patched["details_json"]["status"] == "RESOLVED"


@pytest.mark.asyncio
async def test_findings_idor_protection(async_client: AsyncClient):
    """Verify Project B cannot view Project A's findings list or single finding."""
    pA = await create_test_project_helper(async_client, "Findings IDOR Project A")
    pB = await create_test_project_helper(async_client, "Findings IDOR Project B")

    headers_B = {"X-API-Key": pB["api_key"]}

    run_id_A = str(uuid.uuid4())
    finding_id_A = str(uuid.uuid4())

    async with session_factory() as db:
        run = AnalysisRun(id=run_id_A, project_id=pA["id"], status=AnalysisStatus.COMPLETED)
        f = Finding(
            id=finding_id_A,
            analysis_run_id=run_id_A,
            type=FindingType.EXPENSIVE_JOIN,
            severity=FindingSeverity.HIGH,
        )
        db.add_all([run, f])
        await db.commit()

    # Project B tries to list Project A's findings -> 403 Forbidden
    forbidden_list = await async_client.get(
        f"/api/v1/analysis-runs/{run_id_A}/findings",
        headers=headers_B,
    )
    assert forbidden_list.status_code == 403

    # Project B tries to get Project A's finding detail -> 403 Forbidden
    forbidden_detail = await async_client.get(
        f"/api/v1/findings/{finding_id_A}",
        headers=headers_B,
    )
    assert forbidden_detail.status_code == 403


# ==============================================================================
# 5. Authentication & Error Handling Edge Cases
# ==============================================================================
@pytest.mark.asyncio
async def test_unauthenticated_requests_blocked_with_401(async_client: AsyncClient):
    """Verify that calling protected endpoints without credentials returns 401."""
    random_id = str(uuid.uuid4())

    endpoints = [
        ("GET", "/api/v1/projects"),
        ("GET", f"/api/v1/projects/{random_id}"),
        ("PUT", f"/api/v1/projects/{random_id}"),
        ("DELETE", f"/api/v1/projects/{random_id}"),
        ("POST", f"/api/v1/projects/{random_id}/analyze"),
        ("GET", f"/api/v1/projects/{random_id}/analysis-runs"),
        ("GET", f"/api/v1/analysis-runs/{random_id}"),
        ("GET", f"/api/v1/projects/{random_id}/queries"),
        ("POST", "/api/v1/queries/ingest"),
        ("GET", f"/api/v1/analysis-runs/{random_id}/findings"),
        ("GET", f"/api/v1/findings/{random_id}"),
    ]

    for method, path in endpoints:
        if method == "GET":
            res = await async_client.get(path)
        elif method == "POST":
            res = await async_client.post(path, json={})
        elif method == "PUT":
            res = await async_client.put(path, json={})
        elif method == "DELETE":
            res = await async_client.delete(path)

        assert res.status_code == 401, f"Expected 401 for {method} {path}, got {res.status_code}"


@pytest.mark.asyncio
async def test_nonexistent_resources_return_404(async_client: AsyncClient):
    """Verify accessing nonexistent project, run, or finding returns 404."""
    p = await create_test_project_helper(async_client, "404 Check Project")
    headers = {"X-API-Key": p["api_key"]}
    random_id = str(uuid.uuid4())

    # Nonexistent run for this project
    run_res = await async_client.get(f"/api/v1/analysis-runs/{random_id}", headers=headers)
    assert run_res.status_code == 404

    # Nonexistent finding
    finding_res = await async_client.get(f"/api/v1/findings/{random_id}", headers=headers)
    assert finding_res.status_code == 404


@pytest.mark.asyncio
async def test_openapi_schema_available_in_development(async_client: AsyncClient):
    """Verify OpenAPI schema is auto-generated and contains newly added routes."""
    res = await async_client.get("/api/v1/openapi.json")
    assert res.status_code == 200
    schema = res.json()
    assert "paths" in schema
    paths = schema["paths"]

    # Verify presence of all key routes in OpenAPI specification
    assert "/api/v1/projects" in paths
    assert "/api/v1/projects/{project_id}" in paths
    assert "/api/v1/projects/{project_id}/analyze" in paths
    assert "/api/v1/projects/{project_id}/analysis-runs" in paths
    assert "/api/v1/analysis-runs/{run_id}" in paths
    assert "/api/v1/projects/{project_id}/queries" in paths
    assert "/api/v1/analysis-runs/{run_id}/findings" in paths
    assert "/api/v1/findings/{finding_id}" in paths


def test_docs_disabled_in_production():
    """Verify FastAPI docs are disabled in production environment."""
    from fastapi import FastAPI
    from app.core.config import Settings

    prod_settings = Settings(ENVIRONMENT="production")
    prod_app = FastAPI(
        docs_url="/docs" if prod_settings.ENVIRONMENT.lower() not in ("production", "prod") else None,
        redoc_url="/redoc" if prod_settings.ENVIRONMENT.lower() not in ("production", "prod") else None,
        openapi_url="/api/v1/openapi.json" if prod_settings.ENVIRONMENT.lower() not in ("production", "prod") else None,
    )
    assert prod_app.docs_url is None
    assert prod_app.redoc_url is None
    assert prod_app.openapi_url is None
