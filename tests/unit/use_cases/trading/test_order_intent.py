"""OrderIntent 单元测试（M8, S2）。

覆盖 from_signal 对方向/类型/手数换算/参数映射的逻辑。
"""

from __future__ import annotations

from decimal import Decimal

from xpr.domain.order.value_objects import (
    MarginMode,
    OrderSide,
    OrderType,
    PositionSide,
    TradeMode,
)
from xpr.domain.shared.types import ClientOrderId, Price, Quantity
from xpr.domain.strategy.signal import SignalDirection
from xpr.use_cases.trading.order_intent import OrderIntent

from .factories import SYMBOL, make_signal


def _intent(
    direction: SignalDirection = SignalDirection.LONG,
    strength: Decimal = Decimal("0.5"),
    price: Price | None = None,
    reduce_only: bool = False,
) -> OrderIntent:
    signal = make_signal(direction=direction, strength=strength)
    return OrderIntent.from_signal(
        signal,
        leverage=3,
        margin_mode=MarginMode.CROSS,
        max_position_size=10,
        client_order_id=ClientOrderId("xpr-1"),
        price=price,
        reduce_only=reduce_only,
    )


def test_from_signal_long_maps_buy() -> None:
    intent = _intent(direction=SignalDirection.LONG)
    assert intent.side == OrderSide.BUY
    assert intent.signal_ref == f"{SYMBOL}:15m:1700000000000"
    assert intent.margin_mode == MarginMode.CROSS
    assert intent.td_mode == TradeMode.CROSS
    assert intent.position_side == PositionSide.NET
    assert intent.reduce_only is False


def test_from_signal_short_maps_sell() -> None:
    intent = _intent(direction=SignalDirection.SHORT)
    assert intent.side == OrderSide.SELL


def test_from_signal_size_scales_with_strength() -> None:
    # size = max(1, round(max_position_size * strength))
    assert _intent(strength=Decimal("0.5")).size == Quantity(Decimal("5"))
    assert _intent(strength=Decimal("1.0")).size == Quantity(Decimal("10"))


def test_from_signal_size_clamped_to_minimum() -> None:
    # round(10 * 0.01) = round(0.1) = 0 -> max(1, 0) = 1
    assert _intent(strength=Decimal("0.01")).size == Quantity(Decimal("1"))


def test_from_signal_with_price_is_limit() -> None:
    intent = _intent(price=Price(Decimal("0.55")))
    assert intent.order_type == OrderType.LIMIT
    assert intent.price == Price(Decimal("0.55"))


def test_from_signal_market_has_no_price() -> None:
    intent = _intent()
    assert intent.order_type == OrderType.MARKET
    assert intent.price is None


def test_from_signal_reduce_only_flag() -> None:
    intent = _intent(reduce_only=True)
    assert intent.reduce_only is True
