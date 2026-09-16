"""Tests for Authentication System: API keys, JWT login, rate limiting, and input validation."""

import pytest
from httpx import AsyncClient
from sqlalchemy import text

from tests.conftest import test_db_engine


@pytest.mark.asyncio
async def test_user_registration_and_password_hashing(async_client: AsyncClient):
    """Verify user registration hashes password with bcrypt and returns public profile."""
    payload = {
        "email": "lead.dev@example.com",
        "password": "SecurePassword123!",
    }
    response = await async_client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 201
    data = response.json()
    assert data["email"] == "lead.dev@example.com"
    assert "password" not in data
    assert "hashed_password" not in data
    assert data["is_active"] is True

    # Inspect database directly to ensure raw password is not stored
    async with test_db_engine.connect() as conn:
        result = await conn.execute(
            text("SELECT hashed_password FROM users WHERE email = :email"),
            {"email": "lead.dev@example.com"},
        )
        row = result.fetchone()
        assert row is not None
        hashed_pw = row[0]
        assert "SecurePassword123!" not in hashed_pw
        assert hashed_pw.startswith("$2b$") or hashed_pw.startswith("$2a$")


@pytest.mark.asyncio
async def test_duplicate_user_registration_rejected(async_client: AsyncClient):
    """Verify duplicate email registration is rejected with 400."""
    payload = {"email": "duplicate@example.com", "password": "Password123!"}
    res1 = await async_client.post("/api/v1/auth/register", json=payload)
    assert res1.status_code == 201

    res2 = await async_client.post("/api/v1/auth/register", json=payload)
    assert res2.status_code == 400
    assert "already exists" in res2.json()["detail"]


@pytest.mark.asyncio
async def test_input_validation_forbids_extra_fields(async_client: AsyncClient):
    """Verify schemas strictly reject unrecognized extra fields (extra='forbid')."""
    payload = {
        "email": "attacker@example.com",
        "password": "Password123!",
        "admin": True, # Extra forbidden field!
        "role": "superuser", # Extra forbidden field!
    }
    response = await async_client.post("/api/v1/auth/register", json=payload)
    assert response.status_code == 422
    data = response.json()
    assert "Request validation failed" in data["detail"]
    field_errors = [err.get("loc", [])[-1] for err in data.get("errors", [])]
    assert "admin" in field_errors or "role" in field_errors


@pytest.mark.asyncio
async def test_login_success_and_httponly_refresh_cookie(async_client: AsyncClient):
    """Verify login issues access token and sets httpOnly refresh token cookie."""
    # 1. Register user
    reg_payload = {"email": "dashboard.user@example.com", "password": "StrongPassword123!"}
    await async_client.post("/api/v1/auth/register", json=reg_payload)

    # 2. Login
    login_payload = {"email": "dashboard.user@example.com", "password": "StrongPassword123!"}
    response = await async_client.post("/api/v1/auth/login", json=login_payload)
    assert response.status_code == 200
    data = response.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"
    assert data["expires_in"] == 900 # 15 minutes

    # 3. Check httpOnly refresh cookie
    cookie_header = response.headers.get("set-cookie", "")
    assert "refresh_token=" in cookie_header
    assert "httponly" in cookie_header.lower()


@pytest.mark.asyncio
async def test_login_invalid_credentials(async_client: AsyncClient):
    """Verify login fails with 401 on wrong password."""
    reg_payload = {"email": "valid@example.com", "password": "CorrectPassword123!"}
    await async_client.post("/api/v1/auth/register", json=reg_payload)

    response = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "valid@example.com", "password": "WrongPassword123!"}
    )
    assert response.status_code == 401
    assert "Invalid email or password" in response.json()["detail"]


@pytest.mark.asyncio
async def test_refresh_token_exchange(async_client: AsyncClient):
    """Verify exchanging refresh token for a new access token."""
    # Register & Login
    await async_client.post(
        "/api/v1/auth/register",
        json={"email": "refresh.test@example.com", "password": "Password123!"}
    )
    login_res = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "refresh.test@example.com", "password": "Password123!"}
    )
    refresh_cookie = login_res.cookies.get("refresh_token")
    assert refresh_cookie is not None

    # Call /refresh with cookie on client
    async_client.cookies.set("refresh_token", refresh_cookie)
    refresh_res = await async_client.post("/api/v1/auth/refresh")
    async_client.cookies.delete("refresh_token")
    assert refresh_res.status_code == 200
    data = refresh_res.json()
    assert "access_token" in data
    assert data["token_type"] == "bearer"


