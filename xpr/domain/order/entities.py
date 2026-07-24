"""订单与成交实体 — 核心交易领域实体。

依据 ARCH-020（订单上下文）、PRD-011~028（交易功能需求）。

Order 是可变实体（状态会变化），但每次状态变更都通过事件记录。
Fill 是不可变值对象，表示一次成交记录。
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass, field
from decimal import Decimal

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


@dataclass
class Fill:
    """成交记录（不可变值对象）。

    表示订单的一次成交。一个订单可能产生多次成交（部分成交）。

    Attributes:
        trade_id: 成交 ID。
        order_id: 关联的交易所订单 ID。
        symbol: 交易对。
        side: 买卖方向。
        price: 成交价。
        quantity: 成交数量。
        fee: 手续费。
        fee_currency: 手续费币种。
        timestamp: 成交时间（Unix 毫秒）。
    """

    trade_id: TradeId
    order_id: ExchangeOrderId
    symbol: Symbol
    side: OrderSide
    price: Price
    quantity: Quantity
    fee: Decimal
    fee_currency: str
    timestamp: Timestamp

    @property
    def notional_value(self) -> Decimal:
        """成交名义价值 = 成交价 × 成交数量。"""
        return self.price * self.quantity


@dataclass
class Order:
    """订单实体（可变）。

    表示一个完整的订单生命周期，从提交到终态。

    订单状态变更必须通过 OrderStateMachine 进行（见 state_machine.py）。
    每次状态变更都会记录在 fills 列表中（成交时）。

    Attributes:
        client_order_id: 客户端订单 ID（幂等键）。
        exchange_order_id: 交易所返回的订单 ID。
        symbol: 交易对。
        side: 买卖方向。
        order_type: 订单类型。
        size: 原始下单数量。
        price: 下单价格（市价单为 None）。
        status: 当前订单状态。
        filled_size: 已成交数量。
        average_price: 成交均价。
        fills: 成交记录列表。
        leverage: 杠杆倍数。
        reduce_only: 是否只减仓。
        created_at: 创建时间。
        updated_at: 最后更新时间。
    """

    client_order_id: ClientOrderId
    symbol: Symbol
    side: OrderSide
    order_type: OrderType
    size: Quantity
    price: Price | None
    status: OrderStatus = OrderStatus.PENDING
    exchange_order_id: ExchangeOrderId | None = None
    filled_size: Quantity = field(default_factory=lambda: Quantity(Decimal("0")))
    average_price: Price | None = None
    fills: list[Fill] = field(default_factory=list)
    leverage: int = 1
    reduce_only: bool = False
    created_at: Timestamp = field(default_factory=lambda: Timestamp(0))
    updated_at: Timestamp = field(default_factory=lambda: Timestamp(0))

    @classmethod
    def from_request(cls, request: OrderRequest) -> Order:
        """从下单请求创建订单实体。

        Args:
            request: 下单请求值对象。

        Returns:
            新建的订单实体（状态为 PENDING）。
        """
        return cls(
            client_order_id=request.client_order_id or ClientOrderId(str(uuid.uuid4())),
            symbol=request.symbol,
            side=request.side,
            order_type=request.order_type,
            size=request.size,
            price=request.price,
            leverage=request.leverage,
            reduce_only=request.reduce_only,
        )

    @property
    def remaining_size(self) -> Decimal:
        """剩余未成交数量。"""
        return self.size - self.filled_size

    @property
    def is_active(self) -> bool:
        """是否为活跃状态。"""
        return self.status.is_active

    @property
    def is_terminal(self) -> bool:
        """是否为终态。"""
        return self.status.is_terminal

    @property
    def fill_rate(self) -> Decimal:
        """成交率 = 已成交 / 总数量。"""
        if self.size == 0:
            return Decimal("0")
        return self.filled_size / self.size

    def add_fill(self, fill: Fill) -> None:
        """添加成交记录并更新订单状态。

        更新 filled_size、average_price、fills 列表。

        Args:
            fill: 成交记录。
        """
        self.fills.append(fill)
        total_notional = sum(
            (f.price * f.quantity for f in self.fills),
            start=Decimal("0"),
        )
        self.filled_size = Quantity(self.filled_size + fill.quantity)
        if self.filled_size > 0:
            self.average_price = Price(total_notional / self.filled_size)
        self.updated_at = fill.timestamp
