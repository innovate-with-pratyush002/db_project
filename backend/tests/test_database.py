"""Tests for SQLAlchemy models, async session, and credential encryption."""

import uuid
import pytest
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.security import (
    decrypt_json,
    decrypt_string,
    encrypt_json,
    encrypt_string,
    generate_fernet_key,
)
from app.database.base import Base
from app.database.models import (
    AIExplanation,
    AnalysisRun,
    AnalysisStatus,
    Finding,
    FindingSeverity,
    FindingType,
    Project,
    Query,
    QueryExecution,
    Recommendation,
)


# Test database engine using async SQLite in memory
test_sqlite_engine = create_async_engine("sqlite+aiosqlite:///:memory:", echo=False)
async_test_session_factory = async_sessionmaker(
    bind=test_sqlite_engine,
    class_=AsyncSession,
    expire_on_commit=False,
    autoflush=False,
)


@pytest.fixture(autouse=True)
async def setup_test_db():
    """Create all tables in memory before each test and drop them after."""
    async with test_sqlite_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    yield
    async with test_sqlite_engine.begin() as conn:
        await conn.run_sync(Base.metadata.drop_all)


def test_fernet_encryption_helpers():
    """Verify encryption and decryption of strings and json dictionaries."""
    key = generate_fernet_key()
    original_text = "super_secret_password_123"

    ciphertext = encrypt_string(original_text, key=key)
    assert ciphertext != original_text
    assert original_text not in ciphertext

    decrypted_text = decrypt_string(ciphertext, key=key)
    assert decrypted_text == original_text

    # Dict JSON encryption
    config_dict = {
        "host": "production-db.internal",
        "port": 5432,
        "user": "app_user",
        "password": "p@ssword_with_special_chars!",
        "database": "customers_db",
    }
    encrypted_json = encrypt_json(config_dict, key=key)
    assert "p@ssword" not in encrypted_json

    decrypted_dict = decrypt_json(encrypted_json, key=key)
    assert decrypted_dict == config_dict


@pytest.mark.asyncio
async def test_models_persisted_with_encrypted_credentials_at_rest():
    """Verify target database credentials are encrypted at rest and transparently decrypted on read."""
    sample_connection_config = {
        "host": "target-pg.internal",
        "port": 5432,
        "database": "ecommerce_app",
        "user": "readonly_analyzer",
        "password": "top_secret_db_password_never_commit",
    }

    async with async_test_session_factory() as session:
        project = Project(
            id=str(uuid.uuid4()),
            name="E-Commerce API",
            description="Production store backend",
            postgres_connection_config=sample_connection_config,
            api_key_hash="hashed_api_key_123",
            owner_id="team_lead",
        )
        session.add(project)
        await session.commit()
        project_id = project.id

    # 1. Inspect raw stored SQL value to ensure it is encrypted at rest
    async with test_sqlite_engine.connect() as conn:
        raw_result = await conn.execute(
            text("SELECT postgres_connection_config FROM projects WHERE id = :id"),
            {"id": project_id},
        )
        raw_row = raw_result.fetchone()
        assert raw_row is not None
        raw_ciphertext = raw_row[0]
        # Plaintext password and host must NEVER appear in the raw column data
        assert "top_secret_db_password_never_commit" not in raw_ciphertext
        assert "target-pg.internal" not in raw_ciphertext
        assert "ecommerce_app" not in raw_ciphertext

    # 2. Fetch through SQLAlchemy ORM session and verify transparent decryption
    async with async_test_session_factory() as session:
        fetched_project = await session.get(Project, project_id)
        assert fetched_project is not None
        assert fetched_project.name == "E-Commerce API"
        assert fetched_project.postgres_connection_config == sample_connection_config
        assert (
            fetched_project.postgres_connection_config["password"]
            == "top_secret_db_password_never_commit"
        )


@pytest.mark.asyncio
async def test_full_cascade_delete_hierarchy():
    """Verify cascading deletes from Project -> Run -> Finding -> Recommendation/AIExplanation."""
    async with async_test_session_factory() as session:
        # Create Project
        project = Project(name="Cascade Test Project")
        session.add(project)
        await session.flush()

        # Create Analysis Run
        run = AnalysisRun(
            project_id=project.id,
            status=AnalysisStatus.COMPLETED,
            total_queries_analyzed=42,
            health_score=85.5,
        )
        session.add(run)
        await session.flush()

        # Create Query
        query = Query(
            project_id=project.id,
            normalized_pattern="SELECT * FROM users WHERE id = $1",
            raw_example="SELECT * FROM users WHERE id = 10",
        )
        session.add(query)
        await session.flush()

        # Create Query Execution
        execution = QueryExecution(
            query_id=query.id,
            analysis_run_id=run.id,
            execution_time_ms=12.4,
            call_location_file="app/users.py",
            call_location_line=45,
        )
        session.add(execution)

        # Create Finding
        finding = Finding(
            analysis_run_id=run.id,
            type=FindingType.N_PLUS_ONE,
            severity=FindingSeverity.HIGH,
            file_path="app/users.py",
            line_number=45,
            details_json={"iteration_count": 50},
        )
        session.add(finding)
        await session.flush()

        # Create Recommendation & AI Explanation
        rec = Recommendation(
            finding_id=finding.id,
            recommendation_text="Use joinedload to eager load user profiles",
            suggested_code="select(User).options(joinedload(User.profile))",
        )
        explanation = AIExplanation(
            finding_id=finding.id,
            explanation_text="This N+1 query loop issues 50 separate SQL queries inside a loop.",
            impact_text="Increases response latency by ~250ms under load.",
            model_used="gemini-1.5-flash",
        )
        session.add_all([rec, explanation])
        await session.commit()

        # Verify all entities were created
        assert (await session.scalar(select(Project).where(Project.id == project.id))) is not None
        assert (await session.scalar(select(AnalysisRun).where(AnalysisRun.id == run.id))) is not None
        assert (await session.scalar(select(Finding).where(Finding.id == finding.id))) is not None
        assert (await session.scalar(select(Recommendation).where(Recommendation.finding_id == finding.id))) is not None
        assert (await session.scalar(select(AIExplanation).where(AIExplanation.finding_id == finding.id))) is not None

        # Delete the root Project
        await session.delete(project)
        await session.commit()

        # Verify CASCADE cleanup of runs, queries, executions, findings, and explanations
        assert (await session.scalar(select(AnalysisRun).where(AnalysisRun.project_id == project.id))) is None
        assert (await session.scalar(select(Query).where(Query.project_id == project.id))) is None
        assert (await session.scalar(select(Finding).where(Finding.analysis_run_id == run.id))) is None
        assert (await session.scalar(select(Recommendation).where(Recommendation.finding_id == finding.id))) is None
        assert (await session.scalar(select(AIExplanation).where(AIExplanation.finding_id == finding.id))) is None
