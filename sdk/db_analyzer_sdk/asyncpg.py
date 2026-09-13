"""asyncpg Connection and Pool Proxy Wrapper Module."""

import time
from typing import Any

from db_analyzer_sdk.client import TelemetryClient
from db_analyzer_sdk.sanitizer import ParameterSanitizer
from db_analyzer_sdk.traceback_utils import get_application_caller


class AsyncpgConnectionProxy:
    """Transparent proxy wrapper around an asyncpg.Connection that captures query telemetry."""

    def __init__(
        self,
        connection: Any,
        client: TelemetryClient,
        sanitizer: ParameterSanitizer,
    ):
        self._connection = connection
        self._client = client
        self._sanitizer = sanitizer

    def __getattr__(self, name: str) -> Any:
        return getattr(self._connection, name)

    async def _timed_execute(
        self,
        method_name: str,
        query: str,
        *args: Any,
        **kwargs: Any,
    ) -> Any:
        """Execute asyncpg method, capture duration, sanitize params, and enqueue telemetry."""
        caller_file, caller_line = get_application_caller()
        start_time = time.perf_counter()

        try:
            method = getattr(self._connection, method_name)
            return await method(query, *args, **kwargs)
        finally:
            end_time = time.perf_counter()
            duration_ms = (end_time - start_time) * 1000.0

            # Sanitize args (mask passwords, tokens, PII)
            safe_params = self._sanitizer.sanitize_params(args)

            self._client.record_query(
                raw_sql=query,
                parameters=safe_params,
                execution_time_ms=duration_ms,
                call_location_file=caller_file,
                call_location_line=caller_line,
            )

    async def execute(self, query: str, *args: Any, **kwargs: Any) -> Any:
        return await self._timed_execute("execute", query, *args, **kwargs)

    async def executemany(self, command: str, args: Any, **kwargs: Any) -> Any:
        return await self._timed_execute("executemany", command, args, **kwargs)

    async def fetch(self, query: str, *args: Any, **kwargs: Any) -> Any:
        return await self._timed_execute("fetch", query, *args, **kwargs)

    async def fetchrow(self, query: str, *args: Any, **kwargs: Any) -> Any:
        return await self._timed_execute("fetchrow", query, *args, **kwargs)

    async def fetchval(self, query: str, *args: Any, **kwargs: Any) -> Any:
        return await self._timed_execute("fetchval", query, *args, **kwargs)


class AsyncpgPoolProxy:
    """Transparent proxy wrapper around an asyncpg.Pool that instruments acquired connections."""

    def __init__(
        self,
        pool: Any,
        client: TelemetryClient,
        sanitizer: ParameterSanitizer,
    ):
        self._pool = pool
        self._client = client
        self._sanitizer = sanitizer

    def __getattr__(self, name: str) -> Any:
        return getattr(self._pool, name)

    def acquire(self, *args: Any, **kwargs: Any) -> "AsyncpgPoolAcquireContext":
        """Intercept pool.acquire() and wrap yielded connection with proxy."""
        return AsyncpgPoolAcquireContext(
            self._pool.acquire(*args, **kwargs),
            self._client,
            self._sanitizer,
        )


class AsyncpgPoolAcquireContext:
    """Async context manager proxy for pool.acquire()."""

    def __init__(self, ctx_mgr: Any, client: TelemetryClient, sanitizer: ParameterSanitizer):
        self._ctx_mgr = ctx_mgr
        self._client = client
        self._sanitizer = sanitizer

    async def __aenter__(self) -> AsyncpgConnectionProxy:
        raw_conn = await self._ctx_mgr.__aenter__()
        return AsyncpgConnectionProxy(raw_conn, self._client, self._sanitizer)

    async def __aexit__(self, exc_type, exc_val, exc_tb) -> Any:
        return await self._ctx_mgr.__aexit__(exc_type, exc_val, exc_tb)


def instrument_asyncpg_connection(
    conn: Any,
    client: TelemetryClient,
    sanitizer: ParameterSanitizer,
) -> AsyncpgConnectionProxy:
    """Wrap an asyncpg Connection instance with query interceptor proxy."""
    return AsyncpgConnectionProxy(conn, client, sanitizer)


def instrument_asyncpg_pool(
    pool: Any,
    client: TelemetryClient,
    sanitizer: ParameterSanitizer,
) -> AsyncpgPoolProxy:
    """Wrap an asyncpg Pool instance with query interceptor proxy."""
    return AsyncpgPoolProxy(pool, client, sanitizer)
