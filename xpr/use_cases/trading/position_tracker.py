"""持仓跟踪 — 应用层持仓状态机（M8, S3）。

PositionTracker 维护 per-symbol 持仓生命周期，消费既有 Position 实体（只读）与 Order
成交更新。依据 C2：**AccountPort 是唯一真相源，PositionTracker 仅为其投影（Projection）**。
依据 ADR-017。
"""

from __future__ import annotations

from enum import Enum

from xpr.domain.account.position import Position
from xpr.domain.shared.types import Symbol

__all__ = ["PositionLifecycle", "PositionTracker"]


class PositionLifecycle(Enum):
    """持仓生命周期状态（应用层，不进入 domain）。

    flat -> opening -> open -> managing/closing -> flat
    """

    FLAT = "flat"
    OPENING = "opening"
    OPEN = "open"
    MANAGING = "managing"
    CLOSING = "closing"


class PositionTracker:
    """持仓跟踪器（应用层投影）。

    维护 per-symbol 生命周期状态与最新 Position 投影。
    单一真相源为 AccountPort.get_position；本跟踪器仅是对账后的本地投影，
    绝不成为第二个 Position 来源（C2）。
    """

    def __init__(self) -> None:
        self._lifecycle: dict[Symbol, PositionLifecycle] = {}
        self._projections: dict[Symbol, Position | None] = {}

    def get_state(self, symbol: Symbol) -> PositionLifecycle:
        """查询某交易对的持仓生命周期状态。"""
        return self._lifecycle.get(symbol, PositionLifecycle.FLAT)

    def get_projection(self, symbol: Symbol) -> Position | None:
        """查询某交易对的最新持仓投影（只读，来自 AccountPort 快照）。"""
        return self._projections.get(symbol)

    def on_order_placed(self, symbol: Symbol, *, reduce_only: bool) -> None:
        """订单提交成功后调用：状态跃迁 flat/open -> opening/closing。"""
        self._lifecycle[symbol] = (
            PositionLifecycle.CLOSING if reduce_only else PositionLifecycle.OPENING
        )

    def on_fill_confirmed(self, symbol: Symbol, *, reduce_only: bool) -> None:
        """成交确认后调用：opening/closing -> open/flat。"""
        self._lifecycle[symbol] = (
            PositionLifecycle.FLAT if reduce_only else PositionLifecycle.OPEN
        )

    def reconcile_position(self, symbol: Symbol, position: Position | None) -> None:
        """依据 AccountPort 单标的快照校正投影（C2：真相源为 AccountPort）。"""
        if position is None or not position.is_open:
            self._lifecycle[symbol] = PositionLifecycle.FLAT
            self._projections[symbol] = position if position is not None and position.size > 0 else None
        else:
            self._lifecycle[symbol] = PositionLifecycle.OPEN
            self._projections[symbol] = position

    def reconcile(self, positions: list[Position]) -> None:
        """依据 AccountPort 全量持仓快照校正投影（start 阶段对账）。"""
        seen: set[Symbol] = set()
        for pos in positions:
            seen.add(pos.symbol)
            self.reconcile_position(pos.symbol, pos)
        # 清掉真相源中已不存在的持仓（保持投影与真相源一致）
        for symbol in list(self._lifecycle.keys()):
            if symbol not in seen:
                self._lifecycle[symbol] = PositionLifecycle.FLAT
                self._projections[symbol] = None
