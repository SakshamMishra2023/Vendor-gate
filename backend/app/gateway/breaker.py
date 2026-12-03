"""Per-provider circuit breaker, EWMA latency, and sliding-window RPM headroom tracker."""

from __future__ import annotations

import time
from collections import deque
from dataclasses import dataclass, field


@dataclass
class ProviderHealth:
    """Tracks circuit state, failure timestamps, RPM calls, and EWMA latency."""

    failure_threshold: int = 3
    window_s: float = 60.0
    cooldown_s: float = 30.0
    rpm_limit: int = 30

    failure_times: deque[float] = field(default_factory=deque)
    request_times: deque[float] = field(default_factory=deque)
    opened_at: float | None = None
    ewma_latency_ms: float = 1200.0
    success_count: int = 1
    total_count: int = 1

    def _prune(self, now: float) -> None:
        while self.failure_times and now - self.failure_times[0] > self.window_s:
            self.failure_times.popleft()
        while self.request_times and now - self.request_times[0] > 60.0:
            self.request_times.popleft()

    def state(self, now: float | None = None) -> str:
        t = now if now is not None else time.monotonic()
        if self.opened_at is None:
            return "CLOSED"
        if t - self.opened_at >= self.cooldown_s:
            return "HALF_OPEN"
        return "OPEN"

    def is_available(self, now: float | None = None) -> bool:
        return self.state(now) != "OPEN"

    def quota_headroom(self, now: float | None = None) -> float:
        t = now if now is not None else time.monotonic()
        self._prune(t)
        if self.rpm_limit <= 0:
            return 0.0
        remaining = max(0, self.rpm_limit - len(self.request_times))
        return remaining / float(self.rpm_limit)

    def score(self, now: float | None = None) -> float:
        t = now if now is not None else time.monotonic()
        if not self.is_available(t):
            return 0.0
        headroom = max(0.05, self.quota_headroom(t))
        success_rate = self.success_count / float(max(1, self.total_count))
        inv_latency = 1000.0 / max(100.0, self.ewma_latency_ms)
        return success_rate * inv_latency * headroom

    def record_request_start(self, now: float | None = None) -> None:
        t = now if now is not None else time.monotonic()
        self._prune(t)
        self.request_times.append(t)

    def record_success(self, latency_ms: float) -> None:
        self.total_count += 1
        self.success_count += 1
        self.ewma_latency_ms = 0.7 * self.ewma_latency_ms + 0.3 * max(1.0, latency_ms)
        self.opened_at = None
        self.failure_times.clear()

    def record_failure(self, now: float | None = None, *, immediate_open: bool = False) -> None:
        t = now if now is not None else time.monotonic()
        self._prune(t)
        self.total_count += 1
        self.failure_times.append(t)
        if immediate_open or len(self.failure_times) >= self.failure_threshold:
            self.opened_at = t
