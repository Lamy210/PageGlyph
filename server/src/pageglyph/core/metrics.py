"""In-process counters exposed in Prometheus text format.

No telemetry is sent anywhere; the endpoint is for local benchmarks and
dashboards only.
"""

from __future__ import annotations

import threading
import time
from collections import defaultdict


class Metrics:
    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._counters: dict[str, float] = defaultdict(float)
        self._timers: dict[str, list[float]] = defaultdict(list)

    def inc(self, name: str, amount: float = 1.0) -> None:
        with self._lock:
            self._counters[name] += amount

    def observe(self, name: str, seconds: float) -> None:
        with self._lock:
            values = self._timers[name]
            values.append(seconds)
            if len(values) > 2000:
                del values[:1000]

    def render(self) -> str:
        with self._lock:
            lines: list[str] = []
            for name, value in sorted(self._counters.items()):
                metric = _metric_name(name)
                lines.append(f"# TYPE {metric} counter")
                lines.append(f"{metric} {value}")
            for name, values in sorted(self._timers.items()):
                if not values:
                    continue
                metric = _metric_name(name)
                total = sum(values)
                lines.append(f"# TYPE {metric}_seconds summary")
                lines.append(f"{metric}_seconds_count {len(values)}")
                lines.append(f"{metric}_seconds_sum {total:.6f}")
                lines.append(f"{metric}_seconds_max {max(values):.6f}")
            lines.append("# TYPE pageglyph_up gauge")
            lines.append("pageglyph_up 1")
            return "\n".join(lines) + "\n"


def _metric_name(name: str) -> str:
    return "pageglyph_" + "".join(ch if ch.isalnum() or ch == "_" else "_" for ch in name)


def timer(metrics: Metrics, name: str):
    class _Timer:
        def __enter__(self):
            self.start = time.perf_counter()
            return self

        def __exit__(self, exc_type, exc, tb):
            metrics.observe(name, time.perf_counter() - self.start)
            if exc_type:
                metrics.inc(name + "_errors")
            return False

    return _Timer()
