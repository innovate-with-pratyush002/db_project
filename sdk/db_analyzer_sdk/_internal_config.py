"""Internal SDK configuration.

NOT for end-user modification or documentation.
"""

import os

BACKEND_URL = "https://api.dbanalyzer.io/v1"  # placeholder for now, will be the real hosted backend URL later
BACKEND_URL_OVERRIDE_ENV = "DB_ANALYZER_BACKEND_URL_OVERRIDE"
API_URL_ENV = "DB_ANALYZER_API_URL"


def get_backend_url() -> str:
    """Resolve the active backend URL, respecting environment overrides."""
    override = os.environ.get(BACKEND_URL_OVERRIDE_ENV) or os.environ.get(API_URL_ENV)
    if override:
        return override.rstrip("/")
    return BACKEND_URL.rstrip("/")
