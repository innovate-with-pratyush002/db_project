"""AI Finding Explanation and Remediation Pipeline with Cost Control Caching.

Takes deterministic performance findings, builds security-sanitized structured prompts,
queries an OpenAI-compatible LLM client, parses structured JSON outputs, and persists
explanations into `ai_explanations` and `recommendations` database tables.

Cost Control & Rate Limiting:
Implements a two-tier cache (in-memory + database lookup) keyed by:
`(finding_type, normalized_pattern)`.
If an identical finding pattern has already been explained, reuses the cached explanation
without making redundant external LLM API calls.
"""

from __future__ import annotations

import logging
import uuid
from typing import Any, Sequence

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.ai.llm_client import LLMClient
from app.ai.prompts import build_prompt_for_finding
from app.database.models import AIExplanation, Finding, Recommendation

logger = logging.getLogger("app.ai.explanation")

# In-memory LRU/dict cache for duplicate pattern explanations during runtime
# Key: (finding_type: str, pattern: str) -> Value: dict[str, str]
_IN_MEMORY_EXPLANATION_CACHE: dict[tuple[str, str], dict[str, Any]] = {}


def get_finding_pattern_key(finding: Finding) -> tuple[str, str]:
    """Extract a stable cache key based on finding type and normalized query pattern."""
    f_type = finding.type.value if hasattr(finding.type, "value") else str(finding.type)
    details = finding.details_json or {}

    # Extract stable pattern or resource identifier
    pattern = (
        details.get("normalized_pattern")
        or details.get("child_pattern")
        or details.get("raw_example")
        or details.get("query")
        or details.get("table_name")
        or (f"{details.get('resource_x')}->{details.get('resource_y')}" if details.get("resource_x") else "")
        or str(finding.file_path or "generic")
    )
    return (f_type, pattern)


def clear_explanation_cache() -> None:
    """Clear in-memory explanation cache (useful for test isolation)."""
    _IN_MEMORY_EXPLANATION_CACHE.clear()


# ==============================================================================
# Explanation Generation Service
# ==============================================================================
async def generate_finding_explanation(
    finding: Finding,
    db: AsyncSession,
    llm_client: LLMClient | None = None,
    use_cache: bool = True,
    auto_commit: bool = True,
) -> AIExplanation:
    """Generate or retrieve a cached explanation for a single finding.

    Args:
        finding: Target Finding model instance.
        db: Active SQLAlchemy AsyncSession.
        llm_client: Optional preconfigured LLMClient instance.
        use_cache: Whether to check and populate the explanation cache.
        auto_commit: Whether to commit changes to the database.

    Returns:
        Persisted AIExplanation model instance.
    """
    client = llm_client or LLMClient()
    cache_key = get_finding_pattern_key(finding)

    explanation_data: dict[str, Any] | None = None
    model_used = client.model

    # 1. Tier 1 Cache: In-Memory Lookup
    if use_cache and cache_key in _IN_MEMORY_EXPLANATION_CACHE:
        logger.info("Reusing in-memory cached AI explanation for %s", cache_key)
        explanation_data = _IN_MEMORY_EXPLANATION_CACHE[cache_key]
        model_used = f"{client.model} (cached-mem)"

    # 2. Tier 2 Cache: Database Lookup (Prior Runs for same pattern)
    if use_cache and explanation_data is None:
        db_cache_stmt = (
            select(AIExplanation, Recommendation)
            .join(Finding, AIExplanation.finding_id == Finding.id)
            .outerjoin(Recommendation, Recommendation.finding_id == Finding.id)
            .where(Finding.type == finding.type)
            .order_by(AIExplanation.generated_at.desc())
            .limit(10)
        )
        candidates = (await db.execute(db_cache_stmt)).all()
        for exp_cand, rec_cand in candidates:
            # Check if candidate finding matches the pattern
            cand_finding_stmt = select(Finding).where(Finding.id == exp_cand.finding_id)
            cand_f = (await db.execute(cand_finding_stmt)).scalar_one_or_none()
            if cand_f and get_finding_pattern_key(cand_f) == cache_key:
                logger.info("Reusing database cached AI explanation for %s", cache_key)
                explanation_data = {
                    "explanation": exp_cand.explanation_text,
                    "impact": exp_cand.impact_text,
                    "recommendation": rec_cand.recommendation_text if rec_cand else "",
                    "suggested_fix": rec_cand.suggested_code if rec_cand else None,
                }
                model_used = f"{exp_cand.model_used or client.model} (cached-db)"
                _IN_MEMORY_EXPLANATION_CACHE[cache_key] = explanation_data
                break

    # 3. Cache Miss: Execute LLM Call
    if explanation_data is None:
        logger.info("Calling LLM for finding %s (%s)...", finding.id, cache_key)
        messages = build_prompt_for_finding(finding)
        llm_response = await client.generate_chat_completion(
            messages=messages,
            json_mode=True,
            temperature=0.2,
        )
        parsed = llm_response.get("data")
        if not isinstance(parsed, dict):
            parsed = {"explanation": str(parsed), "impact": "", "recommendation": ""}

        explanation_data = {
            "explanation": parsed.get("explanation", "Performance finding analysis generated by AI."),
            "impact": parsed.get("impact", "Potential latency degradation under higher data volume."),
            "recommendation": parsed.get("recommendation", "Review query indexes and access patterns."),
            "suggested_fix": parsed.get("suggested_fix"),
        }
        model_used = llm_response.get("model", client.model)

        if use_cache:
            _IN_MEMORY_EXPLANATION_CACHE[cache_key] = explanation_data

    # 4. Persist AIExplanation
    ai_explanation = AIExplanation(
        id=str(uuid.uuid4()),
        finding_id=finding.id,
        explanation_text=explanation_data["explanation"],
        impact_text=explanation_data.get("impact"),
        model_used=model_used,
    )
    db.add(ai_explanation)

    # 5. Persist or Update Recommendation
    rec_text = explanation_data.get("recommendation")
    sugg_code = explanation_data.get("suggested_fix")

    if rec_text:
        # Check if recommendation already exists for this finding
        rec_stmt = select(Recommendation).where(Recommendation.finding_id == finding.id)
        existing_rec = (await db.execute(rec_stmt)).scalar_one_or_none()

        if existing_rec:
            existing_rec.recommendation_text = rec_text
            if sugg_code:
                existing_rec.suggested_code = sugg_code
        else:
            new_rec = Recommendation(
                id=str(uuid.uuid4()),
                finding_id=finding.id,
                recommendation_text=rec_text,
                suggested_code=sugg_code,
            )
            db.add(new_rec)

    await db.flush()
    if auto_commit:
        await db.commit()
        await db.refresh(ai_explanation)

    return ai_explanation


# ==============================================================================
# Batch Explanation Service
# ==============================================================================
async def explain_run_findings(
    analysis_run_id: str,
    db: AsyncSession,
    llm_client: LLMClient | None = None,
    auto_commit: bool = True,
) -> list[AIExplanation]:
    """Generate structured AI explanations for all findings in an analysis run with caching."""
    findings_stmt = select(Finding).where(Finding.analysis_run_id == analysis_run_id)
    findings = list((await db.execute(findings_stmt)).scalars().all())
    if not findings:
        return []

    client = llm_client or LLMClient()
    explanations: list[AIExplanation] = []

    for f in findings:
        exp = await generate_finding_explanation(
            finding=f,
            db=db,
            llm_client=client,
            use_cache=True,
            auto_commit=False,
        )
        explanations.append(exp)

    if auto_commit:
        await db.commit()

    return explanations
