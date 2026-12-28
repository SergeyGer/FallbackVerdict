"""Bounded concurrency and transport circuit breakers."""

from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field


class CapacityExceeded(RuntimeError):
    """The bounded gateway queue is full."""


@dataclass
class _ProviderGate:
    semaphore: asyncio.Semaphore
    waiting: int = 0


@dataclass
class Lease:
    provider: str
    queue_ms: float
    _limiter: CapacityLimiter = field(repr=False)
    _released: bool = field(default=False, repr=False)

    async def release(self) -> None:
        if self._released:
            return
        self._released = True
        self._limiter._release(self.provider)


class CapacityLimiter:
    """One active generation per local model and a bounded gateway queue.

    The queue counts requests waiting for any provider slot. The active slot of
    a provider is not counted as queued. Rejecting beyond the queue limit gives
    a clear 429 instead of silently building unbounded latency.
    """

    def __init__(self, *, queue_limit: int = 8) -> None:
        if queue_limit < 1:
            raise ValueError("queue_limit must be positive")
        self.queue_limit = queue_limit
        self._gates: dict[str, _ProviderGate] = {}
        self._waiting = 0
        self._guard = asyncio.Lock()

    async def acquire(self, provider: str, *, max_concurrency: int = 1) -> Lease:
        if max_concurrency < 1:
            raise ValueError("max_concurrency must be positive")
        started = time.monotonic()
        async with self._guard:
            gate = self._gates.get(provider)
            if gate is None:
                gate = _ProviderGate(semaphore=asyncio.Semaphore(max_concurrency))
                self._gates[provider] = gate
            if self._waiting >= self.queue_limit:
                raise CapacityExceeded(f"gateway queue of {self.queue_limit} requests is full")
            self._waiting += 1
            gate.waiting += 1
        try:
            await gate.semaphore.acquire()
        except BaseException:
            async with self._guard:
                self._waiting -= 1
                gate.waiting -= 1
            raise
        async with self._guard:
            self._waiting -= 1
            gate.waiting -= 1
        queue_ms = (time.monotonic() - started) * 1000.0
        return Lease(provider=provider, queue_ms=queue_ms, _limiter=self)

    def _release(self, provider: str) -> None:
        gate = self._gates.get(provider)
        if gate is not None:
            gate.semaphore.release()

    @property
    def queued(self) -> int:
        return self._waiting


class CircuitBreaker:
    """Per-provider transport circuit: five failures, 30 s, one half-open probe."""

    def __init__(self, *, failure_threshold: int = 5, cooldown_seconds: float = 30.0) -> None:
        if failure_threshold < 1 or cooldown_seconds <= 0:
            raise ValueError("invalid circuit breaker bounds")
        self.failure_threshold = failure_threshold
        self.cooldown_seconds = cooldown_seconds
        self._failures: dict[str, int] = {}
        self._opened_until: dict[str, float] = {}
        self._probe_in_flight: set[str] = set()

    def allow(self, provider: str, now: float | None = None) -> bool:
        """Return True if this call may proceed (including one half-open probe)."""

        moment = time.monotonic() if now is None else now
        opened_until = self._opened_until.get(provider)
        if opened_until is None:
            return True
        if moment < opened_until:
            return False
        if provider in self._probe_in_flight:
            return False
        self._probe_in_flight.add(provider)
        return True

    def is_open(self, provider: str, now: float | None = None) -> bool:
        moment = time.monotonic() if now is None else now
        opened_until = self._opened_until.get(provider)
        return opened_until is not None and moment < opened_until

    def record_success(self, provider: str) -> None:
        self._failures.pop(provider, None)
        self._opened_until.pop(provider, None)
        self._probe_in_flight.discard(provider)

    def record_transport_failure(self, provider: str, now: float | None = None) -> bool:
        """Record a timeout, connection failure or 5xx; return True if it opened."""

        moment = time.monotonic() if now is None else now
        failures = self._failures.get(provider, 0) + 1
        self._failures[provider] = failures
        self._probe_in_flight.discard(provider)
        if failures >= self.failure_threshold:
            self._opened_until[provider] = moment + self.cooldown_seconds
            self._failures[provider] = 0
            return True
        return False

    def reset(self, provider: str | None = None) -> None:
        if provider is None:
            self._failures.clear()
            self._opened_until.clear()
            self._probe_in_flight.clear()
        else:
            self._failures.pop(provider, None)
            self._opened_until.pop(provider, None)
            self._probe_in_flight.discard(provider)
