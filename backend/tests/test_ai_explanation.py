"""Unit and integration tests for AI Explanation Layer (backend/app/ai/)."""

import json
import uuid
import pytest
import httpx
from sqlalchemy import select

from app.ai.explanation import (
    clear_explanation_cache,
    explain_run_findings,
    generate_finding_explanation,
    get_finding_pattern_key,
)
from app.ai.llm_client import (
    LLMAuthError,
    LLMClient,
    LLMClientError,
    LLMRateLimitError,
    LLMResponseFormatError,
    LLMTimeoutError,
)
from app.ai.prompts import (
    EXPLANATION_JSON_SCHEMA,
    SYSTEM_PROMPT,
    build_prompt_for_finding,
    sanitize_finding_data,
    sanitize_value,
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
from tests.conftest import test_db_sessionmaker as session_factory


# ==============================================================================
# 1. LLM Client Unit Tests (Mock HTTP Transports)
# ==============================================================================
class TestLLMClient:
    """Test LLM client network execution, retries, error handling, and JSON parsing."""

    @pytest.mark.asyncio
    async def test_successful_json_chat_completion(self):
        """Verify successful structured response extraction and markdown code fence stripping."""
        expected_json = {
            "explanation": "N+1 query pattern detected on customer orders.",
            "impact": "May increase database latency as order volume grows.",
            "recommendation": "Use eager loading (selectinload) to fetch orders in a single query.",
            "suggested_fix": "stmt = select(Customer).options(selectinload(Customer.orders))",
        }

        mock_response_content = f"```json\n{json.dumps(expected_json)}\n```"

        def handler(request: httpx.Request) -> httpx.Response:
            assert request.url.path == "/v1/chat/completions"
            assert request.headers["authorization"] == "Bearer test-api-key"
            body = json.loads(request.content.decode("utf-8"))
            assert body["model"] == "test-model"
            return httpx.Response(
                200,
                json={
                    "model": "test-model",
                    "choices": [{"message": {"content": mock_response_content}}],
                },
            )

        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as http_client:
            client = LLMClient(
                api_key="test-api-key",
                base_url="https://mock-llm.example.com/v1",
                model="test-model",
                http_client=http_client,
            )
            result = await client.generate_chat_completion(
                messages=[{"role": "user", "content": "Explain issue"}],
                json_mode=True,
            )

            assert result["model"] == "test-model"
            assert result["data"] == expected_json
            assert result["data"]["explanation"] == expected_json["explanation"]

    @pytest.mark.asyncio
    async def test_rate_limit_retry_and_recovery(self):
        """Verify client retries on 429 rate limits and recovers on subsequent success."""
        calls = 0

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal calls
            calls += 1
            if calls == 1:
                return httpx.Response(429, text="Rate limit exceeded")
            return httpx.Response(
                200,
                json={
                    "model": "test-model",
                    "choices": [{"message": {"content": '{"explanation": "recovered"}'}}],
                },
            )

        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as http_client:
            client = LLMClient(
                api_key="test-key",
                base_url="https://mock-llm.example.com/v1",
                max_retries=2,
                http_client=http_client,
            )
            result = await client.generate_chat_completion(
                messages=[{"role": "user", "content": "test"}],
                json_mode=True,
            )
            assert calls == 2
            assert result["data"]["explanation"] == "recovered"

    @pytest.mark.asyncio
    async def test_exhausted_rate_limit_raises_error(self):
        """Verify exhausting retries on 429 raises LLMRateLimitError."""
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(429, text="Rate limit exceeded")

        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as http_client:
            client = LLMClient(
                api_key="test-key",
                base_url="https://mock-llm.example.com/v1",
                max_retries=1,
                http_client=http_client,
            )
            with pytest.raises(LLMRateLimitError) as exc_info:
                await client.generate_chat_completion(
                    messages=[{"role": "user", "content": "test"}],
                )
            assert "Rate limit exceeded" in str(exc_info.value)

    @pytest.mark.asyncio
    async def test_auth_error_raises_llm_auth_error(self):
        """Verify 401/403 status raises LLMAuthError immediately without retrying."""
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(401, text="Invalid API key")

        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as http_client:
            client = LLMClient(
                api_key="bad-key",
                base_url="https://mock-llm.example.com/v1",
                http_client=http_client,
            )
            with pytest.raises(LLMAuthError) as exc_info:
                await client.generate_chat_completion(
                    messages=[{"role": "user", "content": "test"}],
                )
            assert "authentication failed" in str(exc_info.value).lower()

    @pytest.mark.asyncio
    async def test_invalid_json_raises_response_format_error(self):
        """Verify non-JSON response in json_mode raises LLMResponseFormatError."""
        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "choices": [{"message": {"content": "This is plain text, not JSON."}}],
                },
            )

        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as http_client:
            client = LLMClient(
                api_key="test-key",
                base_url="https://mock-llm.example.com/v1",
                http_client=http_client,
            )
            with pytest.raises(LLMResponseFormatError) as exc_info:
                await client.generate_chat_completion(
                    messages=[{"role": "user", "content": "test"}],
                    json_mode=True,
                )
            assert "Failed to parse LLM JSON response" in str(exc_info.value)


