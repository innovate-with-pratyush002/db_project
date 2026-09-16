"""SDK Configuration Settings."""

import os
from dataclasses import dataclass, field


from db_analyzer_sdk._internal_config import get_backend_url


@dataclass
class SDKConfig:
    """Configuration for db-analyzer Python query capture SDK."""

    api_key: str = field(
        default_factory=lambda: os.getenv("DB_ANALYZER_API_KEY", "")
    )
    backend_url: str = field(
        default_factory=get_backend_url
    )
    enabled: bool = True
    batch_size: int = 50
    flush_interval_seconds: float = 2.0
    max_queue_size: int = 5000
    mask_sensitive_params: bool = True
    sensitive_key_names: list[str] = field(
        default_factory=lambda: [
            "password",
            "passwd",
            "secret",
            "token",
            "auth",
            "api_key",
            "apikey",
            "access_token",
            "refresh_token",
            "private_key",
            "card",
            "cvv",
            "ssn",
            "pin",
            "credential",
        ]
    )
    mask_patterns: list[str] = field(
        default_factory=lambda: [
            r"[\w\.-]+@[\w\.-]+\.\w+", # Email pattern
            r"\b(?:\d[ -]*?){13,16}\b", # Credit card pattern
        ]
    )

    def clean_backend_url(self) -> str:
        """Ensure backend_url is normalized without trailing slash."""
        return self.backend_url.rstrip("/")
