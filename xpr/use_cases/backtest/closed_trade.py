"""ClosedTrade — 回测交易结果事实（M10 Step 10.6, DP-31 / OBS-10.6-01）。

应用层结果类型（**非 domain 实体**，依据 G-1 / ADR-019）。由 ``PositionLedger``
在平仓时产出，承载单笔已平仓交易的可解释统计字段，供 ``MetricsCalculator`` 纯计算
消费（DP-26 / DP-29）。

``realized_pnl`` 的**唯一 owner** 是 ``PositionLedger`` —— Metrics 仅读取，禁止重算
（DP-29）。``fee`` 为平仓部分分摊手续费（部分/全平 = 该 fill.fee；反手按比例，DP-31）。

禁止：import xpr.adapters / xpr.infrastructure / xpr.entry（DP-26 隔离边界，OBS-10.6-03）。
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from xpr.domain.shared.position_side import PositionSide
from xpr.domain.shared.types import Price, Quantity, Symbol, Timestamp


@dataclass(frozen=True)
class ClosedTrade:
    """单笔已平仓交易结果事实。

    由 ``PositionLedger._reduce_or_flip`` 在平仓分支产生（OBS-10.6-01：部分平仓/
    反手均仅 ``closed = min(close, cur)`` 部分产生一笔）。

    Attributes:
        symbol: 交易对。
        side: 被平仓方向（LONG / SHORT，取平仓前仓位方向）。
        entry_price: 开仓均价（Position 的 entry_price，已是均价）。
        exit_price: 平仓成交价（fill.price）。
        quantity: 实际平仓数量（部分平仓为已平部分，< 原仓位）。
        realized_pnl: 已实现盈亏（毛，未扣费；owner = PositionLedger）。
        fee: 该笔平仓分摊手续费（Decimal）。
        opened_at: 该仓位腿开仓时间戳（由 PositionLedger 内部 ``_opened_at`` 追踪）。
        closed_at: 平仓成交时间戳（== fill.timestamp）。
    """

    symbol: Symbol
    side: PositionSide
    entry_price: Price
    exit_price: Price
    quantity: Quantity
    realized_pnl: Decimal
    fee: Decimal
    opened_at: Timestamp
    closed_at: Timestamp
