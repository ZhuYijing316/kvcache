"""kvcache — multi-strategy in-memory caches with stats and persistence.

Strategies: LRU, LFU, TTL (time-aware LRU), ARC (adaptive replacement cache).
All are thread-safe, expose hit/miss counters, and can snapshot/restore to disk.

    from kvcache import LRUCache, cached
    c = LRUCache(100)
    c.set("a", 1); c.get("a")

    @cached(LRUCache(128))
    def expensive(x): ...
"""
from .base import CacheStats
from .policies import LRUCache, LFUCache, TTLCache, ARCCache
from .decorator import cached, CacheError

__all__ = ["CacheStats", "LRUCache", "LFUCache", "TTLCache", "ARCCache", "cached", "CacheError"]
__version__ = "0.1.0"
