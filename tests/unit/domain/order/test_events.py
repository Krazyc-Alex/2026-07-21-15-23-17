"""订单事件测试 — events.py。

验证订单领域事件继承 DomainEvent，自动获取 event_id 和 occurred_at。
"""

from __future__ import annotations

from uuid import UUID

from xpr.domain.order.events import OrderCancelled, OrderFilled, OrderRejected, OrderSubmitted
from xpr.domain.order.value_objects import OrderSide, OrderStatus, OrderType
from xpr.domain.shared.events import DomainEvent
from xpr.domain.shared.types import ClientOrderId, ExchangeOrderId, Price, Quantity, Symbol


class TestOrderSubmitted:
    """OrderSubmitted 事件测试。"""

    def test_inherits_domain_event(self) -> None:
        event = OrderSubmitted()
        assert isinstance(event, DomainEvent)

    def test_auto_event_id(self) -> None:
        event = OrderSubmitted()
        assert isinstance(event.event_id, UUID)

    def test_with_fields(self) -> None:
        event = OrderSubmitted(
            client_order_id=ClientOrderId("test-001"),
            exchange_order_id=ExchangeOrderId("okx-001"),
            symbol=Symbol("XRP-USDT-SWAP"),
            side=OrderSide.BUY,
            order_type=OrderType.LIMIT,
            size=Quantity(10),
            price=Price(0.5234),
        )
        assert event.client_order_id == "test-001"
        assert event.side == OrderSide.BUY
        assert event.price == 0.5234


class TestOrderFilled:
    """OrderFilled 事件测试。"""

    def test_inherits_domain_event(self) -> None:
        event = OrderFilled()
        assert isinstance(event, DomainEvent)

    def test_auto_event_id(self) -> None:
        event = OrderFilled()
        assert isinstance(event.event_id, UUID)

    def test_with_fields(self) -> None:
        event = OrderFilled(
            client_order_id=ClientOrderId("test-001"),
            fill_price=Price(0.5234),
            fill_quantity=Quantity(5),
            status=OrderStatus.PARTIALLY_FILLED,
        )
        assert event.fill_price == 0.5234
        assert event.status == OrderStatus.PARTIALLY_FILLED


class TestOrderCancelled:
    """OrderCancelled 事件测试。"""

    def test_inherits_domain_event(self) -> None:
        event = OrderCancelled()
        assert isinstance(event, DomainEvent)

    def test_with_fields(self) -> None:
        event = OrderCancelled(
            client_order_id=ClientOrderId("test-001"),
            cancelled_size=Quantity(5),
        )
        assert event.cancelled_size == 5


class TestOrderRejected:
    """OrderRejected 事件测试。"""

    def test_inherits_domain_event(self) -> None:
        event = OrderRejected()
        assert isinstance(event, DomainEvent)

    def test_with_fields(self) -> None:
        event = OrderRejected(
            client_order_id=ClientOrderId("test-001"),
            reject_reason="余额不足",
        )
        assert event.reject_reason == "余额不足"
