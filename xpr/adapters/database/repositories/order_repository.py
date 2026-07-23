"""订单仓储实现。

依据 DB-049（订单状态与状态机一致）、RepositoryPort 接口（ARCH-048）。
save 使用 client_order_id 确定性主键 upsert，保证订单重复写入幂等。
"""

from __future__ import annotations

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from xpr.adapters.database.mappers import order_from_model, order_to_model
from xpr.adapters.database.models import OrderModel
from xpr.domain.order.entities import Order
from xpr.domain.order.value_objects import ClientOrderId
from xpr.ports.repository_port import RepositoryPort


class OrderRepository(RepositoryPort[Order]):
    """订单仓储：OrderModel 持久化实现。"""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, entity: Order) -> None:
        """保存订单（幂等 upsert，按 client_order_id）。"""
        model = order_to_model(entity)
        await self._session.merge(model)
        await self._session.flush()

    async def get_by_id(self, entity_id: str) -> Order | None:
        """按 client_order_id 查询订单。"""
        stmt = select(OrderModel).where(OrderModel.client_order_id == entity_id)
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return order_from_model(model) if model is not None else None

    async def get_by_client_order_id(self, client_order_id: ClientOrderId) -> Order | None:
        """按客户端订单 ID 查询（幂等键）。"""
        return await self.get_by_id(client_order_id)

    async def delete(self, entity_id: str) -> None:
        """按 client_order_id 删除订单。"""
        model = (
            await self._session.execute(
                select(OrderModel).where(OrderModel.client_order_id == entity_id)
            )
        ).scalar_one_or_none()
        if model is not None:
            await self._session.delete(model)
            await self._session.flush()

    async def find_active(self, symbol: str | None = None) -> list[Order]:
        """查询活跃订单（submitted / partial_fill）。"""
        stmt = select(OrderModel).where(OrderModel.status.in_(["submitted", "partial_fill"]))
        if symbol is not None:
            stmt = stmt.where(OrderModel.symbol == symbol)
        result = await self._session.execute(stmt)
        return [order_from_model(m) for m in result.scalars().all()]
