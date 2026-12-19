"""Slowing down password guessing.

After `max_attempts` wrong passwords for the same user (from the same address) within
`window_seconds`, further attempts are refused until the oldest failure is `window_seconds`
old. A correct password clears the counter. Everything lives in memory, so restarting the
server also resets it (acceptable for a local, single-computer application).
"""
import threading
import time


class AttemptLimiter:
    def __init__(self, max_attempts=5, window_seconds=300, clock=time.monotonic):
        self.max_attempts = max_attempts
        self.window = window_seconds
        self.clock = clock
        self._failures = {}
        self._lock = threading.Lock()

    def _recent(self, key, now):
        recent = [t for t in self._failures.get(key, []) if now - t < self.window]
        if recent:
            self._failures[key] = recent
        else:
            self._failures.pop(key, None)
        return recent

    def seconds_to_wait(self, key):
        """0 if another attempt is allowed, otherwise how many seconds to wait."""
        with self._lock:
            now = self.clock()
            recent = self._recent(key, now)
            if len(recent) < self.max_attempts:
                return 0
            return max(1, int(recent[0] + self.window - now) + 1)

    def register_failure(self, key):
        """Record one wrong attempt for this key."""
        with self._lock:
            now = self.clock()
            self._recent(key, now)
            self._failures.setdefault(key, []).append(now)
            if len(self._failures) > 5000:               # never grow without limit
                oldest = sorted(self._failures, key=lambda k: self._failures[k][-1])[:1000]
                for old in oldest:
                    self._failures.pop(old, None)

    def reset(self, key):
        """Forget the failures of this key (after a success)."""
        with self._lock:
            self._failures.pop(key, None)
