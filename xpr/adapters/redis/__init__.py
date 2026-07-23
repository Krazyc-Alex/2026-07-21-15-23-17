"""Redis 适配器 — 缓存与 Pub/Sub 实现（M4）。

对外暴露公共 API：
    - 连接管理：create_redis_client, close_redis_client
    - 缓存：RedisCache（JSON 序列化 + TTL）
    - 发布订阅：RedisPubSub（events:{ctx}:{type} 频道）
    - 分布式锁：RedisLock（SET NX EX + Lua 原子释放）

依据 DB-090~103（Redis 数据结构、连接管理、Pub/Sub、分布式锁）。
"""

from xpr.adapters.redis.cache import RedisCache
from xpr.adapters.redis.client import close_redis_client, create_redis_client
from xpr.adapters.redis.lock import RedisLock
from xpr.adapters.redis.pubsub import RedisPubSub

__all__ = [
    "RedisCache",
    "RedisPubSub",
    "RedisLock",
    "create_redis_client",
    "close_redis_client",
]
