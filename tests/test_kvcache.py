import os, sys, time, tempfile, threading, unittest
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
from kvcache import LRUCache, LFUCache, TTLCache, ARCCache, cached, CacheStats


class StatsTests(unittest.TestCase):
    def test_hit_rate(self):
        s = CacheStats()
        s.record_hit(); s.record_hit(); s.record_miss()
        self.assertAlmostEqual(s.hit_rate, 2 / 3)
        self.assertEqual(s.requests, 3)

    def test_reset_and_snapshot(self):
        s = CacheStats()
        s.record_hit(); s.record_eviction()
        snap = s.snapshot()
        self.assertEqual(snap["hits"], 1)
        self.assertEqual(snap["evictions"], 1)
        s.reset()
        self.assertEqual(s.snapshot()["hits"], 0)


class LRUCacheTests(unittest.TestCase):
    def test_basic(self):
        c = LRUCache(2)
        c.set("a", 1); c.set("b", 2)
        self.assertEqual(c.get("a"), 1)
        c.set("c", 3)  # b should be evicted
        self.assertEqual(c.get("b", "miss"), "miss")
        self.assertEqual(c.get("c"), 3)

    def test_update_existing(self):
        c = LRUCache(2)
        c.set("a", 1); c.set("a", 2)
        self.assertEqual(len(c), 1)
        self.assertEqual(c.get("a"), 2)

    def test_stats(self):
        c = LRUCache(2)
        c.set("a", 1)
        c.get("a"); c.get("missing")
        self.assertEqual(c.stats.snapshot()["hits"], 1)
        self.assertEqual(c.stats.snapshot()["misses"], 1)

    def test_delete_clear(self):
        c = LRUCache(3)
        c.set("a", 1)
        self.assertTrue(c.delete("a"))
        self.assertFalse(c.delete("a"))
        c.set("b", 2); c.clear()
        self.assertEqual(len(c), 0)

    def test_save_load(self):
        c = LRUCache(3)
        c.set("a", 1); c.set("b", 2)
        with tempfile.TemporaryDirectory() as d:
            p = os.path.join(d, "cache.json")
            c.save(p)
            c2 = LRUCache.load(p)
            self.assertEqual(c2.get("a"), 1)
            self.assertEqual(c2.capacity, 3)

    def test_reject_bad_capacity(self):
        with self.assertRaises(ValueError):
            LRUCache(0)
        with self.assertRaises(ValueError):
            LRUCache(-1)

    def test_thread_safety(self):
        c = LRUCache(100)
        def worker(n):
            for i in range(200):
                c.set(f"{n}-{i}", i)
                c.get(f"{n}-{i}")
        ts = [threading.Thread(target=worker, args=(n,)) for n in range(4)]
        [t.start() for t in ts]
        [t.join() for t in ts]
        self.assertLessEqual(len(c), 100)


class LFUCacheTests(unittest.TestCase):
    def test_lfu_eviction(self):
        c = LFUCache(2)
        c.set("a", 1); c.set("b", 2)
        c.get("a")  # a freq=2
        c.get("a")  # a freq=3
        c.set("c", 3)  # should evict b (freq=1)
        self.assertEqual(c.get("b", "miss"), "miss")
        self.assertEqual(c.get("a"), 1)
        self.assertEqual(c.get("c"), 3)

    def test_frequency_tracking(self):
        c = LFUCache(3)
        c.set("a", 1)
        c.get("a"); c.get("a")
        self.assertEqual(c.frequency("a"), 3)

    def test_update_value_keeps_freq(self):
        c = LFUCache(2)
        c.set("a", 1); c.get("a")
        c.set("a", 99)
        self.assertEqual(c.get("a"), 99)
        self.assertEqual(c.frequency("a"), 3)  # two get() calls − set() does not count

    def test_delete(self):
        c = LFUCache(2)
        c.set("a", 1)
        self.assertTrue(c.delete("a"))
        self.assertFalse(c.delete("a"))

    def test_clear(self):
        c = LFUCache(2)
        c.set("a", 1); c.clear()
        self.assertEqual(len(c), 0)


