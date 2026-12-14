"""Judges whether the device on the serial line really communicates."""

from __future__ import annotations

from collections.abc import Callable
import time


class LinkMonitor:
    """Tracks answers of the device; has no Home Assistant dependency."""

    def __init__(
        self,
        tolerance: float = 0,
        lost_after: float = 60,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._tolerance = tolerance
        self._lost_after = lost_after
        self._clock = clock
        self._last_ok: float | None = None
        self._failing_since: float | None = None
        self._reported = False

    def ok(self) -> None:
        """The device answered."""
        self._last_ok = self._clock()
        self._failing_since = None
        self._reported = False

    def tolerated(self) -> bool:
        """May the device be silent now?  Never before its first answer."""
        return (
            self._last_ok is not None
            and self._clock() - self._last_ok <= self._tolerance
        )

    def failed(self) -> bool:
        """Note a failed poll; True once, when the loss has lasted long enough."""
        now = self._clock()
        if self._failing_since is None:
            self._failing_since = now
        if self._reported or now - self._failing_since < self._lost_after:
            return False
        self._reported = True
        return True
