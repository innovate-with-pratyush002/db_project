"""db-analyzer Python SDK — Application Query Capture Layer.

Intercepts, sanitizes, and transmits database query telemetry to the
db-analyzer backend with zero overhead and full crash protection.
"""

import json
from pathlib import Path
from typing import Any

from db_analyzer_sdk._internal_config import get_backend_url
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


def _load_api_key(credentials_path: Path) -> str:
    """Read API key from credentials file.

    Supports plain text key, JSON format ({"api_key": "..."}), or key=value format.
    """
    try:
        content = credentials_path.read_text(encoding="utf-8").strip()
    except Exception as exc:
        raise OSError(f"Failed to read db-analyzer credentials from '{credentials_path}': {exc}") from exc

    if not content:
        raise ValueError(
            f"db-analyzer credentials file at '{credentials_path}' is empty. "
            "Please run 'db-analyzer init' to re-authenticate."
        )

    # 1. Try parsing JSON
    try:
        data = json.loads(content)
        if isinstance(data, dict):
            for k in ("api_key", "apiKey", "key", "token"):
                if k in data and str(data[k]).strip():
                    return str(data[k]).strip()
            if len(data) == 1:
                val = next(iter(data.values()))
                if isinstance(val, str) and val.strip():
                    return val.strip()
    except Exception:
        pass

    # 2. Try parsing key=value / env format
    for line in content.splitlines():
        line = line.strip()
        if not line or line.startswith("#"):
            continue
        if "=" in line:
            key, val = line.split("=", 1)
            key = key.strip().lower()
            val = val.strip().strip("'\"")
            if key in ("api_key", "apikey", "key", "token") and val:
                return val

    # 3. Fallback: single trimmed line / raw string
    for line in content.splitlines():
        line = line.strip().strip("'\"")
        if line and not line.startswith("#"):
            return line

    raise ValueError(
        f"Could not extract API key from '{credentials_path}'. "
        "Please run 'db-analyzer init' to generate valid credentials."
    )


def init_analyzer(
    project_dir: str = ".",
    *,
    enabled: bool = True,
    batch_size: int = 50,
    flush_interval_seconds: float = 2.0,
    mask_sensitive_params: bool = True,
    sensitive_key_names: list[str] | None = None,
    auto_instrument_sqlalchemy: bool = True,
) -> TelemetryClient:
    """Initialize db-analyzer SDK in host application.

    Auto-discovers project configuration from the specified project directory
    (defaults to current working directory).

    Args:
        project_dir: Root directory of the project containing .db-analyzer/.credentials.
                     Defaults to ".".
        enabled: Whether query interception is enabled.
        batch_size: Maximum queries per telemetry batch.
        flush_interval_seconds: How often to flush telemetry in the background.
        mask_sensitive_params: Whether to mask passwords, PII, etc.
        sensitive_key_names: Custom parameter keys to redact.
        auto_instrument_sqlalchemy: Whether to automatically hook SQLAlchemy engines.

    Example:
        from db_analyzer_sdk import init_analyzer

        init_analyzer()
    """
    global _global_client, _global_sanitizer

    creds_path = Path(project_dir) / ".db-analyzer" / ".credentials"
    if not creds_path.is_file():
        raise FileNotFoundError(
            f"db-analyzer credentials not found at '{creds_path}'. "
            "Please run 'db-analyzer init' first to set up your project credentials."
        )

    api_key = _load_api_key(creds_path)
    backend_url = get_backend_url()

    kwargs: dict[str, Any] = {
        "api_key": api_key,
        "backend_url": backend_url,
        "enabled": enabled,
        "batch_size": batch_size,
        "flush_interval_seconds": flush_interval_seconds,
        "mask_sensitive_params": mask_sensitive_params,
    }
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


# Ergonomic alias
init_db_analyzer = init_analyzer

__all__ = [
    "init_analyzer",
    "init_db_analyzer",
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
