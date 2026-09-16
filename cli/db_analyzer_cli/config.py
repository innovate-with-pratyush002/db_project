"""Internal CLI configuration and backend resolution.

Connection details and internal overrides are NOT meant for user-facing exposure.
"""

import os

BACKEND_URL = "https://api.dbanalyzer.io/v1"
BACKEND_URL_OVERRIDE_ENV = "DB_ANALYZER_BACKEND_URL_OVERRIDE"
API_URL_ENV = "DB_ANALYZER_API_URL"


def get_backend_url() -> str:
    """Resolve backend URL, respecting environment overrides."""
    override = os.environ.get(BACKEND_URL_OVERRIDE_ENV) or os.environ.get(API_URL_ENV)
    if override:
        return override.rstrip("/")
    return BACKEND_URL.rstrip("/")
