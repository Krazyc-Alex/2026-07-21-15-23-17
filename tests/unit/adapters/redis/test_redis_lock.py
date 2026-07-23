"""M4 Redis 分布式锁测试（依据 DB-099~100）。

使用 mock Redis 客户端，不依赖真实 Redis 服务。
"""

from __future__ import annotations

from unittest.mock import AsyncMock

import pytest

from xpr.adapters.redis.lock import RedisLock


def _lock() -> tuple[RedisLock, AsyncMock]:
    client = AsyncMock()
    return RedisLock(client, instance_id="inst-1"), client


class TestRedisLock:
    """RedisLock 测试。"""

    async def test_acquire_success_returns_token(self) -> None:
        lock, client = _lock()
        client.set.return_value = True
        token = await lock.acquire("resource")
        assert token is not None
        assert token.startswith("inst-1:")

    async def test_acquire_failure_returns_none(self) -> None:
        lock, client = _lock()
        client.set.return_value = None
        assert await lock.acquire("resource") is None

    async def test_acquire_rejects_ttl_over_30(self) -> None:
        lock, client = _lock()
        with pytest.raises(ValueError, match="30"):
            await lock.acquire("resource", ttl_seconds=31)

    async def test_release_success(self) -> None:
        lock, client = _lock()
        client.eval.return_value = 1
        assert await lock.release("resource", "token") is True

    async def test_release_failure(self) -> None:
        lock, client = _lock()
        client.eval.return_value = 0
        assert await lock.release("resource", "token") is False

    async def test_is_locked_true(self) -> None:
        lock, client = _lock()
        client.exists.return_value = 1
        assert await lock.is_locked("resource") is True

    async def test_is_locked_false(self) -> None:
        lock, client = _lock()
        client.exists.return_value = 0
        assert await lock.is_locked("resource") is False

    async def test_extend_success(self) -> None:
        lock, client = _lock()
        client.eval.return_value = 1
        assert await lock.extend("resource", "token", ttl_seconds=30) is True

    async def test_extend_rejects_ttl_over_30(self) -> None:
        lock, client = _lock()
        with pytest.raises(ValueError, match="30"):
            await lock.extend("resource", "token", ttl_seconds=60)
