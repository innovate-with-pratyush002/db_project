"""Structured Prompt Templates and Security Sanitizer for AI Explanations.

1. System Prompt:
   Enforces persona of a senior database performance engineer who explains concepts
   to junior developers in simple, clear language with strict Section 30 non-deterministic
   probabilistic phrasing ('may', 'could', 'risk') and zero assumptions outside evidence.

2. Output Format:
   Strict JSON schema requesting:
   - explanation (clear breakdown of what is happening)
   - impact (potential performance risk at scale)
   - recommendation (clear, actionable remediation steps)
   - suggested_fix (optional code/query refactoring or DDL snippet)

3. Security Sanitizer:
   Never sends credentials, connection parameters, raw PII, or unmasked SQL literals to the LLM.
"""

from __future__ import annotations

import copy
import json
import re
from typing import Any

from app.database.models import Finding, FindingType

# ==============================================================================
# 1. System Prompt & JSON Output Schema
# ==============================================================================
SYSTEM_PROMPT = (
    "You are a senior database performance engineer who explains things to junior developers "
    "in simple, clear language. Never claim guaranteed future outcomes, always use 'may'/'could'/"
    "'risk' language. Only explain based on the given evidence, never assume or invent anything."
)

EXPLANATION_JSON_SCHEMA = {
    "type": "object",
    "properties": {
        "explanation": {
            "type": "string",
            "description": "Simple, clear explanation of the issue based strictly on the evidence.",
        },
        "impact": {
            "type": "string",
            "description": "Potential performance impact using 'may'/'could'/'risk' language.",
        },
        "recommendation": {
            "type": "string",
            "description": "Clear, actionable remediation steps for junior developers.",
        },
        "suggested_fix": {
            "type": "string",
            "description": "Optional code snippet or query refactoring (or null if not applicable).",
        },
    },
    "required": ["explanation", "impact", "recommendation"],
}


# ==============================================================================
# 2. Security Sanitization (PII, Credentials, and Literal Masking)
# ==============================================================================
SENSITIVE_KEY_SUBSTRINGS = (
    "password", "secret", "token", "credential", "api_key", "connection",
    "postgres_connection_config", "dsn", "auth", "private_key"
)

EMAIL_REGEX = re.compile(r"\b[\w\.-]+@[\w\.-]+\.\w+\b", re.IGNORECASE)
CARD_REGEX = re.compile(r"\b(?:\d[ -]*?){13,16}\b")
JWT_REGEX = re.compile(r"\beyJ[a-zA-Z0-9_-]{10,}\.[a-zA-Z0-9_-]{10,}\.[a-zA-Z0-9_-]{10,}\b")


def sanitize_value(val: Any, key_name: str = "") -> Any:
    """Recursively mask secrets, credentials, and PII from prompt telemetry."""
    # 1. Sensitive key removal
    key_lower = key_name.lower().replace("-", "_")
    if any(s in key_lower for s in SENSITIVE_KEY_SUBSTRINGS):
        return "[REDACTED_SECRET]"

    # 2. Recursive dictionary
    if isinstance(val, dict):
        sanitized_dict = {}
        for k, v in val.items():
            k_lower = str(k).lower().replace("-", "_")
            if "connection" in k_lower or "dsn" in k_lower:
                continue  # Drop connection configs completely
            if any(s in k_lower for s in SENSITIVE_KEY_SUBSTRINGS):
                sanitized_dict[k] = "[REDACTED_SECRET]"
            else:
                sanitized_dict[k] = sanitize_value(v, key_name=str(k))
        return sanitized_dict

    # 3. Recursive list
    if isinstance(val, (list, tuple)):
        return [sanitize_value(item, key_name=key_name) for item in val]

    # 4. String sanitization
    if isinstance(val, str):
        sanitized = val
        sanitized = EMAIL_REGEX.sub("[REDACTED_EMAIL]", sanitized)
        sanitized = CARD_REGEX.sub("[REDACTED_CARD]", sanitized)
        sanitized = JWT_REGEX.sub("[REDACTED_JWT]", sanitized)
        return sanitized

    return val


