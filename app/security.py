"""
Sam - Protection for the hosted version

Small, in-memory safeguards. They reset when the server restarts, so they
are a first line of defence, not a complete one. The access token is what
really protects Sam.
"""

import os
import time
from collections import defaultdict, deque
from datetime import datetime, timezone
from threading import Lock

MAX_BODY_BYTES = 200_000

FAILURE_LIMIT = 10          # wrong tokens allowed per address...
FAILURE_WINDOW = 15 * 60    # ...within this many seconds

# Everything is served from this site only. Sketches arrive as data: images.
CONTENT_SECURITY_POLICY = (
    "default-src 'self'; img-src 'self' data:; style-src 'self'; "
    "script-src 'self'; connect-src 'self'; manifest-src 'self'; "
    "worker-src 'self'; object-src 'none'; base-uri 'none'; "
    "form-action 'none'; frame-ancestors 'none'"
)
SECURITY_HEADERS = {
    "Content-Security-Policy": CONTENT_SECURITY_POLICY,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Permissions-Policy": "camera=(), geolocation=(), payment=()",
}


def client_address(request):
    """
    The caller's address. Behind a proxy (set SAM_TRUST_PROXY=1) it is the
    last address the proxy wrote, which the caller cannot fake.
    """
    if os.getenv("SAM_TRUST_PROXY") == "1":
        forwarded = request.headers.get("x-forwarded-for", "")
        parts = [part.strip() for part in forwarded.split(",") if part.strip()]

        if parts:
            return parts[-1]

    return request.client.host if request.client else "unknown"


class FailureLimiter:
    """Blocks an address after too many wrong tokens."""

    def __init__(self, limit=FAILURE_LIMIT, window=FAILURE_WINDOW):
        self.limit, self.window = limit, window
        self._failures = defaultdict(deque)
        self._lock = Lock()

    def _recent(self, address, now):
        queue = self._failures[address]

        while queue and now - queue[0] > self.window:
            queue.popleft()

        return queue

    def blocked(self, address, now=None):
        now = time.monotonic() if now is None else now

        with self._lock:
            return len(self._recent(address, now)) >= self.limit

    def record(self, address, now=None):
        now = time.monotonic() if now is None else now

        with self._lock:
            self._recent(address, now).append(now)

            # Keep memory small if many different addresses misbehave.
            if len(self._failures) > 10_000:
                for key in list(self._failures)[:5_000]:
                    self._failures.pop(key, None)

    def reset(self):
        with self._lock:
            self._failures.clear()


class DailyCap:
    """A limit on answered requests per day (UTC). 0 means no limit."""

    def __init__(self):
        self._day, self._count, self._lock = None, 0, Lock()

    @staticmethod
    def limit():
        default = "300" if os.getenv("SAM_MODE") == "cloud" else "0"

        try:
            return int(os.getenv("SAM_DAILY_LIMIT", default))
        except ValueError:
            return int(default)

    def allow(self):
        limit = self.limit()

        if limit <= 0:
            return True

        today = datetime.now(timezone.utc).date()

        with self._lock:
            if self._day != today:
                self._day, self._count = today, 0

            if self._count >= limit:
                return False

            self._count += 1
            return True

    def reset(self):
        with self._lock:
            self._day, self._count = None, 0


failures = FailureLimiter()
daily_cap = DailyCap()