# ==============================================================================
# 2. Prompts & Security Sanitization Tests
# ==============================================================================
class TestPromptsAndSanitization:
    """Test security redaction of credentials, PII, and structured prompt assembly."""

    def test_sanitize_value_credentials_and_pii(self):
        """Verify credentials, tokens, emails, cards, and sensitive keys are redacted."""
        raw = {
            "db_password": "supersecretpassword123",
            "postgres_connection_config": {"host": "db.prod.internal", "password": "123"},
            "user_email": "john.doe@company.com",
            "card_number": "4111 2222 3333 4444",
            "auth_token": "eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.do_not_leak",
            "safe_metric": 42.5,
        }
        sanitized = sanitize_value(raw)
        assert sanitized["db_password"] == "[REDACTED_SECRET]"
        assert "postgres_connection_config" not in sanitized  # Sensitive nested dict omitted
        assert sanitized["user_email"] == "[REDACTED_EMAIL]"
        assert sanitized["card_number"] == "[REDACTED_CARD]"
        assert sanitized["auth_token"] == "[REDACTED_SECRET]"
        assert sanitized["safe_metric"] == 42.5

    def test_sanitize_finding_data_prefers_normalized_pattern(self):
        """Verify raw SQL with literals is replaced with normalized pattern."""
        finding = Finding(
            id="f-1",
            analysis_run_id="run-1",
            type=FindingType.N_PLUS_ONE,
            severity=FindingSeverity.HIGH,
            file_path="app/views.py",
            line_number=10,
            details_json={
                "raw_example": "SELECT * FROM users WHERE email = 'secret@corp.com'",
                "normalized_pattern": "SELECT * FROM users WHERE email = ?",
                "occurrences": 15,
            },
        )
        data = sanitize_finding_data(finding)
        assert data["finding_type"] == "N_PLUS_ONE"
        assert data["file_path"] == "app/views.py"
        # The literal raw_example was replaced by normalized pattern
        assert data["details"]["raw_example"] == "SELECT * FROM users WHERE email = ?"
        assert "secret@corp.com" not in json.dumps(data)

    def test_build_prompt_system_and_guidance(self):
        """Verify system prompt and schema guidance conform to design requirements."""
        finding = Finding(
            id="f-2",
            analysis_run_id="run-1",
            type=FindingType.DEADLOCK_RISK,
            severity=FindingSeverity.HIGH,
            details_json={"resource_x": "users", "resource_y": "orders"},
        )
        messages = build_prompt_for_finding(finding)
        assert len(messages) == 2
        sys_msg = messages[0]["content"]
        user_msg = messages[1]["content"]

        # Assert system prompt requirements
        assert "senior database performance engineer" in sys_msg
        assert "simple, clear language" in sys_msg
        assert "'may'/'could'/'risk'" in sys_msg
        assert "never assume or invent anything" in sys_msg

        # Assert deadlock prompt guidance enforces Section 30
        assert "potential risk of deadlock" in user_msg
        assert "NEVER say 'deadlock will occur'" in user_msg


