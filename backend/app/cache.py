import time
from collections import OrderedDict
from collections.abc import Callable
from threading import Lock
from typing import Any

# A session timeline can hold a few MB, so the count is what bounds memory.
MAX_ENTRIES = 100


class TTLCache:
    """Thread-safe; holds at most `max_entries`, dropping the least recently used."""

    def __init__(
        self, clock: Callable[[], float] = time.monotonic, max_entries: int = MAX_ENTRIES
    ) -> None:
        self._clock = clock
        self._max_entries = max_entries
        self._data: OrderedDict[tuple, tuple[float, Any]] = OrderedDict()
        self._lock = Lock()

    def get_or_set(self, key: tuple, ttl_seconds: float, producer: Callable[[], Any]) -> Any:
        now = self._clock()
        with self._lock:
            hit = self._data.get(key)
            if hit is not None and hit[0] > now:
                self._data.move_to_end(key)
                return hit[1]
        value = producer()
        with self._lock:
            current = self._clock()
            for stale in [k for k, (expires, _) in self._data.items() if expires <= current]:
                del self._data[stale]
            self._data[key] = (now + ttl_seconds, value)
            self._data.move_to_end(key)
            while len(self._data) > self._max_entries:
                self._data.popitem(last=False)
        return value

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


cache = TTLCache()
