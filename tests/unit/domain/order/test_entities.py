"""订单实体测试 — entities.py。

验证 Order 实体创建、成交更新、属性计算。
"""

from __future__ import annotations

import uuid
from decimal import Decimal

from xpr.domain.order.entities import Fill, Order
from xpr.domain.order.value_objects import (
    ClientOrderId,
    OrderRequest,
    OrderSide,
    OrderStatus,
    OrderType,
)
from xpr.domain.shared.types import (
    ExchangeOrderId,
    Price,
    Quantity,
    Symbol,
    Timestamp,
    TradeId,
)


class TestOrderCreation:
    """Order 创建测试。"""

    def test_from_request_creates_pending_order(self) -> None:
        # Arrange
        request = OrderRequest(
            symbol=Symbol("XRP-USDT-SWAP"),
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            size=Quantity(Decimal("10")),
            price=Price(Decimal("0.5234")),
            client_order_id=ClientOrderId("test-001"),
            leverage=5,
        )

        # Act
        order = Order.from_request(request)

        # Assert
        assert order.status == OrderStatus.PENDING
        assert order.client_order_id == "test-001"
        assert order.symbol == "XRP-USDT-SWAP"
        assert order.side == OrderSide.BUY
        assert order.leverage == 5
        assert order.filled_size == Decimal("0")

    def test_from_request_without_client_order_id(self) -> None:
        # Arrange
        request = OrderRequest(
            symbol=Symbol("XRP-USDT-SWAP"),
            side=OrderSide.SELL,
            order_type=OrderType.MARKET,
            size=Quantity(Decimal("5")),
            price=None,
        )

        # Act
        order = Order.from_request(request)

        # Assert
        assert order.client_order_id  # 自动生成非空幂等键
        uuid.UUID(order.client_order_id)  # 合法 UUID 字符串
        assert order.price is None


class TestOrderProperties:
    """Order 属性测试。"""

    def _make_order(self) -> Order:
        return Order(
            client_order_id=ClientOrderId("test-001"),
            symbol=Symbol("XRP-USDT-SWAP"),
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            size=Quantity(Decimal("10")),
            price=Price(Decimal("0.5234")),
        )

    def test_remaining_size_initial(self) -> None:
        order = self._make_order()
        assert order.remaining_size == Decimal("10")

    def test_is_active_pending(self) -> None:
        order = self._make_order()
        assert order.is_active is False

    def test_is_active_submitted(self) -> None:
        order = self._make_order()
        order.status = OrderStatus.SUBMITTED
        assert order.is_active is True

    def test_is_terminal_filled(self) -> None:
        order = self._make_order()
        order.status = OrderStatus.FILLED
        assert order.is_terminal is True

    def test_fill_rate_initial_zero(self) -> None:
        order = self._make_order()
        assert order.fill_rate == Decimal("0")

    def test_fill_rate_zero_size(self) -> None:
        order = Order(
            client_order_id=ClientOrderId(""),
            symbol=Symbol("XRP-USDT-SWAP"),
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            size=Quantity(Decimal("0")),
            price=Price(Decimal("0.5")),
        )
        assert order.fill_rate == Decimal("0")


class TestOrderAddFill:
    """Order add_fill 方法测试。"""

    def test_add_fill_updates_filled_size(self) -> None:
        # Arrange
        order = Order(
            client_order_id=ClientOrderId("test-001"),
            symbol=Symbol("XRP-USDT-SWAP"),
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            size=Quantity(Decimal("10")),
            price=Price(Decimal("0.5234")),
        )
        fill = Fill(
            trade_id=TradeId("t1"),
            order_id=ExchangeOrderId("okx-001"),
            symbol=Symbol("XRP-USDT-SWAP"),
            side=OrderSide.BUY,
            price=Price(Decimal("0.5230")),
            quantity=Quantity(Decimal("5")),
            fee=Decimal("0.001"),
            fee_currency="USDT",
            timestamp=Timestamp(1700000000000),
        )

        # Act
        order.add_fill(fill)

        # Assert
        assert order.filled_size == Decimal("5")
        assert order.remaining_size == Decimal("5")
        assert len(order.fills) == 1
        assert order.average_price == Decimal("0.5230")
        assert order.fill_rate == Decimal("0.5")

    def test_add_multiple_fills_calculates_average(self) -> None:
        # Arrange
        order = Order(
            client_order_id=ClientOrderId("test-001"),
            symbol=Symbol("XRP-USDT-SWAP"),
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            size=Quantity(Decimal("10")),
            price=Price(Decimal("0.5234")),
        )
        fill1 = Fill(
            trade_id=TradeId("t1"),
            order_id=ExchangeOrderId("okx-001"),
            symbol=Symbol("XRP-USDT-SWAP"),
            side=OrderSide.BUY,
            price=Price(Decimal("0.5200")),
            quantity=Quantity(Decimal("4")),
            fee=Decimal("0.001"),
            fee_currency="USDT",
            timestamp=Timestamp(1700000000000),
        )
        fill2 = Fill(
            trade_id=TradeId("t2"),
            order_id=ExchangeOrderId("okx-001"),
            symbol=Symbol("XRP-USDT-SWAP"),
            side=OrderSide.BUY,
            price=Price(Decimal("0.5300")),
            quantity=Quantity(Decimal("6")),
            fee=Decimal("0.001"),
            fee_currency="USDT",
            timestamp=Timestamp(1700000000001),
        )

        # Act
        order.add_fill(fill1)
        order.add_fill(fill2)

        # Assert
        assert order.filled_size == Decimal("10")
        # avg = (0.52*4 + 0.53*6) / 10 = (2.08 + 3.18) / 10 = 0.526
        assert order.average_price == Decimal("0.526")
        assert order.fill_rate == Decimal("1")

    def test_fill_notional_value(self) -> None:
        # Arrange
        fill = Fill(
            trade_id=TradeId("t1"),
            order_id=ExchangeOrderId("okx-001"),
            symbol=Symbol("XRP-USDT-SWAP"),
            side=OrderSide.BUY,
            price=Price(Decimal("0.5234")),
            quantity=Quantity(Decimal("10")),
            fee=Decimal("0.01"),
            fee_currency="USDT",
            timestamp=Timestamp(1700000000000),
        )

        # Act & Assert
        assert fill.notional_value == Decimal("5.234")
