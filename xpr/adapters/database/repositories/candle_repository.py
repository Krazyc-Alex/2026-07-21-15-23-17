"""K 线仓储实现。

依据 DB-048（K 线批量写入用 SQL，ORM 仅历史查询）、DB-046（查询必须含 open_time 分区裁剪）、
RepositoryPort 接口（ARCH-048）。

save 使用确定性主键 upsert（merge），保证同一根 K 线重复写入幂等。
历史查询必须带 open_time 范围条件以触发分区裁剪（AC2）。
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from xpr.adapters.database.mappers import candle_from_model, candle_to_model
from xpr.adapters.database.models import CandleModel
from xpr.domain.market.candle import Candle, CandleInterval
from xpr.domain.shared.types import Symbol, Timestamp
from xpr.ports.repository_port import RepositoryPort


class CandleRepository(RepositoryPort[Candle]):
    """K 线仓储：CandleModel 持久化实现。"""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, entity: Candle) -> None:
        """保存 K 线（幂等 upsert）。"""
        model = candle_to_model(entity)
        await self._session.merge(model)
        await self._session.flush()

    async def get_by_id(self, entity_id: str) -> Candle | None:
        """按确定性主键查询 K 线。"""
        stmt = select(CandleModel).where(CandleModel.id == uuid.UUID(entity_id))
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return candle_from_model(model) if model is not None else None

    async def delete(self, entity_id: str) -> None:
        """按确定性主键删除 K 线。"""
        stmt = delete(CandleModel).where(CandleModel.id == uuid.UUID(entity_id))
        await self._session.execute(stmt)
        await self._session.flush()

    async def find_range(
        self,
        symbol: Symbol,
        interval: CandleInterval,
        start_ts: Timestamp,
        end_ts: Timestamp,
    ) -> list[Candle]:
        """按 symbol + interval + open_time 范围查询（触发分区裁剪，依据 DB-046）。

        Args:
            symbol: 交易对。
            interval: K 线周期。
            start_ts: 起始时间（unix ms，含）。
            end_ts: 结束时间（unix ms，含）。

        Returns:
            K 线列表（按 open_time 升序）。
        """
        start_dt = datetime.fromtimestamp(int(start_ts) / 1000, tz=UTC)
        end_dt = datetime.fromtimestamp(int(end_ts) / 1000, tz=UTC)
        stmt = (
            select(CandleModel)
            .where(CandleModel.symbol == str(symbol))
            .where(CandleModel.interval == interval.value)
            .where(CandleModel.open_time >= start_dt)
            .where(CandleModel.open_time <= end_dt)
            .order_by(CandleModel.open_time.asc())
        )
        result = await self._session.execute(stmt)
        return [candle_from_model(m) for m in result.scalars().all()]

    async def find_latest(self, symbol: Symbol, interval: CandleInterval) -> Candle | None:
        """查询某交易对某周期最新一根已闭合 K 线。"""
        stmt = (
            select(CandleModel)
            .where(CandleModel.symbol == str(symbol))
            .where(CandleModel.interval == interval.value)
            .where(CandleModel.confirm.is_(True))
            .order_by(CandleModel.open_time.desc())
            .limit(1)
        )
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return candle_from_model(model) if model is not None else None
