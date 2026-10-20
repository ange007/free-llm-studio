"""`rigcore.common.backoff` - a pass that finds the same thing wrong with the same room again waits longer and says it once.

rig-bridge-2026-10-06-review-calibration: the bridge log held 8,354 lines for one unreadable room (72a17170, a fix
round that waited on "room cannot be read" every pass) and 1,720 identical "went ... on LLMTimeoutError" lines for
96a5463c in 48 hours - each one also a request to the canvas. A room that cannot be read, or sits in error with nothing
new, is asked again after `base`, `2*base`, `4*base` ... seconds up to `cap`, and the log line is written when the
state changes, not on every attempt. A change in the state (a new event count, another reason) starts over.
Standard library only; the clock is injectable.
"""
import time

BASE_SECONDS = 30.0
CAP_SECONDS = 3600.0


class Backoff:
    """Per-key exponential wait with a state signature: `due`, `miss`, `clear`, and `changed` for log-once alone."""

    def __init__(self, base=BASE_SECONDS, cap=CAP_SECONDS, clock=time.time):
        self.base, self.cap, self.clock = float(base), float(cap), clock
        self._rows = {}
        self._said = {}

    def due(self, key):
        """Whether `key` may be tried now: never missed, or its wait is over."""
        row = self._rows.get(key)
        return row is None or self.clock() >= row["next"]

    def miss(self, key, state=None):
        """Record one more failed try of `key` in `state`. Returns True when the state is new (the caller logs it);
        the wait doubles while the state stays the same and starts over when it changes."""
        row = self._rows.get(key)
        new = row is None or row["state"] != state
        misses = 1 if new else row["misses"] + 1
        wait = min(self.cap, self.base * (2 ** (misses - 1)))
        self._rows[key] = {"state": state, "misses": misses, "next": self.clock() + wait}
        return new

    def changed(self, key, state):
        """True the first time `key` is seen in `state` and whenever it moves to another one; no schedule."""
        if key in self._said and self._said[key] == state:
            return False
        self._said[key] = state
        return True

    def wait_left(self, key):
        row = self._rows.get(key)
        return max(0.0, row["next"] - self.clock()) if row else 0.0

    def clear(self, key):
        self._rows.pop(key, None)
        self._said.pop(key, None)


__all__ = ["BASE_SECONDS", "Backoff", "CAP_SECONDS"]