@pytest.mark.asyncio
async def test_protected_route_me(async_client: AsyncClient):
    """Verify /auth/me returns authenticated user details via Bearer JWT."""
    # Register & Login
    await async_client.post(
        "/api/v1/auth/register",
        json={"email": "profile.user@example.com", "password": "Password123!"}
    )
    login_res = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "profile.user@example.com", "password": "Password123!"}
    )
    access_token = login_res.json()["access_token"]

    # 1. Access with valid token
    me_res = await async_client.get(
        "/api/v1/auth/me",
        headers={"Authorization": f"Bearer {access_token}"}
    )
    assert me_res.status_code == 200
    assert me_res.json()["email"] == "profile.user@example.com"

    # 2. Access with missing / invalid token
    unauth_res = await async_client.get("/api/v1/auth/me")
    assert unauth_res.status_code == 401


@pytest.mark.asyncio
async def test_project_creation_and_one_time_api_key(async_client: AsyncClient):
    """Verify project creation returns plaintext API key once and stores only bcrypt hash."""
    project_payload = {
        "name": "Acme Payments Service",
        "description": "Handles payment gateway transactions",
        "postgres_connection_config": {
            "host": "postgres-prod.internal",
            "port": 5432,
            "database": "payments_db",
            "user": "analyzer_ro",
            "password": "SecretPassword99!",
        },
    }

    create_res = await async_client.post("/api/v1/projects", json=project_payload)
    assert create_res.status_code == 201
    data = create_res.json()
    assert data["name"] == "Acme Payments Service"
    assert "api_key" in data
    raw_api_key = data["api_key"]
    project_id = data["id"]
    assert raw_api_key.startswith(f"dba_{project_id}_")

    # Verify database stores only hash and encrypted config
    async with test_db_engine.connect() as conn:
        result = await conn.execute(
            text("SELECT api_key_hash, postgres_connection_config FROM projects WHERE id = :id"),
            {"id": project_id},
        )
        row = result.fetchone()
        assert row is not None
        api_key_hash = row[0]
        encrypted_conn = row[1]
        # Raw API key and target DB password must NEVER be in plaintext in DB
        assert raw_api_key not in api_key_hash
        assert api_key_hash.startswith("$2b$") or api_key_hash.startswith("$2a$")
        assert "SecretPassword99!" not in encrypted_conn

    # Verify project listing never leaks API key or hash (requires authenticated actor)
    list_res = await async_client.get(
        "/api/v1/projects",
        headers={"X-API-Key": raw_api_key}
    )
    assert list_res.status_code == 200
    list_data = list_res.json()
    projects_list = list_data["items"] if isinstance(list_data, dict) and "items" in list_data else list_data
    assert any(p["id"] == project_id for p in projects_list)
    for p in projects_list:
        assert "api_key" not in p
        assert "api_key_hash" not in p


@pytest.mark.asyncio
async def test_project_api_key_authentication(async_client: AsyncClient):
    """Verify X-API-Key header authenticates project for CLI / SDK requests."""
    # 1. Create project
    create_res = await async_client.post(
        "/api/v1/projects",
        json={"name": "Auth Test Project"}
    )
    assert create_res.status_code == 201
    raw_api_key = create_res.json()["api_key"]
    project_id = create_res.json()["id"]

    # 2. Call protected endpoint with valid API key
    auth_res = await async_client.get(
        "/api/v1/projects/verify-auth",
        headers={"X-API-Key": raw_api_key}
    )
    assert auth_res.status_code == 200
    data = auth_res.json()
    assert data["status"] == "authenticated"
    assert data["project_id"] == project_id

    # 3. Call with invalid API key
    invalid_res = await async_client.get(
        "/api/v1/projects/verify-auth",
        headers={"X-API-Key": "dba_invalid_key_12345"}
    )
    assert invalid_res.status_code == 401

    # 4. Call without API key header
    missing_res = await async_client.get("/api/v1/projects/verify-auth")
    assert missing_res.status_code == 401


@pytest.mark.asyncio
async def test_login_rate_limiting(async_client: AsyncClient):
    """Verify rate limiter blocks brute-force login attempts (5 attempts/min)."""
    # 5 failed attempts are allowed
    for _ in range(5):
        res = await async_client.post(
            "/api/v1/auth/login",
            json={"email": "attacker@example.com", "password": "WrongPassword123!"}
        )
        assert res.status_code in (401, 429)

    # The 6th request must be blocked by rate limiting with HTTP 429 Too Many Requests
    blocked_res = await async_client.post(
        "/api/v1/auth/login",
        json={"email": "attacker@example.com", "password": "WrongPassword123!"}
    )
    assert blocked_res.status_code == 429

