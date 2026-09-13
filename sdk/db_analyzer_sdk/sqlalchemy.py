"""SQLAlchemy Interceptor Module using Engine Event Listeners."""

import logging
import time
from typing import Any

from db_analyzer_sdk.client import TelemetryClient
from db_analyzer_sdk.sanitizer import ParameterSanitizer
from db_analyzer_sdk.traceback_utils import get_application_caller

logger = logging.getLogger("db_analyzer_sdk.sqlalchemy")


def register_sqlalchemy_listeners(
    target: Any,
    client: TelemetryClient,
    sanitizer: ParameterSanitizer,
) -> None:
    """Attach before_cursor_execute and after_cursor_execute listeners to an Engine or Engine class."""
    try:
        from sqlalchemy import event
    except ImportError:
        logger.debug("SQLAlchemy is not installed; skipping SQLAlchemy instrumentation.")
        return

    @event.listens_for(target, "before_cursor_execute", named=True)
    def receive_before_cursor_execute(**kwargs) -> None:
        context = kwargs.get("context")
        if context:
            context._dba_start_time = time.perf_counter()
            context._dba_caller = get_application_caller()

    @event.listens_for(target, "after_cursor_execute", named=True)
    def receive_after_cursor_execute(**kwargs) -> None:
        end_time = time.perf_counter()
        context = kwargs.get("context")
        statement = kwargs.get("statement", "")
        parameters = kwargs.get("parameters")

        start_time = getattr(context, "_dba_start_time", end_time) if context else end_time
        duration_ms = (end_time - start_time) * 1000.0

        caller_file, caller_line = (
            getattr(context, "_dba_caller", (None, None)) if context else (None, None)
        )
        if not caller_file:
            caller_file, caller_line = get_application_caller()

        # Prefer compiled_parameters as it preserves named keys across dialects
        compiled = getattr(context, "compiled_parameters", None) if context else None
        if compiled and isinstance(compiled, list):
            raw_params = compiled[0] if len(compiled) == 1 else compiled
        else:
            raw_params = parameters

        # Sanitize parameters (mask passwords, tokens, PII)
        safe_parameters = sanitizer.sanitize_params(raw_params)

        # Enqueue captured query telemetry non-blockingly
        client.record_query(
            raw_sql=statement,
            parameters=safe_parameters,
            execution_time_ms=duration_ms,
            call_location_file=caller_file,
            call_location_line=caller_line,
        )

    @event.listens_for(target, "handle_error", named=True)
    def receive_handle_error(**kwargs) -> None:
        """Capture failed queries so error telemetry is available for analysis."""
        end_time = time.perf_counter()
        context = kwargs.get("context")
        statement = getattr(context, "statement", "") if context else ""
        parameters = getattr(context, "parameters", None) if context else None

        start_time = getattr(context, "_dba_start_time", end_time) if context else end_time
        duration_ms = (end_time - start_time) * 1000.0

        caller_file, caller_line = (
            getattr(context, "_dba_caller", (None, None)) if context else (None, None)
        )

        safe_parameters = sanitizer.sanitize_params(parameters)

        client.record_query(
            raw_sql=statement,
            parameters=safe_parameters,
            execution_time_ms=duration_ms,
            call_location_file=caller_file,
            call_location_line=caller_line,
        )


def instrument_sqlalchemy_engine(
    engine: Any,
    client: TelemetryClient,
    sanitizer: ParameterSanitizer,
) -> None:
    """Instrument a specific SQLAlchemy Engine instance."""
    register_sqlalchemy_listeners(engine, client, sanitizer)


def instrument_sqlalchemy_globally(
    client: TelemetryClient,
    sanitizer: ParameterSanitizer,
) -> None:
    """Instrument all current and future SQLAlchemy engines globally."""
    try:
        from sqlalchemy.engine import Engine
        register_sqlalchemy_listeners(Engine, client, sanitizer)
        logger.info("db-analyzer SQLAlchemy global query interception enabled.")
    except ImportError:
        pass
