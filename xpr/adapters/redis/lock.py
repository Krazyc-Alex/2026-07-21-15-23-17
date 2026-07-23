"""Redis 分布式锁 — 原子加锁与释放。

依据 DB-099（SET NX EX 原子加锁）、DB-100（锁持有时间 ≤ 30s，需续期则拆分）。
释放锁使用 Lua 脚本保证原子性：仅当持锁者匹配时才删除（避免误删他人锁，依据 DB-099）。

Key 格式：`lock:{resource}`（依据 DB-097）。
"""

from __future__ import annotations

import time
import uuid

from redis.asyncio import Redis

# 释放锁 Lua 脚本：仅当当前值等于持锁者时才删除（原子操作）
_LUA_UNLOCK = """
if redis.call("get", KEYS[1]) == ARGV[1] then
    return redis.call("del", KEYS[1])
else
    return 0
end
"""


class RedisLock:
    """Redis 分布式锁。

    使用 SET key value NX EX 原子加锁（依据 DB-099）。
    锁的 value 包含持有者标识（实例 ID + 时间戳），释放时校验持有者（Lua 原子操作）。
    """

    def __init__(self, client: Redis, instance_id: str | None = None) -> None:
        """初始化分布式锁。

        Args:
            client: Redis 客户端。
            instance_id: 实例标识（用于锁 value），None 时自动生成 UUID。
        """
        self._client = client
        self._instance_id = instance_id or str(uuid.uuid4())

    def _lock_key(self, resource: str) -> str:
        """构造锁 Key（lock:{resource}，依据 DB-097）。"""
        return f"lock:{resource}"

    def _lock_value(self) -> str:
        """构造锁 value（实例标识 + 时间戳，依据 DB-099）。"""
        return f"{self._instance_id}:{time.time()}"

    async def acquire(
        self,
        resource: str,
        ttl_seconds: int = 30,
        retry_times: int = 0,
        retry_interval: float = 0.1,
    ) -> str | None:
        """尝试获取锁。

        依据 DB-100：锁持有时间不超过 30 秒；如需更长持有需续期（watchdog）或拆分。

        Args:
            resource: 资源标识（锁 Key 后缀）。
            ttl_seconds: 锁过期时间（秒），默认 30（依据 DB-100）。
            retry_times: 获取失败后的重试次数（默认 0 表示不重试）。
            retry_interval: 重试间隔（秒）。

        Returns:
            锁令牌（value），获取成功；None 表示获取失败（含重试后）。
        """
        if ttl_seconds > 30:
            raise ValueError(f"锁 TTL 不得超过 30 秒（依据 DB-100），收到: {ttl_seconds}")
        key = self._lock_key(resource)
        value = self._lock_value()
        for attempt in range(retry_times + 1):
            acquired = await self._client.set(key, value, nx=True, ex=ttl_seconds)
            if acquired:
                return value
            if attempt < retry_times:
                await _sleep(retry_interval)
        return None

    async def release(self, resource: str, token: str) -> bool:
        """释放锁（仅当持锁者匹配）。

        Args:
            resource: 资源标识。
            token: 加锁时返回的令牌（value）。

        Returns:
            True 表示成功释放，False 表示令牌不匹配或锁不存在。
        """
        key = self._lock_key(resource)
        result = await self._client.eval(_LUA_UNLOCK, 1, key, token)
        return bool(result)

    async def is_locked(self, resource: str) -> bool:
        """判断资源是否被加锁。"""
        return await self._client.exists(self._lock_key(resource)) == 1

    async def extend(self, resource: str, token: str, ttl_seconds: int = 30) -> bool:
        """续期锁（watchdog，依据 DB-100）。

        仅当持锁者匹配时续期，避免误改他人锁。

        Args:
            resource: 资源标识。
            token: 锁令牌。
            ttl_seconds: 新过期时间（秒），默认 30。

        Returns:
            True 表示续期成功。
        """
        if ttl_seconds > 30:
            raise ValueError(f"锁 TTL 不得超过 30 秒（依据 DB-100），收到: {ttl_seconds}")
        key = self._lock_key(resource)
        # 仅当 value 匹配时续期
        lua = """
        if redis.call("get", KEYS[1]) == ARGV[1] then
            return redis.call("expire", KEYS[1], ARGV[2])
        else
            return 0
        end
        """
        result = await self._client.eval(lua, 1, key, token, ttl_seconds)
        return bool(result)


async def _sleep(seconds: float) -> None:
    """异步休眠（隔离 time.sleep 以适配测试 mock）。"""
    import asyncio

    await asyncio.sleep(seconds)
