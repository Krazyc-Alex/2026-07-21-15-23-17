"""M4 仓储实现测试 — 基于 mock AsyncSession（不依赖真实数据库）。

依据 RepositoryPort（ARCH-048）、DB-046（分区裁剪查询）、DB-048（K 线幂等 upsert）。
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

from sqlalchemy.ext.asyncio import AsyncSession

from xpr.adapters.database.mappers import (
    candle_to_model,
    order_to_model,
    position_to_model,
    signal_to_model,
)
from xpr.adapters.database.models import (
    OrderModel,
    PositionModel,
)
from xpr.adapters.database.repositories import (
    CandleRepository,
    OrderRepository,
    PositionRepository,
    SignalRepository,
)
from xpr.adapters.database.repositories.position_repository import _deterministic_id
from xpr.domain.account.position import Position, PositionSide
from xpr.domain.market.candle import Candle, CandleInterval
from xpr.domain.order.entities import Order
from xpr.domain.order.value_objects import ClientOrderId, OrderSide, OrderType
from xpr.domain.shared.types import ExchangeOrderId, Interval, Price, Quantity, Symbol, Timestamp
from xpr.domain.strategy.signal import Signal, SignalDirection


def _candle() -> Candle:
    return Candle(
        symbol=Symbol("XRP-USDT-SWAP"),
        interval=CandleInterval.M15,
        open_time=Timestamp(1_700_000_000_000),
        close_time=Timestamp(1_700_000_100_000),
        open_price=Price(Decimal("0.5")),
        high_price=Price(Decimal("0.51")),
        low_price=Price(Decimal("0.49")),
        close_price=Price(Decimal("0.5")),
        volume=Quantity(Decimal("10")),
        volume_quote=Decimal("5"),
    )


def _order() -> Order:
    return Order(
        client_order_id=ClientOrderId("c1"),
        symbol=Symbol("XRP-USDT-SWAP"),
        side=OrderSide.BUY,
        order_type=OrderType.LIMIT,
        size=Quantity(Decimal("10")),
        price=Price(Decimal("0.5")),
        exchange_order_id=ExchangeOrderId("e1"),
    )


def _signal() -> Signal:
    return Signal(
        symbol=Symbol("XRP-USDT-SWAP"),
        direction=SignalDirection.LONG,
        strength=Decimal("0.8"),
        interval=Interval("15m"),
        close_price=Price(Decimal("0.5")),
        timestamp=Timestamp(1_700_000_000_000),
    )


def _position() -> Position:
    return Position(
        symbol=Symbol("XRP-USDT-SWAP"),
        side=PositionSide.LONG,
        size=Quantity(Decimal("10")),
        entry_price=Price(Decimal("0.5")),
        margin=Decimal("5"),
        leverage=3,
    )


def _order_model() -> OrderModel:
    m = order_to_model(_order())
    m.created_at = datetime(2026, 1, 1, tzinfo=UTC)
    m.updated_at = datetime(2026, 1, 1, tzinfo=UTC)
    return m


def _session_mock() -> MagicMock:
    """构造 mock AsyncSession。"""
    session = MagicMock(spec=AsyncSession)
    session.execute = AsyncMock()
    session.merge = AsyncMock()
    session.delete = AsyncMock()
    session.flush = AsyncMock()
    return session


def _result() -> MagicMock:
    """构造一次 execute 的结果对象（sync Mock，避免 AsyncMock 子项返回协程）。"""
    return MagicMock()


class TestCandleRepository:
    """CandleRepository 测试。"""

    async def test_save_calls_merge_and_flush(self) -> None:
        session = _session_mock()
        repo = CandleRepository(session)
        await repo.save(_candle())
        session.merge.assert_awaited_once()
        session.flush.assert_awaited_once()

    async def test_get_by_id_returns_entity(self) -> None:
        session = _session_mock()
        model = candle_to_model(_candle())
        result = _result()
        result.scalar_one_or_none.return_value = model
        session.execute.return_value = result
        repo = CandleRepository(session)
        got = await repo.get_by_id(str(model.id))
        assert got is not None
        assert got.open_price == Price(Decimal("0.5"))

    async def test_get_by_id_missing_returns_none(self) -> None:
        session = _session_mock()
        result = _result()
        result.scalar_one_or_none.return_value = None
        session.execute.return_value = result
        repo = CandleRepository(session)
        assert await repo.get_by_id(str(uuid.uuid4())) is None

    async def test_find_range_returns_list(self) -> None:
        session = _session_mock()
        model = candle_to_model(_candle())
        result = _result()
        result.scalars.return_value.all.return_value = [model]
        session.execute.return_value = result
        repo = CandleRepository(session)
        got = await repo.find_range(
            Symbol("XRP-USDT-SWAP"), CandleInterval.M15, 1_700_000_000_000, 1_700_000_200_000
        )
        assert len(got) == 1

    async def test_find_latest(self) -> None:
        session = _session_mock()
        model = candle_to_model(_candle())
        result = _result()
        result.scalar_one_or_none.return_value = model
        session.execute.return_value = result
        repo = CandleRepository(session)
        assert await repo.find_latest(Symbol("XRP-USDT-SWAP"), CandleInterval.M15) is not None


class TestOrderRepository:
    """OrderRepository 测试。"""

    async def test_save_merges(self) -> None:
        session = _session_mock()
        repo = OrderRepository(session)
        await repo.save(_order())
        session.merge.assert_awaited_once()
        session.flush.assert_awaited_once()

    async def test_get_by_id(self) -> None:
        session = _session_mock()
        model = _order_model()
        result = _result()
        result.scalar_one_or_none.return_value = model
        session.execute.return_value = result
        repo = OrderRepository(session)
        got = await repo.get_by_id("c1")
        assert got is not None
        assert got.client_order_id == ClientOrderId("c1")

    async def test_get_by_client_order_id(self) -> None:
        session = _session_mock()
        model = _order_model()
        result = _result()
        result.scalar_one_or_none.return_value = model
        session.execute.return_value = result
        repo = OrderRepository(session)
        got = await repo.get_by_client_order_id(ClientOrderId("c1"))
        assert got is not None

    async def test_delete(self) -> None:
        session = _session_mock()
        model = _order_model()
        result = _result()
        result.scalar_one_or_none.return_value = model
        session.execute.return_value = result
        repo = OrderRepository(session)
        await repo.delete("c1")
        session.execute.assert_awaited_once()
        session.delete.assert_awaited_once_with(model)
        session.flush.assert_awaited_once()

    async def test_find_active(self) -> None:
        session = _session_mock()
        model = _order_model()
        result = _result()
        result.scalars.return_value.all.return_value = [model]
        session.execute.return_value = result
        repo = OrderRepository(session)
        assert len(await repo.find_active()) == 1


class TestSignalRepository:
    """SignalRepository 测试。"""

    async def test_save_merges(self) -> None:
        session = _session_mock()
        repo = SignalRepository(session)
        await repo.save(_signal())
        session.merge.assert_awaited_once()
        session.flush.assert_awaited_once()

    async def test_get_by_id(self) -> None:
        session = _session_mock()
        model = signal_to_model(_signal())
        result = _result()
        result.scalar_one_or_none.return_value = model
        session.execute.return_value = result
        repo = SignalRepository(session)
        assert await repo.get_by_id(str(model.id)) is not None

    async def test_find_by_candle_time(self) -> None:
        session = _session_mock()
        model = signal_to_model(_signal())
        result = _result()
        result.scalars.return_value.all.return_value = [model]
        session.execute.return_value = result
        repo = SignalRepository(session)
        assert len(await repo.find_by_candle_time(Symbol("XRP-USDT-SWAP"), 1, 2)) == 1


class TestPositionRepository:
    """PositionRepository 测试。"""

    async def test_save_uses_deterministic_id(self) -> None:
        session = _session_mock()
        repo = PositionRepository(session)
        await repo.save(_position())
        merged: PositionModel = session.merge.call_args.args[0]
        assert merged.id == _deterministic_id("XRP-USDT-SWAP")
        session.flush.assert_awaited_once()

    async def test_get_by_symbol(self) -> None:
        session = _session_mock()
        model = position_to_model(_position())
        model.updated_at = datetime(2026, 1, 1, tzinfo=UTC)
        result = _result()
        result.scalar_one_or_none.return_value = model
        session.execute.return_value = result
        repo = PositionRepository(session)
        got = await repo.get_by_symbol(Symbol("XRP-USDT-SWAP"))
        assert got is not None
        assert got.side == PositionSide.LONG

    async def test_get_by_id(self) -> None:
        session = _session_mock()
        model = position_to_model(_position())
        model.updated_at = datetime(2026, 1, 1, tzinfo=UTC)
        result = _result()
        result.scalar_one_or_none.return_value = model
        session.execute.return_value = result
        repo = PositionRepository(session)
        got = await repo.get_by_id(str(uuid.uuid4()))
        assert got is not None
        assert got.side == PositionSide.LONG

    async def test_delete(self) -> None:
        session = _session_mock()
        result = _result()
        result.scalar_one_or_none.return_value = None
        session.execute.return_value = result
        repo = PositionRepository(session)
        await repo.delete(str(uuid.uuid4()))
        session.execute.assert_awaited_once()
        session.flush.assert_awaited_once()
