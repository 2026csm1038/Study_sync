"""A tiny in-process cache with a time limit, used to save round trips to Supabase.

Why: every request used to cost one call to Supabase Auth (who is this token?) and one to the database
(what is their role?) before any real work started, and lists that almost never change (departments,
courses) were fetched again on every page. Each of those calls is a network round trip.

Rules of use:
  * only cache what is safe to be a little stale (the TTL is the worst case)
  * every write that changes cached data must call `invalidate` so an admin sees their own edit at once
  * it lives in one server process; with several workers each has its own copy, so keep TTLs short
"""
import threading
import time
from collections.abc import Callable
from typing import Any

_MISSING = object()


class TTLCache:
    def __init__(self, max_entries: int = 2000):
        self._data: dict[Any, tuple[float, Any]] = {}
        self._lock = threading.Lock()
        self._max = max_entries

    def get(self, key: Any) -> Any:
        """The cached value, or None if it is missing or too old."""
        with self._lock:
            hit = self._data.get(key)
            if hit is None:
                return None
            expires, value = hit
            if expires <= time.monotonic():
                del self._data[key]
                return None
            return value

    def set(self, key: Any, value: Any, ttl: float) -> None:
        if ttl <= 0:
            return
        with self._lock:
            if len(self._data) >= self._max:
                # drop the entry closest to expiring
                oldest = min(self._data, key=lambda k: self._data[k][0])
                del self._data[oldest]
            self._data[key] = (time.monotonic() + ttl, value)

    def get_or_set(self, key: Any, ttl: float, make: Callable[[], Any]) -> Any:
        value = self.get(key)
        if value is None:
            value = make()
            self.set(key, value, ttl)
        return value

    def delete(self, key: Any) -> None:
        with self._lock:
            self._data.pop(key, None)

    def clear_prefix(self, prefix: str) -> None:
        """Forget every entry whose key is a tuple starting with `prefix`."""
        with self._lock:
            for key in [k for k in self._data if isinstance(k, tuple) and k and k[0] == prefix]:
                del self._data[key]

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


# departments and the student-facing course list (see repositories/departments.py and courses.py)
catalog = TTLCache()
# logged-in users, keyed by a hash of their access token (see deps.py)
sessions = TTLCache()

CATALOG_TTL_SECONDS = 30
