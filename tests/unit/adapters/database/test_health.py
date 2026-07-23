"""M4 数据库健康检查测试（依据 DB-076、AC1）。

使用 mock AsyncEngine + ConnectionPool，不依赖真实数据库。
"""

from __future__ import annotations

from contextlib import asynccontextmanager
from unittest.mock import AsyncMock, MagicMock

from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

from xpr.adapters.database.health import DatabaseHealthCheck


@asynccontextmanager
async def _fake_connect(conn: AsyncConnection) -> object:
    """模拟 async with engine.connect() 上下文。"""
    yield conn


def _engine_with_pool(pool: MagicMock, conn_execute: AsyncMock | Exception) -> AsyncEngine:
    """构造 mock AsyncEngine，connect 返回带 execute 的上下文。"""
    conn = MagicMock(spec=AsyncConnection)
    if isinstance(conn_execute, Exception):
        conn.execute = AsyncMock(side_effect=conn_execute)
    else:
        conn.execute = conn_execute
    engine = MagicMock(spec=AsyncEngine)
    engine.pool = pool
    engine.connect = lambda: _fake_connect(conn)
    return engine


class TestDatabaseHealthCheck:
    """DatabaseHealthCheck 测试。"""

    async def test_check_healthy(self) -> None:
        """连接正常时返回 True。"""
        pool = MagicMock()
        engine = _engine_with_pool(pool, AsyncMock())
        check = DatabaseHealthCheck(engine)
        assert await check.check() is True

    async def test_check_unhealthy(self) -> None:
        """连接异常时返回 False（不抛出）。"""
        pool = MagicMock()
        engine = _engine_with_pool(pool, RuntimeError("db down"))
        check = DatabaseHealthCheck(engine)
        assert await check.check() is False

    async def test_check_with_latency(self) -> None:
        """check_with_latency 返回 (状态, 耗时)。"""
        pool = MagicMock()
        engine = _engine_with_pool(pool, AsyncMock())
        check = DatabaseHealthCheck(engine)
        healthy, latency = await check.check_with_latency()
        assert healthy is True
        assert latency >= 0

    def test_pool_status(self) -> None:
        """pool_status 返回连接池快照。"""
        pool = MagicMock()
        pool.size.return_value = 5
        pool.checkedin.return_value = 3
        pool.checkedout.return_value = 2
        pool.overflow.return_value = 0
        engine = _engine_with_pool(pool, AsyncMock())
        check = DatabaseHealthCheck(engine)
        status = check.pool_status
        assert status == {
            "size": 5,
            "checked_in": 3,
            "checked_out": 2,
            "overflow": 0,
        }