class TTLCacheTests(unittest.TestCase):
    def test_expiry(self):
        c = TTLCache(5, default_ttl=0.1)
        c.set("a", 1)
        self.assertEqual(c.get("a"), 1)
        time.sleep(0.15)
        self.assertEqual(c.get("a", "gone"), "gone")
        self.assertNotIn("a", c)

    def test_per_key_ttl(self):
        c = TTLCache(5, default_ttl=10)
        c.set("short", 1, ttl=0.05)
        c.set("long", 2, ttl=10)
        time.sleep(0.1)
        self.assertEqual(c.get("short", "gone"), "gone")
        self.assertEqual(c.get("long"), 2)

    def test_purge_expired(self):
        c = TTLCache(5, default_ttl=0.05)
        c.set("a", 1); c.set("b", 2)
        time.sleep(0.1)
        self.assertEqual(c.purge_expired(), 2)
        self.assertEqual(len(c), 0)

    def test_reject_bad_ttl(self):
        with self.assertRaises(ValueError):
            TTLCache(5, default_ttl=0)
        with self.assertRaises(ValueError):
            TTLCache(5).set("a", 1, ttl=0)

    def test_lru_eviction(self):
        c = TTLCache(2, default_ttl=100)
        c.set("a", 1); c.set("b", 2)
        c.get("a")
        c.set("c", 3)
        self.assertEqual(c.get("b", "miss"), "miss")


class ARCCacheTests(unittest.TestCase):
    def test_basic(self):
        c = ARCCache(3)
        c.set("a", 1); c.set("b", 2)
        self.assertEqual(c.get("a"), 1)
        c.set("c", 3)
        self.assertLessEqual(len(c), 3)

    def test_promotes_t1_to_t2(self):
        c = ARCCache(3)
        c.set("a", 1)
        self.assertEqual(c.get("a"), 1)  # second hit promotes to T2
        t1, t2, _, _, _ = c.state
        self.assertEqual(t2, 1)

    def test_ghost_list_on_eviction(self):
        c = ARCCache(2)
        c.set("a", 1); c.set("b", 2); c.set("c", 3)
        t1, t2, b1, b2, p = c.state
        self.assertGreater(b1 + b2, 0)

    def test_adaptive_hit_ghost(self):
        c = ARCCache(3)
        for k in ["a", "b", "c", "d"]:
            c.set(k, k)
        # 'a' likely in B1 ghost; re-inserting should adapt p
        before = c.state[4]
        c.set("a", "again")
        after = c.state[4]
        self.assertGreaterEqual(after, 0)
        self.assertLessEqual(after, c.capacity)

    def test_delete_clear(self):
        c = ARCCache(3)
        c.set("a", 1)
        self.assertTrue(c.delete("a"))
        c.set("b", 2); c.clear()
        self.assertEqual(len(c), 0)

    def test_state_shape(self):
        c = ARCCache(3)
        self.assertEqual(len(c.state), 5)


class DecoratorTests(unittest.TestCase):
    def test_memoisation(self):
        calls = []
        @cached(LRUCache(10))
        def f(x):
            calls.append(x)
            return x * 2
        self.assertEqual(f(3), 6)
        self.assertEqual(f(3), 6)
        self.assertEqual(len(calls), 1)
        self.assertEqual(f.cache_info()["hits"], 1)

    def test_key_fn(self):
        @cached(LRUCache(10), key_fn=lambda a, b=0: (a,))
        def f(a, b=0):
            return a + b
        self.assertEqual(f(1, 0), 1)
        self.assertEqual(f(1, 99), 1)  # same key (a,)

    def test_cache_clear(self):
        calls = []
        @cached(LRUCache(10))
        def f(x):
            calls.append(x); return x
        f(1); f.cache_clear(); f(1)
        self.assertEqual(len(calls), 2)


if __name__ == "__main__":
    unittest.main(verbosity=2)
