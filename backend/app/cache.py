import time
from collections.abc import Callable
from threading import Lock
from typing import Any


class TTLCache:
    def __init__(self, clock: Callable[[], float] = time.monotonic) -> None:
        self._clock = clock
        self._data: dict[tuple, tuple[float, Any]] = {}
        self._lock = Lock()

    def get_or_set(self, key: tuple, ttl_seconds: float, producer: Callable[[], Any]) -> Any:
        now = self._clock()
        with self._lock:
            hit = self._data.get(key)
            if hit is not None and hit[0] > now:
                return hit[1]
        value = producer()
        with self._lock:
            self._data[key] = (now + ttl_seconds, value)
        return value

    def clear(self) -> None:
        with self._lock:
            self._data.clear()


cache = TTLCache()
