"""LRU / LFU / TTL / ARC cache implementations."""
import heapq
import json
import os
import threading
import time
from collections import OrderedDict, defaultdict

from .base import CacheStats, _validate_capacity


class LRUCache:
    """Least-Recently-Used cache. O(1) get/set via OrderedDict."""

    def __init__(self, capacity):
        _validate_capacity(capacity)
        self.capacity = capacity
        self._data = OrderedDict()
        self._lock = threading.RLock()
        self.stats = CacheStats()

    def get(self, key, default=None):
        with self._lock:
            if key in self._data:
                self._data.move_to_end(key)
                self.stats.record_hit()
                return self._data[key]
            self.stats.record_miss()
            return default

    def set(self, key, value):
        with self._lock:
            if key in self._data:
                self._data[key] = value
                self._data.move_to_end(key)
            else:
                self._data[key] = value
                self.stats.record_insert()
                if len(self._data) > self.capacity:
                    self._data.popitem(last=False)
                    self.stats.record_eviction()
        return True

    def delete(self, key):
        with self._lock:
            if key in self._data:
                del self._data[key]
                return True
            return False

    def clear(self):
        with self._lock:
            self._data.clear()

    def __contains__(self, key):
        with self._lock:
            return key in self._data

    def __len__(self):
        with self._lock:
            return len(self._data)

    def keys(self):
        with self._lock:
            return list(self._data.keys())

    def save(self, path):
        with self._lock:
            data = list(self._data.items())
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"capacity": self.capacity, "items": data}, f, ensure_ascii=False)

    @classmethod
    def load(cls, path):
        with open(path, "r", encoding="utf-8") as f:
            d = json.load(f)
        c = cls(d["capacity"])
        for k, v in d["items"]:
            c.set(k, v)
        return c


class LFUCache:
    """Least-Frequently-Used cache with O(1) amortised operations.

    Uses a frequency -> OrderedDict mapping plus a min-frequency pointer.
    Ties are broken by LRU within the same frequency.
    """

    def __init__(self, capacity):
        _validate_capacity(capacity)
        self.capacity = capacity
        self._data = {}                 # key -> (value, freq)
        self._freq = defaultdict(OrderedDict)  # freq -> OrderedDict of keys
        self._min_freq = 0
        self._lock = threading.RLock()
        self.stats = CacheStats()

    def _touch(self, key):
        value, freq = self._data[key]
        del self._freq[freq][key]
        if not self._freq[freq]:
            del self._freq[freq]
            if self._min_freq == freq:
                self._min_freq = freq + 1
        self._data[key] = (value, freq + 1)
        self._freq[freq + 1][key] = None
        return value

    def get(self, key, default=None):
        with self._lock:
            if key in self._data:
                self.stats.record_hit()
                return self._touch(key)
            self.stats.record_miss()
            return default

    def set(self, key, value):
        with self._lock:
            if key in self._data:
                # Updating a value does not count as an access; frequency
                # only changes on get(), matching standard LFU semantics.
                freq = self._data[key][1]
                self._freq[freq][key] = None
                self._freq[freq].move_to_end(key)
                self._data[key] = (value, freq)
            else:
                self._data[key] = (value, 1)
                self._freq[1][key] = None
                self._min_freq = 1
                self.stats.record_insert()
                if len(self._data) > self.capacity:
                    victim, _ = self._freq[self._min_freq].popitem(last=False)
                    if not self._freq[self._min_freq]:
                        del self._freq[self._min_freq]
                    del self._data[victim]
                    self.stats.record_eviction()
        return True

    def delete(self, key):
        with self._lock:
            if key not in self._data:
                return False
            _, freq = self._data[key]
            del self._freq[freq][key]
            del self._data[key]
            if not self._freq[freq]:
                del self._freq[freq]
                if self._min_freq == freq:
                    self._min_freq = freq + 1
            return True

    def clear(self):
        with self._lock:
            self._data.clear()
            self._freq.clear()
            self._min_freq = 0

    def __contains__(self, key):
        with self._lock:
            return key in self._data

    def __len__(self):
        with self._lock:
            return len(self._data)

    def frequency(self, key):
        with self._lock:
            return self._data[key][1] if key in self._data else 0


