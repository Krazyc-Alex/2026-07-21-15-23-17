"""订单簿（OrderBook）值对象 — 盘口深度数据。

依据 ARCH-023（行情上下文）、OKX-080~090（深度数据格式）。

OrderBook 是不可变值对象，表示某一时刻的买卖盘深度。
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from xpr.domain.shared.types import Price, Quantity, Symbol, Timestamp


@dataclass(frozen=True)
class OrderBookLevel:
    """订单簿单层（一个价位）。

    表示买卖盘中的一个价位及其数量。

    Attributes:
        price: 价格。
        quantity: 数量（合约张数）。
    """

    price: Price
    quantity: Quantity


@dataclass(frozen=True)
class OrderBook:
    """订单簿（不可变）。

    表示某一时刻的完整买卖盘深度。

    Attributes:
        symbol: 交易对。
        bids: 买盘深度（按价格降序排列，bids[0] 为买一价）。
        asks: 卖盘深度（按价格升序排列，asks[0] 为卖一价）。
        timestamp: 时间戳（Unix 毫秒）。
    """

    symbol: Symbol
    bids: list[OrderBookLevel]
    asks: list[OrderBookLevel]
    timestamp: Timestamp

    @property
    def best_bid(self) -> OrderBookLevel | None:
        """买一价（最优买价）。"""
        return self.bids[0] if self.bids else None

    @property
    def best_ask(self) -> OrderBookLevel | None:
        """卖一价（最优卖价）。"""
        return self.asks[0] if self.asks else None

    @property
    def spread(self) -> Decimal:
        """买卖价差 = 卖一价 - 买一价。"""
        if not self.best_bid or not self.best_ask:
            return Decimal("0")
        return self.best_ask.price - self.best_bid.price

    @property
    def mid_price(self) -> Decimal:
        """中间价 = (买一价 + 卖一价) / 2。"""
        if not self.best_bid or not self.best_ask:
            return Decimal("0")
        return (self.best_bid.price + self.best_ask.price) / 2

    def cumulative_bid_volume(self, levels: int = 10) -> Decimal:
        """累计买盘成交量。

        Args:
            levels: 统计深度层数（默认 10）。

        Returns:
            前 levels 层买盘的累计数量。
        """
        return sum(
            (level.quantity for level in self.bids[:levels]),
            start=Decimal("0"),
        )

    def cumulative_ask_volume(self, levels: int = 10) -> Decimal:
        """累计卖盘成交量。

        Args:
            levels: 统计深度层数（默认 10）。

        Returns:
            前 levels 层卖盘的累计数量。
        """
        return sum(
            (level.quantity for level in self.asks[:levels]),
            start=Decimal("0"),
        )

    @property
    def bid_ask_volume_ratio(self) -> Decimal:
        """买卖量比 = 累计买盘量 / 累计卖盘量。

        大于 1 表示买盘力量更强。
        """
        bid_vol = self.cumulative_bid_volume()
        ask_vol = self.cumulative_ask_volume()
        if ask_vol == 0:
            return Decimal("0")
        return bid_vol / ask_vol
