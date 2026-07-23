"""数据库健康检查 — 连接池可用性探测。

依据 DB-076（连接池健康检查）、AC1（连接池支持健康检查）。

通过执行轻量查询（SELECT 1）验证连接池可分配有效连接，
并在异常时返回 False（不抛出），供监控与启动探针使用。
"""

from __future__ import annotations

import time
from typing import cast

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncEngine
from sqlalchemy.pool import QueuePool


class DatabaseHealthCheck:
    """数据库健康检查器。

    依据 DB-076：连接池健康检查间隔 300s（由调用方定时触发）。
    """

    def __init__(self, engine: AsyncEngine) -> None:
        self._engine = engine

    async def check(self) -> bool:
        """执行健康检查。

        Returns:
            True 表示连接正常，False 表示连接失败。
        """
        try:
            async with self._engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return True
        except Exception:
            return False

    async def check_with_latency(self) -> tuple[bool, float]:
        """执行健康检查并返回延迟（秒）。

        Returns:
            (健康状态, 耗时秒)。
        """
        start = time.monotonic()
        try:
            async with self._engine.connect() as conn:
                await conn.execute(text("SELECT 1"))
            return True, time.monotonic() - start
        except Exception:
            return False, time.monotonic() - start

    @property
    def pool_status(self) -> dict[str, object]:
        """连接池状态快照（只读诊断信息）。"""
        pool = cast(QueuePool, self._engine.pool)
        return {
            "size": pool.size(),
            "checked_in": pool.checkedin(),
            "checked_out": pool.checkedout(),
            "overflow": pool.overflow(),
        }
