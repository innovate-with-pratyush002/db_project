"""Background Query Telemetry Dispatcher and Batching Client.

Guarantees:
1. Zero blocking on the application database operations.
2. In-memory queue with bounded size to prevent memory leaks.
3. Completely resilient to backend downtime (swallows network errors and logs).
"""

import atexit
import json
import logging
import queue
import threading
import time
import urllib.error
import urllib.request
from typing import Any

from db_analyzer_sdk.config import SDKConfig

logger = logging.getLogger("db_analyzer_sdk")


class TelemetryClient:
    """Non-blocking background client that buffers captured query telemetry and posts batches to backend."""

    def __init__(self, config: SDKConfig):
        self.config = config
        self._queue: queue.Queue = queue.Queue(maxsize=config.max_queue_size)
        self._shutdown_event = threading.Event()
        self._worker_thread: threading.Thread | None = None

        if self.config.enabled:
            self._start_worker()
            atexit.register(self.shutdown)

    def _start_worker(self) -> None:
        """Start background daemon worker thread."""
        self._worker_thread = threading.Thread(
            target=self._worker_loop,
            name="DBAnalyzerTelemetryWorker",
            daemon=True,
        )
        self._worker_thread.start()

    def record_query(
        self,
        raw_sql: str,
        parameters: Any,
        execution_time_ms: float,
        call_location_file: str | None = None,
        call_location_line: int | None = None,
        transaction_id: str | None = None,
    ) -> None:
        """Enqueue captured query telemetry.

        NEVER blocks the caller application.
        """
        if not self.config.enabled:
            return

        payload = {
            "raw_sql": raw_sql,
            "parameters": parameters,
            "execution_time_ms": execution_time_ms,
            "call_location_file": call_location_file,
            "call_location_line": call_location_line,
            "transaction_id": transaction_id,
            "timestamp": time.time(),
        }

        try:
            # Non-blocking put; if queue is full, drop to protect host application memory
            self._queue.put_nowait(payload)
        except queue.Full:
            logger.warning("DB Analyzer SDK telemetry queue is full. Dropping telemetry item.")

    def _worker_loop(self) -> None:
        """Background loop draining queue and flushing batches periodically."""
        while not self._shutdown_event.is_set():
            batch = self._drain_batch()
            if batch:
                self._send_batch(batch)
            # Sleep until next interval or until interrupted
            self._shutdown_event.wait(timeout=self.config.flush_interval_seconds)

        # Drain remaining items on exit
        final_batch = self._drain_batch(drain_all=True)
        if final_batch:
            self._send_batch(final_batch)

    def _drain_batch(self, drain_all: bool = False) -> list[dict[str, Any]]:
        """Drain up to batch_size items from queue."""
        batch: list[dict[str, Any]] = []
        limit = self.config.max_queue_size if drain_all else self.config.batch_size

        while len(batch) < limit:
            try:
                item = self._queue.get_nowait()
                batch.append(item)
                self._queue.task_done()
            except queue.Empty:
                break

        return batch

    def _send_batch(self, batch: list[dict[str, Any]]) -> None:
        """Post a batch of queries to the backend analyzer API.

        Guaranteed NEVER to raise exceptions into the application.
        """
        if not batch or not self.config.backend_url:
            return

        endpoint = f"{self.config.clean_backend_url()}/queries/ingest"
        data_bytes = json.dumps({"queries": batch}).encode("utf-8")

        req = urllib.request.Request(
            endpoint,
            data=data_bytes,
            headers={
                "Content-Type": "application/json",
                "X-API-Key": self.config.api_key,
                "User-Agent": "db-analyzer-python-sdk/0.1.0",
            },
            method="POST",
        )

        try:
            with urllib.request.urlopen(req, timeout=5.0) as response:
                if response.status not in (200, 201, 202):
                    logger.warning(
                        f"DB Analyzer API returned unexpected status code: {response.status}"
                    )
        except urllib.error.HTTPError as exc:
            logger.warning(
                f"DB Analyzer API rejected telemetry batch (HTTP {exc.code}): {exc.reason}"
            )
        except urllib.error.URLError as exc:
            # Backend may be temporarily down or unreachable - log and silently discard
            logger.warning(
                f"DB Analyzer backend is unreachable at {endpoint}: {exc.reason}. "
                "Application execution is unaffected."
            )
        except Exception as exc:
            logger.warning(f"Unexpected error sending telemetry batch: {exc}")

    def flush(self) -> None:
        """Manually flush all currently buffered telemetry items (useful for testing)."""
        while True:
            batch = self._drain_batch(drain_all=False)
            if not batch:
                break
            self._send_batch(batch)

    def shutdown(self) -> None:
        """Stop background worker thread and flush pending telemetry."""
        if self._shutdown_event.is_set():
            return
        self._shutdown_event.set()
        if self._worker_thread and self._worker_thread.is_alive():
            self._worker_thread.join(timeout=2.0)
