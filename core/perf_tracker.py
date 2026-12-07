"""Lightweight background performance tracker for profiling Vitrina workflows.

Records timing events (duration in ms, operation name, item counts, metadata)
in a thread-safe ring buffer and appends JSON Lines entries to a background
trace file in the user's config directory without blocking the UI thread.
"""

from __future__ import annotations

from collections import deque
from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
import json
from pathlib import Path
import threading
import time
from typing import Any, Deque, Dict, Iterator, List, Optional

from .config import AppConfig


@dataclass
class PerfEvent:
    """Single timed workflow event."""

    operation: str
    duration_ms: float
    timestamp: str
    item_count: Optional[int] = None
    details: Dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> Dict[str, Any]:
        data: Dict[str, Any] = {
            "ts": self.timestamp,
            "op": self.operation,
            "ms": round(self.duration_ms, 2),
        }
        if self.item_count is not None:
            data["count"] = self.item_count
        if self.details:
            data["details"] = self.details
        return data


class PerfTracker:
    """Thread-safe background performance event recorder with JSONL persistence."""

    def __init__(self, log_path: Optional[Path] = None, max_events: int = 500, max_file_bytes: int = 2_000_000):
        self._lock = threading.Lock()
        self._events: Deque[PerfEvent] = deque(maxlen=max_events)
        self._log_path = (
            Path(log_path)
            if log_path
            else (AppConfig.get_default_config_path().parent / "perf_trace.jsonl")
        )
        self._max_file_bytes = max_file_bytes
        self.enabled: bool = True

    @property
    def log_path(self) -> Path:
        return self._log_path

    def record(
        self,
        operation: str,
        duration_ms: float,
        item_count: Optional[int] = None,
        **details: Any,
    ) -> PerfEvent:
        evt = PerfEvent(
            operation=operation,
            duration_ms=float(duration_ms),
            timestamp=datetime.now(timezone.utc).isoformat(timespec="milliseconds"),
            item_count=item_count,
            details=details,
        )
        if not self.enabled:
            return evt

        with self._lock:
            self._events.append(evt)
            self._append_to_file_locked(evt)
        return evt

    def _append_to_file_locked(self, evt: PerfEvent) -> None:
        try:
            self._log_path.parent.mkdir(parents=True, exist_ok=True)
            if self._log_path.exists() and self._log_path.stat().st_size > self._max_file_bytes:
                backup = self._log_path.with_suffix(".jsonl.old")
                try:
                    if backup.exists():
                        backup.unlink()
                    self._log_path.replace(backup)
                except OSError:
                    pass
            with open(self._log_path, "a", encoding="utf-8") as fh:
                fh.write(json.dumps(evt.to_dict(), ensure_ascii=False) + "\n")
        except OSError:
            pass

    def recent_events(self, limit: int = 50) -> List[PerfEvent]:
        with self._lock:
            if limit <= 0:
                return []
            return list(self._events)[-limit:]

    def summary(self) -> Dict[str, Dict[str, float]]:
        """Returns count, avg_ms, and max_ms per operation from the in-memory buffer."""
        with self._lock:
            grouped: Dict[str, List[float]] = {}
            for evt in self._events:
                grouped.setdefault(evt.operation, []).append(evt.duration_ms)
        return {
            op: {
                "count": len(vals),
                "avg_ms": round(sum(vals) / len(vals), 2),
                "max_ms": round(max(vals), 2),
            }
            for op, vals in grouped.items()
        }

    @contextmanager
    def track(
        self,
        operation: str,
        item_count: Optional[int] = None,
        **details: Any,
    ) -> Iterator[Dict[str, Any]]:
        """Context manager that times the wrapped block and records a PerfEvent."""
        ctx: Dict[str, Any] = dict(details)
        t0 = time.perf_counter()
        try:
            yield ctx
        finally:
            elapsed_ms = (time.perf_counter() - t0) * 1000.0
            final_count = ctx.pop("item_count", item_count)
            self.record(operation, elapsed_ms, item_count=final_count, **ctx)


perf_tracker = PerfTracker()
