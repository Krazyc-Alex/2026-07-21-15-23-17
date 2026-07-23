"""信号仓储实现。

依据 DB-051（indicators 用 JSONB）、RepositoryPort 接口（ARCH-048）。
"""

from __future__ import annotations

import uuid
from datetime import UTC

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from xpr.adapters.database.mappers import signal_from_model, signal_to_model
from xpr.adapters.database.models import SignalModel
from xpr.domain.shared.types import Symbol, Timestamp
from xpr.domain.strategy.signal import Signal
from xpr.ports.repository_port import RepositoryPort


class SignalRepository(RepositoryPort[Signal]):
    """信号仓储：SignalModel 持久化实现。"""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, entity: Signal) -> None:
        """保存信号（幂等 upsert，按 id）。"""
        model = signal_to_model(entity)
        await self._session.merge(model)
        await self._session.flush()

    async def get_by_id(self, entity_id: str) -> Signal | None:
        """按主键查询信号。"""
        stmt = select(SignalModel).where(SignalModel.id == uuid.UUID(entity_id))
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return signal_from_model(model) if model is not None else None

    async def delete(self, entity_id: str) -> None:
        """按主键删除信号。"""
        stmt = delete(SignalModel).where(SignalModel.id == uuid.UUID(entity_id))
        await self._session.execute(stmt)
        await self._session.flush()

    async def find_by_candle_time(
        self, symbol: Symbol, start_ts: Timestamp, end_ts: Timestamp
    ) -> list[Signal]:
        """按 symbol + candle_time 范围查询信号。"""
        from datetime import datetime

        start_dt = datetime.fromtimestamp(int(start_ts) / 1000, tz=UTC)
        end_dt = datetime.fromtimestamp(int(end_ts) / 1000, tz=UTC)
        stmt = (
            select(SignalModel)
            .where(SignalModel.symbol == str(symbol))
            .where(SignalModel.candle_time >= start_dt)
            .where(SignalModel.candle_time <= end_dt)
            .order_by(SignalModel.candle_time.asc())
        )
        result = await self._session.execute(stmt)
        return [signal_from_model(m) for m in result.scalars().all()]