def sanitize_finding_data(finding: Finding) -> dict[str, Any]:
    """Sanitize finding attributes and details_json before sending to LLM.

    Ensures only normalized query patterns and sanitized telemetry are passed.
    """
    raw_details = finding.details_json or {}
    sanitized_details = copy.deepcopy(raw_details)

    # Sanitize details_json recursively
    sanitized_details = sanitize_value(sanitized_details)

    # Prefer normalized pattern over raw SQL containing literals
    if "raw_example" in sanitized_details and "normalized_pattern" in sanitized_details:
        sanitized_details["raw_example"] = sanitized_details["normalized_pattern"]
    if "query" in sanitized_details and "normalized_pattern" in sanitized_details:
        sanitized_details["query"] = sanitized_details["normalized_pattern"]

    return {
        "finding_type": finding.type.value if hasattr(finding.type, "value") else str(finding.type),
        "severity": finding.severity.value if hasattr(finding.severity, "value") else str(finding.severity),
        "file_path": finding.file_path,
        "line_number": finding.line_number,
        "details": sanitized_details,
    }


# ==============================================================================
# 3. Finding Type-Specific Guidance Prompts
# ==============================================================================
FINDING_TYPE_GUIDES: dict[str, str] = {
    "N_PLUS_ONE": (
        "Focus on: Explain how executing 1 parent query followed by N individual child queries "
        "causes high latency and network round-trips. Recommend batch fetching (JOIN, selectinload, "
        "or WHERE id IN (...))."
    ),
    "MISSING_INDEX": (
        "Focus on: Explain why filtering or joining on an unindexed column requires PostgreSQL to scan "
        "all table rows. Recommend CREATE INDEX with a helpful DDL example, reminding the user to balance "
        "indexes against write amplification."
    ),
    "SEQUENTIAL_SCAN": (
        "Focus on: Explain that sequential scans read every page of the table. Emphasize that sequential "
        "scans are normal for small tables (<1,000 rows) or large fractions, but risky when a filter is highly "
        "selective on a large table."
    ),
    "EXPENSIVE_JOIN": (
        "Focus on: Explain how nested loop joins on large row counts or cascading unindexed joins cause "
        "quadratic I/O. Recommend verifying foreign key indexes and analyzing table statistics."
    ),
    "REPEATED_QUERY": (
        "Focus on: Explain how executing the exact same query multiple times in one transaction/request "
        "wastes database CPU. Recommend in-memory request caching or an identity map."
    ),
    "EXCESSIVE_FETCH": (
        "Focus on: Explain how `SELECT *` transfers unneeded columns (wide tables, text/json blobs), "
        "increasing network payload and preventing Index-Only Scans. Recommend specifying explicit column names."
    ),
    "LONG_TRANSACTION": (
        "Focus on: Explain how holding transactions open for seconds holds locks, blocks autovacuum "
        "(table bloat), and exhausts connection pools. Recommend moving non-DB logic outside the transaction."
    ),
    "DEADLOCK_RISK": (
        "Focus on: Explain how transactions locking resources in opposite order (A: users->orders vs B: orders->users) "
        "creates a potential risk of deadlock under concurrent execution. Recommend standardizing lock acquisition order. "
        "REMINDER: NEVER say 'deadlock will occur' or 'deadlock detected' — always say 'potential risk of deadlock'."
    ),
}


# ==============================================================================
# 4. Prompt Construction
# ==============================================================================
def build_prompt_for_finding(finding: Finding) -> list[dict[str, str]]:
    """Build system and user messages for structured AI explanation generation."""
    sanitized_data = sanitize_finding_data(finding)
    f_type = sanitized_data["finding_type"]
    type_guide = FINDING_TYPE_GUIDES.get(
        f_type,
        "Focus on explaining the database performance risk clearly and providing an actionable recommendation."
    )

    user_content = (
        f"Analyze this database performance finding and explain it for a junior developer.\n\n"
        f"FINDING TYPE GUIDANCE:\n{type_guide}\n\n"
        f"FINDING TELEMETRY & EVIDENCE:\n{json.dumps(sanitized_data, indent=2)}\n\n"
        f"OUTPUT REQUIREMENTS:\n"
        f"Respond ONLY in valid JSON matching this schema:\n"
        f"{json.dumps(EXPLANATION_JSON_SCHEMA, indent=2)}\n"
    )

    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {"role": "user", "content": user_content},
    ]
