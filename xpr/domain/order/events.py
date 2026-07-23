"""订单领域事件 — 订单生命周期事件。

依据 ARCH-013（领域事件驱动）、ARCH-020（订单上下文）。
所有事件继承 DomainEvent，自动获取 event_id 和 occurred_at（P0-004）。
"""

from __future__ import annotations

from dataclasses import dataclass

from xpr.domain.order.value_objects import OrderSide, OrderStatus, OrderType
from xpr.domain.shared.events import DomainEvent
from xpr.domain.shared.types import (
    ClientOrderId,
    ExchangeOrderId,
    Price,
    Quantity,
    Symbol,
)


@dataclass(frozen=True)
class OrderSubmitted(DomainEvent):
    """订单已提交交易所。

    当订单成功提交到 OKX 后触发。

    Attributes:
        client_order_id: 客户端订单 ID。
        exchange_order_id: 交易所订单 ID。
        symbol: 交易对。
        side: 买卖方向。
        order_type: 订单类型。
        size: 下单数量。
        price: 下单价格（市价单为空）。
    """

    client_order_id: ClientOrderId = ClientOrderId("")
    exchange_order_id: ExchangeOrderId = ExchangeOrderId("")
    symbol: Symbol = Symbol("")
    side: OrderSide = OrderSide.BUY
    order_type: OrderType = OrderType.LIMIT
    size: Quantity = Quantity(0)  # type: ignore[arg-type]
    price: Price | None = None


@dataclass(frozen=True)
class OrderFilled(DomainEvent):
    """订单成交事件。

    订单（部分或全部）成交时触发。

    Attributes:
        client_order_id: 客户端订单 ID。
        exchange_order_id: 交易所订单 ID。
        symbol: 交易对。
        side: 买卖方向。
        fill_price: 成交价。
        fill_quantity: 成交数量。
        status: 成交后订单状态。
    """

    client_order_id: ClientOrderId = ClientOrderId("")
    exchange_order_id: ExchangeOrderId = ExchangeOrderId("")
    symbol: Symbol = Symbol("")
    side: OrderSide = OrderSide.BUY
    fill_price: Price = Price(0)  # type: ignore[arg-type]
    fill_quantity: Quantity = Quantity(0)  # type: ignore[arg-type]
    status: OrderStatus = OrderStatus.PARTIALLY_FILLED


@dataclass(frozen=True)
class OrderCancelled(DomainEvent):
    """订单已撤单。

    Attributes:
        client_order_id: 客户端订单 ID。
        exchange_order_id: 交易所订单 ID。
        symbol: 交易对。
        cancelled_size: 撤单数量。
    """

    client_order_id: ClientOrderId = ClientOrderId("")
    exchange_order_id: ExchangeOrderId = ExchangeOrderId("")
    symbol: Symbol = Symbol("")
    cancelled_size: Quantity = Quantity(0)  # type: ignore[arg-type]


@dataclass(frozen=True)
class OrderRejected(DomainEvent):
    """订单被拒绝。

    Attributes:
        client_order_id: 客户端订单 ID。
        symbol: 交易对。
        reject_reason: 拒绝原因。
    """

    client_order_id: ClientOrderId = ClientOrderId("")
    symbol: Symbol = Symbol("")
    reject_reason: str = ""
