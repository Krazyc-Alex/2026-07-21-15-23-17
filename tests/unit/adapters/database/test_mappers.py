"""M4 映射层测试 — ORM 模型 ↔ 领域实体双向转换。

验证 DB-072/073（ORM 与领域分离、mappers 双向映射）、确定性 UUID5 幂等主键。
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal

from xpr.adapters.database.mappers import (
    _ts_to_dt,
    candle_from_model,
    candle_to_model,
    order_from_model,
    order_to_model,
    position_from_model,
    position_to_model,
    signal_from_model,
    signal_to_model,
)
from xpr.adapters.database.models import (
    CandleModel,
    OrderModel,
    PositionModel,
    SignalModel,
)
from xpr.domain.account.position import Position, PositionSide
from xpr.domain.market.candle import Candle, CandleInterval
from xpr.domain.order.entities import Order
from xpr.domain.order.value_objects import (
    ClientOrderId,
    OrderSide,
    OrderStatus,
    OrderType,
)
from xpr.domain.shared.types import (
    ExchangeOrderId as ExchangeOrderIdType,
)
from xpr.domain.shared.types import (
    Interval,
    Price,
    Quantity,
    Symbol,
    Timestamp,
)
from xpr.domain.strategy.signal import Signal, SignalDirection


def _make_candle() -> Candle:
    return Candle(
        symbol=Symbol("XRP-USDT-SWAP"),
        interval=CandleInterval.M15,
        open_time=Timestamp(1_700_000_123_000),
        close_time=Timestamp(1_700_000_223_000),
        open_price=Price(Decimal("0.5000")),
        high_price=Price(Decimal("0.5100")),
        low_price=Price(Decimal("0.4900")),
        close_price=Price(Decimal("0.5050")),
        volume=Quantity(Decimal("100")),
        volume_quote=Decimal("50.50"),
    )


def _make_order() -> Order:
    return Order(
        client_order_id=ClientOrderId("client-001"),
        symbol=Symbol("XRP-USDT-SWAP"),
        side=OrderSide.BUY,
        order_type=OrderType.LIMIT,
        size=Quantity(Decimal("10")),
        price=Price(Decimal("0.5050")),
        status=OrderStatus.PENDING,
        exchange_order_id=ExchangeOrderIdType("exchange-001"),
        filled_size=Quantity(Decimal("0")),
        average_price=None,
        leverage=3,
        reduce_only=False,
        created_at=Timestamp(1_700_000_123_000),
        updated_at=Timestamp(1_700_000_223_000),
    )


def _make_signal() -> Signal:
    return Signal(
        symbol=Symbol("XRP-USDT-SWAP"),
        direction=SignalDirection.LONG,
        strength=Decimal("0.85"),
        interval=Interval("15m"),
        close_price=Price(Decimal("0.5050")),
        timestamp=Timestamp(1_700_000_123_000),
        reason="trend-up",
    )


def _make_position() -> Position:
    return Position(
        symbol=Symbol("XRP-USDT-SWAP"),
        side=PositionSide.LONG,
        size=Quantity(Decimal("10")),
        entry_price=Price(Decimal("0.5050")),
        margin=Decimal("5.05"),
        leverage=3,
        unrealized_pnl=Decimal("0.10"),
        liquidation_price=Price(Decimal("0.4500")),
        timestamp=Timestamp(1_700_000_223_000),
    )


class TestCandleMapper:
    """Candle 双向映射测试。"""

    def test_to_model_fields(self) -> None:
        """to_model 字段正确映射。"""
        model = candle_to_model(_make_candle())
        assert isinstance(model, CandleModel)
        assert model.symbol == "XRP-USDT-SWAP"
        assert model.interval == "15m"
        assert model.open_price == Decimal("0.5000")
        assert model.close_price == Decimal("0.5050")
        assert model.volume == Decimal("100")
        assert model.confirm is True

    def test_deterministic_id_is_idempotent(self) -> None:
        """相同 K 线确定性主键一致（幂等写入）。"""
        c = _make_candle()
        assert candle_to_model(c).id == candle_to_model(c).id

    def test_round_trip(self) -> None:
        """model → 实体 往返等价。"""
        restored = candle_from_model(candle_to_model(_make_candle()))
        assert restored == _make_candle()


class TestOrderMapper:
    """Order 双向映射测试。"""

    def test_to_model_fields(self) -> None:
        """to_model 字段正确映射（含 NewType 解包）。"""
        model = order_to_model(_make_order())
        assert isinstance(model, OrderModel)
        assert model.client_order_id == "client-001"
        assert model.exchange_order_id == "exchange-001"
        assert model.side == "buy"
        assert model.order_type == "limit"
        assert model.size == Decimal("10")
        assert model.price == Decimal("0.5050")
        assert model.status == "pending"

    def test_deterministic_id_is_idempotent(self) -> None:
        """相同 client_order_id 确定性主键一致。"""
        o = _make_order()
        assert order_to_model(o).id == order_to_model(o).id

    def test_round_trip(self) -> None:
        """model → 实体 往返等价（需模拟 DB 填充时间戳）。"""
        model = order_to_model(_make_order())
        model.created_at = _ts_to_dt(1_700_000_123_000)
        model.updated_at = _ts_to_dt(1_700_000_223_000)
        restored = order_from_model(model)
        assert restored == _make_order()

    def test_to_model_without_exchange_id(self) -> None:
        """无交易所订单 ID 时 exchange_order_id 为 None。"""
        o = _make_order()
        o.exchange_order_id = None
        model = order_to_model(o)
        assert model.exchange_order_id is None


class TestSignalMapper:
    """Signal 双向映射测试。"""

    def test_to_model_fields(self) -> None:
        """to_model 字段正确映射。"""
        model = signal_to_model(_make_signal())
        assert isinstance(model, SignalModel)
        assert model.symbol == "XRP-USDT-SWAP"
        assert model.direction == "long"
        assert model.strength == Decimal("0.85")
        assert model.interval == "15m"
        assert model.indicators is None

    def test_round_trip(self) -> None:
        """model → 实体 往返等价。"""
        restored = signal_from_model(signal_to_model(_make_signal()))
        assert restored == _make_signal()


class TestPositionMapper:
    """Position 双向映射测试。"""

    def test_to_model_fields(self) -> None:
        """to_model 字段正确映射（含 NewType 解包）。"""
        model = position_to_model(_make_position())
        assert isinstance(model, PositionModel)
        assert model.symbol == "XRP-USDT-SWAP"
        assert model.side == "long"
        assert model.size == Decimal("10")
        assert model.entry_price == Decimal("0.5050")
        assert model.liquidation_price == Decimal("0.4500")

    def test_round_trip(self) -> None:
        """model → 实体 往返等价。"""
        restored = position_from_model(position_to_model(_make_position()))
        assert restored == _make_position()

    def test_round_trip_without_liquidation(self) -> None:
        """无强平价时 liquidation_price 为 None。"""
        p = _make_position()
        p.liquidation_price = None
        model = position_to_model(p)
        model.updated_at = datetime(2026, 1, 1, tzinfo=UTC)
        restored = position_from_model(model)
        assert restored.liquidation_price is None
