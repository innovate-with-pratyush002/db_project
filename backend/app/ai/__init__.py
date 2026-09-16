"""LLM clients, prompt templates, and explanation generator."""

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
)

__all__ = [
    "LLMClient",
    "LLMClientError",
    "LLMAuthError",
    "LLMRateLimitError",
    "LLMTimeoutError",
    "LLMResponseFormatError",
    "SYSTEM_PROMPT",
    "EXPLANATION_JSON_SCHEMA",
    "build_prompt_for_finding",
    "sanitize_finding_data",
    "generate_finding_explanation",
    "explain_run_findings",
    "get_finding_pattern_key",
    "clear_explanation_cache",
]