class TTLCache:
    """LRU cache where entries expire after a per-key or default TTL."""

    def __init__(self, capacity, default_ttl=60.0):
        _validate_capacity(capacity)
        if default_ttl <= 0:
            raise ValueError("ttl must be positive")
        self.capacity = capacity
        self.default_ttl = default_ttl
        self._data = OrderedDict()   # key -> (value, expires_at)
        self._lock = threading.RLock()
        self.stats = CacheStats()

    def _expired(self, key, now):
        entry = self._data.get(key)
        return entry is not None and entry[1] <= now

    def _purge_one(self, key):
        del self._data[key]
        self.stats.record_eviction()

    def get(self, key, default=None):
        with self._lock:
            now = time.time()
            if self._expired(key, now):
                self._purge_one(key)
                self.stats.record_miss()
                return default
            if key in self._data:
                value, _ = self._data[key]
                self._data.move_to_end(key)
                self.stats.record_hit()
                return value
            self.stats.record_miss()
            return default

    def set(self, key, value, ttl=None):
        with self._lock:
            now = time.time()
            ttl = self.default_ttl if ttl is None else ttl
            if ttl <= 0:
                raise ValueError("ttl must be positive")
            if key in self._data:
                self._data[key] = (value, now + ttl)
                self._data.move_to_end(key)
            else:
                self._data[key] = (value, now + ttl)
                self.stats.record_insert()
                if len(self._data) > self.capacity:
                    # drop oldest (front) — also purge any expired at front
                    self._data.popitem(last=False)
                    self.stats.record_eviction()
        return True

    def purge_expired(self):
        with self._lock:
            now = time.time()
            dead = [k for k, (_, exp) in self._data.items() if exp <= now]
            for k in dead:
                self._purge_one(k)
            return len(dead)

    def delete(self, key):
        with self._lock:
            return self._data.pop(key, None) is not None

    def clear(self):
        with self._lock:
            self._data.clear()

    def __contains__(self, key):
        with self._lock:
            if self._expired(key, time.time()):
                return False
            return key in self._data

    def __len__(self):
        with self._lock:
            return len(self._data)


class ARCCache:
    """Adaptive Replacement Cache (Nimrod Megiddo & Dharmendra Modha).

    Maintains two LRU lists:
      - T1: recency  (recently seen once)
      - T2: frequency (recently seen more than once)
    plus ghost lists B1/B2 that remember evicted keys to adapt the target
    size of T1. This gives LRU-like behaviour on one-time scans and LFU-like
    behaviour on repeated access without manual tuning.
    """

    def __init__(self, capacity):
        _validate_capacity(capacity)
        self.capacity = capacity
        self.p = 0                       # target size of T1
        self._t1 = OrderedDict()         # key -> value
        self._t2 = OrderedDict()         # key -> value
        self._b1 = OrderedDict()         # ghost recency
        self._b2 = OrderedDict()         # ghost frequency
        self._lock = threading.RLock()
        self.stats = CacheStats()

    def _replace(self):
        c = self.capacity
        if len(self._t1) >= 1 and (len(self._t1) > self.p or
                                   (len(self._t1) == self.p and len(self._b2) > 0)):
            key, _ = self._t1.popitem(last=False)
            self._b1[key] = None
        else:
            key, _ = self._t2.popitem(last=False)
            self._b2[key] = None
        self.stats.record_eviction()

    def _adapt(self, key, in_b1):
        if in_b1:
            self.p = min(self.p + 1, self.capacity)
        else:
            self.p = max(self.p - 1, 0)
        # ghost lists are capped so they don't grow without bound
        while len(self._b1) > self.capacity:
            self._b1.popitem(last=False)
        while len(self._b2) > self.capacity:
            self._b2.popitem(last=False)

    def get(self, key, default=None):
        with self._lock:
            if key in self._t1:
                value = self._t1.pop(key)
                self._t2[key] = value
                self.stats.record_hit()
                return value
            if key in self._t2:
                self._t2.move_to_end(key)
                self.stats.record_hit()
                return self._t2[key]
            self.stats.record_miss()
            return default

    def set(self, key, value):
        with self._lock:
            if key in self._t1:
                self._t1[key] = value
                self._t1.move_to_end(key)
                return True
            if key in self._t2:
                self._t2[key] = value
                self._t2.move_to_end(key)
                return True

            in_b1 = key in self._b1
            in_b2 = key in self._b2
            if in_b1 or in_b2:
                self._adapt(key, in_b1)
                if in_b1:
                    del self._b1[key]
                else:
                    del self._b2[key]
                self._t2[key] = value
            else:
                self._t1[key] = value

            if len(self._t1) + len(self._t2) > self.capacity:
                self._replace()
            self.stats.record_insert()
        return True

    def delete(self, key):
        with self._lock:
            return bool(self._t1.pop(key, None) or self._t2.pop(key, None))

    def clear(self):
        with self._lock:
            self._t1.clear(); self._t2.clear()
            self._b1.clear(); self._b2.clear()
            self.p = 0

    def __contains__(self, key):
        with self._lock:
            return key in self._t1 or key in self._t2

    def __len__(self):
        with self._lock:
            return len(self._t1) + len(self._t2)

    @property
    def state(self):
        """(len(T1), len(T2), len(B1), len(B2), p) — useful for debugging ARC."""
        with self._lock:
            return (len(self._t1), len(self._t2), len(self._b1), len(self._b2), self.p)
