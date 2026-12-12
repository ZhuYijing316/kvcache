"""Function memoisation decorator backed by any kvcache cache."""
import functools
import threading


class CacheError(Exception):
    pass


def cached(cache, key_fn=None):
    """Memoise a function using *cache*.

    ``key_fn(*args, **kwargs)`` customises the cache key (default: ``args``
    plus sorted kwargs). Attach ``.cache`` and ``.cache_info()`` to the
    wrapped function for introspection.
    """
    def decorator(fn):
        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            key = key_fn(*args, **kwargs) if key_fn else (args, tuple(sorted(kwargs.items())))
            hit = cache.get(key, _MISS)
            if hit is not _MISS:
                return hit
            value = fn(*args, **kwargs)
            cache.set(key, value)
            return value

        wrapper.cache = cache
        wrapper.cache_info = lambda: cache.stats.snapshot()
        wrapper.cache_clear = lambda: cache.clear()
        return wrapper
    return decorator


class _Miss:
    pass


_MISS = _Miss()
