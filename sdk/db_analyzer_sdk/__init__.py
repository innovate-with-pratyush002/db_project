"""db-analyzer Python SDK — Application Query Capture Layer.

Intercepts, sanitizes, and transmits database query telemetry to the
db-analyzer backend with zero overhead and full crash protection.
"""

from typing import Any

from db_analyzer_sdk.asyncpg import (
    AsyncpgConnectionProxy,
    AsyncpgPoolProxy,
    instrument_asyncpg_connection,
    instrument_asyncpg_pool,
)
from db_analyzer_sdk.client import TelemetryClient
from db_analyzer_sdk.config import SDKConfig
from db_analyzer_sdk.sanitizer import ParameterSanitizer
from db_analyzer_sdk.sqlalchemy import (
    instrument_sqlalchemy_engine,
    instrument_sqlalchemy_globally,
)

__version__ = "0.1.0"

_global_client: TelemetryClient | None = None
_global_sanitizer: ParameterSanitizer | None = None


def init_analyzer(
    api_key: str | None = None,
    backend_url: str | None = None,
    *,
    enabled: bool = True,
    batch_size: int = 50,
    flush_interval_seconds: float = 2.0,
    mask_sensitive_params: bool = True,
    sensitive_key_names: list[str] | None = None,
    auto_instrument_sqlalchemy: bool = True,
) -> TelemetryClient:
    """Initialize db-analyzer SDK in host application.

    Example:
        from db_analyzer_sdk import init_analyzer
        init_analyzer(api_key="dba_...", backend_url="http://localhost:8000/api/v1")
    """
    global _global_client, _global_sanitizer

    kwargs: dict[str, Any] = {
        "enabled": enabled,
        "batch_size": batch_size,
        "flush_interval_seconds": flush_interval_seconds,
        "mask_sensitive_params": mask_sensitive_params,
    }
    if api_key is not None:
        kwargs["api_key"] = api_key
    if backend_url is not None:
        kwargs["backend_url"] = backend_url
    if sensitive_key_names is not None:
        kwargs["sensitive_key_names"] = sensitive_key_names

    config = SDKConfig(**kwargs)
    _global_sanitizer = ParameterSanitizer(config)
    _global_client = TelemetryClient(config)

    if auto_instrument_sqlalchemy:
        instrument_sqlalchemy_globally(_global_client, _global_sanitizer)

    return _global_client


def instrument_engine(engine: Any) -> None:
    """Instrument a specific SQLAlchemy engine instance."""
    if _global_client is None or _global_sanitizer is None:
        raise RuntimeError("db_analyzer_sdk must be initialized via init_analyzer() first.")
    instrument_sqlalchemy_engine(engine, _global_client, _global_sanitizer)


def instrument_asyncpg(target: Any) -> Any:
    """Instrument an asyncpg Connection or Pool instance."""
    if _global_client is None or _global_sanitizer is None:
        raise RuntimeError("db_analyzer_sdk must be initialized via init_analyzer() first.")

    # Check if target is a Pool (has acquire and not direct query methods like fetchval)
    if hasattr(target, "acquire") and not hasattr(target, "fetchval"):
        return instrument_asyncpg_pool(target, _global_client, _global_sanitizer)
    return instrument_asyncpg_connection(target, _global_client, _global_sanitizer)


def flush_analyzer() -> None:
    """Manually flush all pending queries in the buffer."""
    if _global_client is not None:
        _global_client.flush()


def shutdown_analyzer() -> None:
    """Shutdown background worker thread and flush remaining buffer."""
    if _global_client is not None:
        _global_client.shutdown()


__all__ = [
    "init_analyzer",
    "instrument_engine",
    "instrument_asyncpg",
    "flush_analyzer",
    "shutdown_analyzer",
    "TelemetryClient",
    "SDKConfig",
    "ParameterSanitizer",
    "AsyncpgConnectionProxy",
    "AsyncpgPoolProxy",
]
