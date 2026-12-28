"""Bounded outbox worker.

The worker drains pending events and acknowledges each event only after the
subscriber accepted it. A failed or missing subscriber leaves events pending
for later recovery. It never touches foreground request state, and it never
repeats model calls.
"""

from __future__ import annotations

import asyncio
import json
import logging
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import Any, Protocol

from fallback_verdict.store import SQLiteStore, StoreError

LOGGER = logging.getLogger(__name__)


class EventSink(Protocol):
    async def __call__(self, event: dict[str, Any]) -> None: ...


class JsonlFileSink:
    """Append redacted event metadata to a local JSONL file."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)
        self.path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)

    async def __call__(self, event: dict[str, Any]) -> None:
        line = json.dumps(event, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")


async def _log_sink(event: dict[str, Any]) -> None:
    LOGGER.debug(
        "Outbox event %s kind=%s trace=%s sequence=%s",
        event.get("event_id"),
        event.get("kind"),
        event.get("trace_id"),
        event.get("sequence"),
    )


class OutboxWorker:
    def __init__(
        self,
        store: SQLiteStore,
        *,
        sink: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
        batch_size: int = 100,
        poll_interval_seconds: float = 1.0,
    ) -> None:
        if batch_size < 1 or poll_interval_seconds <= 0:
            raise ValueError("worker bounds must be positive")
        self.store = store
        self.sink: Callable[[dict[str, Any]], Awaitable[None]] = sink or _log_sink
        self.batch_size = batch_size
        self.poll_interval_seconds = poll_interval_seconds

    async def run_once(self) -> int:
        """Deliver one bounded batch. On subscriber failure, stop and keep pending."""

        try:
            events = self.store.pending_outbox(limit=self.batch_size)
        except StoreError as exc:
            LOGGER.error("Cannot read outbox: %s", exc)
            return 0
        delivered = 0
        for event in events:
            try:
                await self.sink(event)
            except Exception as exc:  # subscriber loss: leave this and later events pending
                LOGGER.warning("Outbox subscriber failed; %s event(s) remain pending: %s", len(events) - delivered, type(exc).__name__)
                break
            try:
                if self.store.mark_outbox_delivered(event["event_id"]):
                    delivered += 1
            except StoreError as exc:
                LOGGER.error("Cannot acknowledge outbox event: %s", exc)
                break
        return delivered

    async def run_forever(self, stop: asyncio.Event | None = None) -> None:
        stopper = stop or asyncio.Event()
        try:
            while not stopper.is_set():
                await self.run_once()
                try:
                    await asyncio.wait_for(stopper.wait(), timeout=self.poll_interval_seconds)
                except TimeoutError:
                    continue
        except asyncio.CancelledError:
            raise
