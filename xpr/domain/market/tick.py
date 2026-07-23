"""Tick 值对象 — 最新成交价快照。

依据 ARCH-023（行情上下文）、OKX-070~080（Tick 数据格式）。

Tick 表示单笔最新成交信息，用于实时行情推送。
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from xpr.domain.shared.types import Price, Quantity, Symbol, Timestamp


@dataclass(frozen=True)
class Tick:
    """最新成交价快照（不可变）。

    表示某一时刻的最新成交信息。

    Attributes:
        symbol: 交易对。
        last_price: 最新成交价。
        last_quantity: 最新成交量。
        bid_price: 买一价。
        ask_price: 卖一价。
        bid_quantity: 买一量。
        ask_quantity: 卖一量。
        timestamp: 时间戳（Unix 毫秒）。
    """

    symbol: Symbol
    last_price: Price
    last_quantity: Quantity
    bid_price: Price
    ask_price: Price
    bid_quantity: Quantity
    ask_quantity: Quantity
    timestamp: Timestamp

    @property
    def spread(self) -> Decimal:
        """买卖价差 = 卖一价 - 买一价。"""
        return self.ask_price - self.bid_price

    @property
    def mid_price(self) -> Decimal:
        """中间价 = (买一价 + 卖一价) / 2。"""
        return (self.bid_price + self.ask_price) / 2

    @property
    def spread_ratio(self) -> Decimal:
        """价差比率 = 价差 / 中间价。"""
        mid = self.mid_price
        if mid == 0:
            return Decimal("0")
        return self.spread / mid
