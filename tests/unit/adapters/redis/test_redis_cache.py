"""M4 Redis 缓存测试（依据 DB-090~098）。

使用 mock Redis 客户端，不依赖真实 Redis 服务。
"""

from __future__ import annotations

from unittest.mock import AsyncMock

from xpr.adapters.redis.cache import RedisCache


def _cache() -> tuple[RedisCache, AsyncMock]:
    client = AsyncMock()
    return RedisCache(client), client


class TestRedisCache:
    """RedisCache 测试。"""

    async def test_get_json_parses(self) -> None:
        cache, client = _cache()
        client.get.return_value = '{"a": 1}'
        assert await cache.get_json("k") == {"a": 1}

    async def test_get_json_none(self) -> None:
        cache, client = _cache()
        client.get.return_value = None
        assert await cache.get_json("k") is None

    async def test_set_json_requires_ttl(self) -> None:
        cache, client = _cache()
        await cache.set_json("k", {"a": 1}, ttl_seconds=10)
        client.set.assert_awaited_once()

    async def test_set_json_rejects_zero_ttl(self) -> None:
        cache, client = _cache()
        import pytest

        with pytest.raises(ValueError, match="TTL"):
            await cache.set_json("k", {"a": 1}, ttl_seconds=0)

    async def test_get_raw(self) -> None:
        cache, client = _cache()
        client.get.return_value = "raw-value"
        assert await cache.get_raw("k") == "raw-value"

    async def test_set_raw_requires_ttl(self) -> None:
        cache, client = _cache()
        await cache.set_raw("k", "v", ttl_seconds=5)
        client.set.assert_awaited_once()

    async def test_set_raw_rejects_negative_ttl(self) -> None:
        cache, client = _cache()
        import pytest

        with pytest.raises(ValueError, match="TTL"):
            await cache.set_raw("k", "v", ttl_seconds=-1)

    async def test_delete(self) -> None:
        cache, client = _cache()
        client.delete.return_value = 1
        await cache.delete("k")
        client.delete.assert_awaited_once_with("k")

    async def test_exists(self) -> None:
        cache, client = _cache()
        client.exists.return_value = 1
        assert await cache.exists("k") == 1

    async def test_ttl(self) -> None:
        cache, client = _cache()
        client.ttl.return_value = 30
        assert await cache.ttl("k") == 30

    async def test_expire(self) -> None:
        cache, client = _cache()
        client.expire.return_value = True
        assert await cache.expire("k", 30) is True
