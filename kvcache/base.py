"""Shared statistics base for all cache strategies."""
import threading
from collections import OrderedDict


class CacheStats:
    """Thread-safe hit/miss/eviction counters."""

    def __init__(self):
        self._lock = threading.RLock()
        self.hits = 0
        self.misses = 0
        self.evictions = 0
        self.inserts = 0

    def record_hit(self):
        with self._lock:
            self.hits += 1

    def record_miss(self):
        with self._lock:
            self.misses += 1

    def record_eviction(self):
        with self._lock:
            self.evictions += 1

    def record_insert(self):
        with self._lock:
            self.inserts += 1

    @property
    def requests(self):
        with self._lock:
            return self.hits + self.misses

    @property
    def hit_rate(self):
        with self._lock:
            return self.hits / self.requests if self.requests else 0.0

    def snapshot(self):
        with self._lock:
            return {
                "hits": self.hits, "misses": self.misses,
                "evictions": self.evictions, "inserts": self.inserts,
                "requests": self.requests, "hit_rate": round(self.hit_rate, 4),
            }

    def reset(self):
        with self._lock:
            self.hits = self.misses = self.evictions = self.inserts = 0

    def __repr__(self):
        s = self.snapshot()
        return (f"CacheStats(hits={s['hits']}, misses={s['misses']}, "
                f"hit_rate={s['hit_rate']:.1%})")


def _validate_capacity(capacity):
    if not isinstance(capacity, int) or capacity <= 0:
        raise ValueError("capacity must be a positive integer")


def make_lru_order():
    return OrderedDict()
