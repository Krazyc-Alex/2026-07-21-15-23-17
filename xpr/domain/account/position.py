"""仓位实体 — 精确映射 OKX posSide 参数。

P0-007 修正：PositionSide 定义已提升至 xpr/domain/shared/position_side.py
（Shared Kernel，依据 ADR-007），此处在 account 命名空间 re-export 以保持
向后兼容。
依据 OKX-091（posSide=net 单向持仓）、OKX-099（posSide 固定 net）、
MASTER-023（单向持仓模式）。

本系统使用单向模式（net），posSide 参数固定为 NET。
Position.side 字段反映实际持仓方向（LONG/SHORT/NONE），由持仓数量正负推导。
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from xpr.domain.shared.position_side import PositionSide
from xpr.domain.shared.types import Price, Quantity, Symbol, Timestamp

# PositionSide 已提升至 Shared Kernel（xpr/domain/shared/position_side.py），
# 此处在 account 命名空间 re-export 以保持向后兼容（ADR-007）。


@dataclass
class Position:
    """仓位实体。

    单向持仓模式（MASTER-023），多空双向。
    position_side 参数固定 NET（OKX-099）。
    实际持仓方向由 side 字段表示（LONG/SHORT/NONE）。

    仓位是可变实体（非 frozen），因为盈亏和保证金会实时更新。
    但对外暴露时通过快照保证一致性。

    Attributes:
        symbol: 交易对。
        side: 实际持仓方向（LONG/SHORT/NONE，NET 仅用于 OKX 参数映射）。
        size: 持仓数量（正数，张数）。
        entry_price: 开仓均价。
        margin: 保证金。
        leverage: 杠杆倍数。
        unrealized_pnl: 未实现盈亏。
        liquidation_price: 强平价格（可能为空，表示未计算）。
        timestamp: 最后更新时间（Unix 毫秒）。
    """

    symbol: Symbol
    side: PositionSide
    size: Quantity
    entry_price: Price
    margin: Decimal
    leverage: int
    unrealized_pnl: Decimal = Decimal("0")
    liquidation_price: Price | None = None
    timestamp: Timestamp = Timestamp(0)

    @property
    def is_open(self) -> bool:
        """是否有持仓。

        持仓方向为 LONG 或 SHORT 且数量大于 0 时视为有持仓。
        """
        return self.side.has_position and self.size > 0

    @property
    def is_long(self) -> bool:
        """是否为多头持仓。"""
        return self.side.is_long and self.is_open

    @property
    def is_short(self) -> bool:
        """是否为空头持仓。"""
        return self.side.is_short and self.is_open

    @property
    def notional_value(self) -> Decimal:
        """仓位名义价值（USD）。

        名义价值 = 持仓数量 × 合约面值 × 开仓均价。
        依据 OKX-040（ctVal=100 XRP/张）。
        """
        from xpr.domain.shared.constants import CONTRACT_VALUE

        return self.size * CONTRACT_VALUE * self.entry_price

    @property
    def margin_ratio(self) -> Decimal:
        """保证金占用率。

        保证金占用率 = 保证金 / 名义价值。
        越高表示风险越大，接近 1 时面临强平。
        """
        notional = self.notional_value
        if notional == 0:
            return Decimal("0")
        return self.margin / notional
