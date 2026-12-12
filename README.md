# kvcache

Multi-strategy in-memory caches — LRU, LFU, TTL, ARC — pure Python, zero dependencies.

## 用途

业务代码里 `functools.lru_cache` 只能 LRU，想要 LFU/TTL/自适应替换就得自己造轮子。kvcache 把四种经典缓存策略统一成同一套 API（`get/set/delete/clear` + 命中率统计 + 持久化 + 装饰器），可以直接用，也能对照学习各策略的实现差异。

## 四种策略

| 策略 | 淘汰依据 | 复杂度 | 适用场景 |
|------|---------|-------|---------|
| LRU | 最久未访问 | O(1) | 通用、局部性明显 |
| LFU | 访问次数最少 | O(1) 均摊 | 热点稳定 |
| TTL | 过期时间 + LRU | O(1) | 会话、临时数据 |
| ARC | 自适应近期/频率 | O(1) | 混合负载、扫描+热点 |

ARC 是最复杂的：维护 T1（最近一次访问）、T2（多次访问）两个 LRU 列表，加上 B1/B2 幽灵列表记录被淘汰的 key，用幽灵命中动态调整 T1 的目标大小 `p`——不需要手动调参。

## 示例

```python
from kvcache import LRUCache, ARCCache, cached

c = LRUCache(100)
c.set("a", 1)
c.get("a")           # 1
print(c.stats.snapshot())  # {'hits': 1, ... 'hit_rate': 1.0}

c.save("cache.json")
c2 = LRUCache.load("cache.json")

@cached(LRUCache(128))
def fib(n):
    return n if n < 2 else fib(n-1) + fib(n-2)

fib.cache_info()     # 命中率统计
```

## 测试

```bash
python -m unittest discover -s tests -v   # 28 tests
```

MIT License.
