"""Query Parameter Sanitization & Masking Module.

CRITICAL SECURITY COMPONENT:
Ensures user passwords, credentials, tokens, and PII (emails, cards)
are redacted before query telemetry leaves the host application.
"""

import re
from typing import Any
from db_analyzer_sdk.config import SDKConfig

# Precompiled default regex patterns for PII detection
EMAIL_REGEX = re.compile(r"^[\w\.-]+@[\w\.-]+\.\w+$", re.IGNORECASE)
CREDIT_CARD_REGEX = re.compile(r"^\b(?:\d[ -]*?){13,16}\b$")
JWT_REGEX = re.compile(r"^eyJ[a-zA-Z0-9_-]{10,}\.eyJ[a-zA-Z0-9_-]{10,}\.[a-zA-Z0-9_-]{10,}$")


class ParameterSanitizer:
    """Masks sensitive parameters based on key name heuristics and regex value matching."""

    def __init__(self, config: SDKConfig):
        self.config = config
        self.sensitive_keys = {k.lower() for k in config.sensitive_key_names}
        self.patterns = [re.compile(p, re.IGNORECASE) for p in config.mask_patterns]

    def is_sensitive_key(self, key_name: str) -> bool:
        """Check if parameter key contains any sensitive indicator."""
        if not key_name:
            return False
        clean_key = str(key_name).lower().replace("-", "_")
        return any(sensitive in clean_key for sensitive in self.sensitive_keys)

    def mask_value(self, value: Any, key_name: str | None = None) -> Any:
        """Sanitize an individual parameter value."""
        if not self.config.mask_sensitive_params:
            return value

        # 1. Recursive containers
        if isinstance(value, dict):
            return {k: self.mask_value(v, key_name=str(k)) for k, v in value.items()}
        elif isinstance(value, (list, tuple)):
            sanitized_list = [self.mask_value(item) for item in value]
            return tuple(sanitized_list) if isinstance(value, tuple) else sanitized_list

        # 2. Key-name heuristic check for leaf values
        if key_name and self.is_sensitive_key(key_name):
            return "[REDACTED_SECRET]"

        # 3. String pattern checks (PII, credentials)
        if isinstance(value, str):
            clean_str = value.strip()
            if EMAIL_REGEX.match(clean_str):
                return "[REDACTED_EMAIL]"
            if CREDIT_CARD_REGEX.match(clean_str):
                return "[REDACTED_CARD]"
            if JWT_REGEX.match(clean_str):
                return "[REDACTED_JWT]"

            # Check custom configured patterns
            for pattern in self.patterns:
                if pattern.search(clean_str):
                    return "[REDACTED_PII]"

        return value

    def sanitize_params(self, params: Any) -> Any:
        """Sanitize an entire parameters structure from cursor/execute call.

        Supports dict, tuple, list, or scalar parameter collections.
        """
        if params is None:
            return None

        if isinstance(params, dict):
            return {k: self.mask_value(v, key_name=str(k)) for k, v in params.items()}
        elif isinstance(params, (list, tuple)):
            sanitized_items = [self.mask_value(v) for v in params]
            return tuple(sanitized_items) if isinstance(params, tuple) else sanitized_items
        else:
            return self.mask_value(params)
