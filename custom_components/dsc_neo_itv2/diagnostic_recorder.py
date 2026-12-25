"""Opt-in, in-memory diagnostics shared by panel investigations."""

from __future__ import annotations

from abc import ABC, abstractmethod
import asyncio
import json
import secrets
from typing import TYPE_CHECKING, Any, ClassVar

if TYPE_CHECKING:
    from .coordinator import DscNeoCoordinator

DURATION = 300
RETENTION = 900
MAX_ROWS = 256
MAX_BYTES = 512 * 1024


class DiagnosticRecorder(ABC):
    """One recording per entry. All calls run on the HA event loop."""

    FORMAT: ClassVar[str]

    @abstractmethod
    def _project(
        self, panel: DscNeoCoordinator, msg: object, *, initial: bool
    ) -> dict[str, Any] | None:
        """Return only explicitly approved JSON fields, or None to skip this event."""

    def __init__(self) -> None:
        self._timer: asyncio.TimerHandle | None = None
        self._state = "idle"
        self._rows: list[str] = []
        self._aliases: dict[tuple[str, int], str] = {}
        self._size = 0
        self._start = 0.0

    @property
    def recording(self) -> bool:
        return self._state == "recording"

    def status(self) -> dict[str, Any]:
        return {"state": self._state, "count": len(self._rows)}

    def start(self, panel: DscNeoCoordinator) -> None:
        if self._state != "idle":
            raise ValueError("Clear the existing trace before recording again.")
        loop = asyncio.get_running_loop()
        self._state = "recording"
        self._start = loop.time()
        self._timer = loop.call_later(DURATION, self.stop, "timeout")
        self.capture(panel)

    def stop(self, reason: str = "stopped") -> None:
        if not self.recording:
            return
        if self._timer:
            self._timer.cancel()
        self._aliases.clear()
        self._state = reason
        self._timer = asyncio.get_running_loop().call_later(RETENTION, self.clear)

    def clear(self) -> None:
        if self._timer:
            self._timer.cancel()
            self._timer = None
        self._state = "idle"
        self._aliases.clear()
        self._rows = []
        self._size = 0

    def export(self) -> dict[str, Any]:
        if self.recording or self._state == "idle":
            raise ValueError("Stop recording before downloading a trace.")
        return {
            "format": self.FORMAT,
            "reason": self._state,
            "events": [json.loads(row) for row in self._rows],
        }

    def _alias(self, group: str, number: int) -> str:
        key = (group, number)
        if key not in self._aliases:
            self._aliases[key] = group + secrets.token_hex(6)
        return self._aliases[key]

    def capture(self, panel: DscNeoCoordinator, msg: object = None) -> None:
        """Observe after processing. Recorder errors must never interrupt dispatch."""
        if not self.recording:
            return
        try:
            elapsed = asyncio.get_running_loop().time() - self._start
            if elapsed >= DURATION:
                self.stop("timeout")
                return
            row = self._project(panel, msg, initial=not self._rows)
            if row is None:
                return
            # Freeze the snapshot immediately. ASCII makes this length a byte count.
            encoded = json.dumps(
                {**row, "ms": int(1000 * elapsed)}, ensure_ascii=True, allow_nan=False
            )
            self._size += len(encoded)
            if self._size > MAX_BYTES:
                self.stop("limit")
                return
            self._rows.append(encoded)
            if len(self._rows) >= MAX_ROWS:
                self.stop("limit")
        except Exception:
            self.stop("error")
