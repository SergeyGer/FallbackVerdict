"""Monotonic and wall-clock abstraction for deterministic deadline tests."""

from __future__ import annotations

import time
from typing import Protocol


class Clock(Protocol):
    def monotonic_ms(self) -> float: ...

    def wall_time(self) -> float: ...


class SystemClock:
    def monotonic_ms(self) -> float:
        return time.monotonic() * 1000.0

    def wall_time(self) -> float:
        return time.time()
