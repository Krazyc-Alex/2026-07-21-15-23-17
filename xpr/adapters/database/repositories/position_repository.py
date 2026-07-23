"""仓位快照仓储实现。

依据 DB-017（仓位快照 PG 持久化）、RepositoryPort 接口（ARCH-048）。
"""

from __future__ import annotations

import uuid

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from xpr.adapters.database.mappers import position_from_model, position_to_model
from xpr.adapters.database.models import PositionModel
from xpr.domain.account.position import Position
from xpr.domain.shared.types import Symbol
from xpr.ports.repository_port import RepositoryPort


class PositionRepository(RepositoryPort[Position]):
    """仓位快照仓储：PositionModel 持久化实现。"""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, entity: Position) -> None:
        """保存仓位快照（幂等 upsert，按 symbol 确定性主键）。"""
        model = position_to_model(entity)
        model.id = _deterministic_id(str(entity.symbol))
        await self._session.merge(model)
        await self._session.flush()

    async def get_by_id(self, entity_id: str) -> Position | None:
        """按主键查询仓位快照。"""
        stmt = select(PositionModel).where(PositionModel.id == uuid.UUID(entity_id))
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return position_from_model(model) if model is not None else None

    async def get_by_symbol(self, symbol: Symbol) -> Position | None:
        """按交易对查询当前仓位快照。"""
        stmt = select(PositionModel).where(PositionModel.symbol == str(symbol))
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return position_from_model(model) if model is not None else None

    async def delete(self, entity_id: str) -> None:
        """按主键删除仓位快照。"""
        stmt = delete(PositionModel).where(PositionModel.id == uuid.UUID(entity_id))
        await self._session.execute(stmt)
        await self._session.flush()


def _deterministic_id(symbol: str) -> uuid.UUID:
    """仓位确定性主键（按交易对，单一持仓快照）。"""
    namespace = uuid.UUID("6ba7b810-9dad-11d1-80b4-00c04fd430c8")
    return uuid.uuid5(namespace, f"position:{symbol}")
