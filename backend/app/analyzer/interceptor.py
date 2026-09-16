"""Backend Query Interceptor and Capture Interface.

Exposes capture and instrumentation hooks within the FastAPI service
for self-monitoring, testing, and integration with db_analyzer_sdk.
"""

import sys
from pathlib import Path

# Ensure sdk is on path for local backend usage and integration tests
sdk_path = str(Path(__file__).resolve().parents[3] / "sdk")
if sdk_path not in sys.path:
    sys.path.insert(0, sdk_path)

try:
    from db_analyzer_sdk import (
        ParameterSanitizer,
        SDKConfig,
        TelemetryClient,
        init_analyzer,
        instrument_asyncpg,
        instrument_engine,
    )
except ImportError:
    ParameterSanitizer = None
    SDKConfig = None
    TelemetryClient = None
    init_analyzer = None
    instrument_asyncpg = None
    instrument_engine = None

__all__ = [
    "init_analyzer",
    "instrument_engine",
    "instrument_asyncpg",
    "TelemetryClient",
    "SDKConfig",
    "ParameterSanitizer",
]
