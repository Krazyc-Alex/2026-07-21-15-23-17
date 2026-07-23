"""Redis 缓存操作 — 结构化缓存读写（带 TTL）。

依据 DB-090~098（缓存数据结构、Key 格式、TTL 规范）。
所有缓存 Key 使用 `{类型}:{标识}` 格式（依据 DB-097），且必须设置 TTL（依据 DB-098 禁止永久缓存）。

本模块提供类型安全的 JSON 序列化缓存，读写均异步（不阻塞事件循环，依据 DB-110）。
"""

from __future__ import annotations

import json
from typing import Any, cast

from redis.asyncio import Redis


class RedisCache:
    """Redis 缓存客户端。

    提供 JSON 序列化的 get/set/delete，所有写入强制 TTL（依据 DB-098）。
    """

    def __init__(self, client: Redis) -> None:
        self._client = client

    async def get_json(self, key: str) -> Any | None:
        """读取并按 JSON 反序列化。

        Args:
            key: 缓存键。

        Returns:
            反序列化后的对象，不存在时返回 None。
        """
        raw = await self._client.get(key)
        if raw is None:
            return None
        return json.loads(raw)

    async def set_json(self, key: str, value: Any, ttl_seconds: int) -> None:
        """JSON 序列化写入（带 TTL）。

        Args:
            key: 缓存键。
            value: 任意可 JSON 序列化对象。
            ttl_seconds: 生存时间（秒），依据 DB-098 必须 > 0。
        """
        if ttl_seconds <= 0:
            raise ValueError(f"TTL 必须大于 0（禁止永久缓存），收到: {ttl_seconds}")
        await self._client.set(key, json.dumps(value, ensure_ascii=False), ex=ttl_seconds)

    async def get_raw(self, key: str) -> str | None:
        """读取原始字符串。"""
        value = await self._client.get(key)
        return cast("str | None", value)

    async def set_raw(self, key: str, value: str, ttl_seconds: int) -> None:
        """写入原始字符串（带 TTL）。"""
        if ttl_seconds <= 0:
            raise ValueError(f"TTL 必须大于 0（禁止永久缓存），收到: {ttl_seconds}")
        await self._client.set(key, value, ex=ttl_seconds)

    async def delete(self, key: str) -> int:
        """删除键，返回删除数量。"""
        return await self._client.delete(key)

    async def exists(self, key: str) -> bool:
        """判断键是否存在。"""
        return bool(await self._client.exists(key))

    async def ttl(self, key: str) -> int:
        """返回键剩余 TTL（秒），-1 表示无过期，-2 表示不存在。"""
        return await self._client.ttl(key)

    async def expire(self, key: str, ttl_seconds: int) -> bool:
        """设置/更新键的 TTL。"""
        return bool(await self._client.expire(key, ttl_seconds))