# ==============================================================================
# 3. Explanation Pipeline & Caching Tests
# ==============================================================================
class TestExplanationPipelineAndCaching:
    """Test generate_finding_explanation, in-memory caching, and database persistence."""

    @pytest.fixture(autouse=True)
    def clean_cache(self):
        clear_explanation_cache()
        yield
        clear_explanation_cache()

    @pytest.mark.asyncio
    async def test_generate_and_persist_explanation(self):
        """Verify generating explanation creates AIExplanation and updates Recommendation."""
        run_id = str(uuid.uuid4())
        project_id = str(uuid.uuid4())
        finding_id = str(uuid.uuid4())

        llm_called = 0
        expected_response = {
            "explanation": "Missing index on users.status causes sequential scan.",
            "impact": "May cause query latency to scale linearly O(N) as table cardinality grows.",
            "recommendation": "Add a btree index on users(status).",
            "suggested_fix": "CREATE INDEX idx_users_status ON users (status);",
        }

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal llm_called
            llm_called += 1
            return httpx.Response(
                200,
                json={
                    "model": "gpt-4o-mini",
                    "choices": [{"message": {"content": json.dumps(expected_response)}}],
                },
            )

        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as http_client:
            client = LLMClient(
                api_key="test-key",
                base_url="https://mock-llm.example.com/v1",
                model="gpt-4o-mini",
                http_client=http_client,
            )

            async with session_factory() as db:
                project = Project(id=project_id, name="AI Project")
                run = AnalysisRun(id=run_id, project_id=project_id, status=AnalysisStatus.RUNNING)
                finding = Finding(
                    id=finding_id,
                    analysis_run_id=run_id,
                    type=FindingType.MISSING_INDEX,
                    severity=FindingSeverity.HIGH,
                    details_json={
                        "table_name": "users",
                        "column_name": "status",
                        "normalized_pattern": "SELECT * FROM users WHERE status = ?",
                    },
                )
                db.add_all([project, run, finding])
                await db.commit()

                # First call: cache miss -> calls LLM
                ai_exp = await generate_finding_explanation(
                    finding=finding,
                    db=db,
                    llm_client=client,
                    use_cache=True,
                )

                assert llm_called == 1
                assert ai_exp.finding_id == finding_id
                assert ai_exp.explanation_text == expected_response["explanation"]
                assert ai_exp.impact_text == expected_response["impact"]
                assert ai_exp.model_used == "gpt-4o-mini"

                # Verify Recommendation was created/updated in DB
                rec_stmt = select(Recommendation).where(Recommendation.finding_id == finding_id)
                rec = (await db.execute(rec_stmt)).scalar_one()
                assert rec.recommendation_text == expected_response["recommendation"]
                assert rec.suggested_code == expected_response["suggested_fix"]

    @pytest.mark.asyncio
    async def test_cost_control_cache_reuse(self):
        """CRITICAL REQUIREMENT: Duplicate finding pattern reuses cached explanation without calling LLM."""
        run_id = str(uuid.uuid4())
        project_id = str(uuid.uuid4())
        f1_id = str(uuid.uuid4())
        f2_id = str(uuid.uuid4())

        llm_called = 0
        expected_response = {
            "explanation": "Repeated execution of site_settings query in single transaction.",
            "impact": "May waste database CPU on redundant read round-trips.",
            "recommendation": "Cache settings in-memory at the application or request layer.",
            "suggested_fix": "# @cache_for_request\ndef get_settings(): ...",
        }

        def handler(request: httpx.Request) -> httpx.Response:
            nonlocal llm_called
            llm_called += 1
            return httpx.Response(
                200,
                json={
                    "model": "gpt-4o-mini",
                    "choices": [{"message": {"content": json.dumps(expected_response)}}],
                },
            )

        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as http_client:
            client = LLMClient(
                api_key="test-key",
                base_url="https://mock-llm.example.com/v1",
                model="gpt-4o-mini",
                http_client=http_client,
            )

            async with session_factory() as db:
                project = Project(id=project_id, name="Cache Test Project")
                run = AnalysisRun(id=run_id, project_id=project_id, status=AnalysisStatus.RUNNING)

                # Two separate findings with the exact same normalized query pattern
                f1 = Finding(
                    id=f1_id,
                    analysis_run_id=run_id,
                    type=FindingType.REPEATED_QUERY,
                    severity=FindingSeverity.MEDIUM,
                    details_json={"normalized_pattern": "SELECT * FROM site_settings WHERE key = ?"},
                )
                f2 = Finding(
                    id=f2_id,
                    analysis_run_id=run_id,
                    type=FindingType.REPEATED_QUERY,
                    severity=FindingSeverity.MEDIUM,
                    details_json={"normalized_pattern": "SELECT * FROM site_settings WHERE key = ?"},
                )
                db.add_all([project, run, f1, f2])
                await db.commit()

                # Call 1: Cache miss
                exp1 = await generate_finding_explanation(finding=f1, db=db, llm_client=client)
                assert llm_called == 1
                assert exp1.explanation_text == expected_response["explanation"]

                # Call 2: Cache hit! Must NOT call LLM again!
                exp2 = await generate_finding_explanation(finding=f2, db=db, llm_client=client)
                assert llm_called == 1  # Still 1!
                assert exp2.explanation_text == expected_response["explanation"]
                assert "cached" in exp2.model_used.lower()

    @pytest.mark.asyncio
    async def test_explain_run_findings_batch(self):
        """Verify explain_run_findings processes all findings in a run."""
        run_id = str(uuid.uuid4())
        project_id = str(uuid.uuid4())

        def handler(request: httpx.Request) -> httpx.Response:
            return httpx.Response(
                200,
                json={
                    "model": "gpt-4o-mini",
                    "choices": [
                        {
                            "message": {
                                "content": json.dumps(
                                    {
                                        "explanation": "Batch explanation generated.",
                                        "impact": "Potential latency impact.",
                                        "recommendation": "Apply recommended index or refactor.",
                                        "suggested_fix": None,
                                    }
                                )
                            }
                        }
                    ],
                },
            )

        transport = httpx.MockTransport(handler)
        async with httpx.AsyncClient(transport=transport) as http_client:
            client = LLMClient(
                api_key="test-key",
                base_url="https://mock-llm.example.com/v1",
                http_client=http_client,
            )

            async with session_factory() as db:
                project = Project(id=project_id, name="Batch Test Project")
                run = AnalysisRun(id=run_id, project_id=project_id, status=AnalysisStatus.RUNNING)
                f1 = Finding(
                    id=str(uuid.uuid4()),
                    analysis_run_id=run_id,
                    type=FindingType.EXCESSIVE_FETCH,
                    severity=FindingSeverity.LOW,
                    details_json={"normalized_pattern": "SELECT * FROM wide_table"},
                )
                f2 = Finding(
                    id=str(uuid.uuid4()),
                    analysis_run_id=run_id,
                    type=FindingType.LONG_TRANSACTION,
                    severity=FindingSeverity.HIGH,
                    details_json={"normalized_pattern": "tx-flow-1"},
                )
                db.add_all([project, run, f1, f2])
                await db.commit()

                exps = await explain_run_findings(analysis_run_id=run_id, db=db, llm_client=client)
                assert len(exps) == 2
                for exp in exps:
                    assert exp.explanation_text == "Batch explanation generated."
