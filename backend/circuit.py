"""A per-process circuit breaker; only one recovery probe is allowed at a time."""

import threading
import time


class CircuitOpen(Exception):
    pass


class CircuitBreaker:
    def __init__(self):
        self._lock = threading.Lock()
        self.reset()

    def reset(self):
        with self._lock:
            self._epoch = getattr(self, "_epoch", 0) + 1
            self._failures = 0
            self._until = 0
            self._probing = False

    def acquire(self):
        with self._lock:
            if self._until:
                if time.monotonic() < self._until or self._probing:
                    raise CircuitOpen()
                self._probing = True
            return self._epoch, self._probing

    def complete(self, ticket, success, threshold, cooldown):
        with self._lock:
            if ticket[0] != self._epoch:
                return  # A response from before the last state transition is stale.
            if success:
                self._failures = 0
                if ticket[1]:
                    self._until = 0
                    self._probing = False
                    self._epoch += 1
            else:
                self._failures += 1
                if ticket[1] or self._failures >= threshold:
                    self._until = time.monotonic() + cooldown
                    self._probing = False
                    self._epoch += 1

    def cancel(self, ticket):
        """Admission failed before a network probe; preserve the failure history."""
        with self._lock:
            if ticket[0] == self._epoch and ticket[1]:
                self._probing = False

    def snapshot(self):
        with self._lock:
            return {
                "state": "half_open" if self._probing else "open" if self._until else "closed",
                "failures": self._failures,
                "retry_after_seconds": round(max(0, self._until - time.monotonic()), 2),
            }


primary_circuit = CircuitBreaker()
