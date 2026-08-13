"""持仓跟踪 — 应用层持仓状态机（M8, S3）。

PositionTracker 维护 per-symbol 持仓生命周期，消费既有 Position 实体（只读）与 Order
成交更新。依据 C2：**AccountPort 是唯一真相源，PositionTracker 仅为其投影（Projection）**。
依据 ADR-017。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from xpr.domain.account.position import Position
from xpr.domain.order.entities import Fill
from xpr.domain.shared.types import Symbol

__all__ = [
    "PositionLifecycle",
    "PositionTransitionKind",
    "PositionTransition",
    "PositionTracker",
]


class PositionLifecycle(Enum):
    """持仓生命周期状态（应用层，不进入 domain）。

    flat -> opening -> open -> managing/closing -> flat
    """

    FLAT = "flat"
    OPENING = "opening"
    OPEN = "open"
    MANAGING = "managing"
    CLOSING = "closing"


class PositionTransitionKind(Enum):
    """``update_from_fill`` 返回的持仓生命周期跃迁三态（B-INVARIANT-07）。

    不得退化为裸 ``bool`` —— ``opened`` / ``closed`` 语义必须可区分，
    否则 ``TradingEngine`` 无法判断该 emit ``PositionOpened`` 还是 ``PositionClosed``。
    """

    OPENED = "opened"
    CLOSED = "closed"
    NONE = "none"


@dataclass(frozen=True)
class PositionTransition:
    """一次成交确认引发的持仓生命周期跃迁结果（B-INVARIANT-07）。

    ``kind`` 决定引擎是否 emit 生命周期事件：``opened`` → ``PositionOpened``，
    ``closed`` → ``PositionClosed``，``none`` → 不 emit（逐笔 partial fill 不重复）。
    """

    kind: PositionTransitionKind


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

    def update_projection(
        self,
        symbol: Symbol,
        position: Position | None,
    ) -> None:
        """C 阶段投影写入入口（M12.3.2-C / ADR-023 Decision 5，C-2 方案 A）。

        OKX ``positions`` 私有频道快照经此**仅**更新 ``_projections``，
        **绝不**改写 ``_lifecycle``（C-INVARIANT-03/04 / C-R2）。WS ``flat`` 快照
        不会把 B 阶段 ``OPENING`` 生命周期误重置成 ``FLAT``——生命周期权威完全
        留给 B 由 fill 驱动的 ``update_from_fill``。

        Args:
            symbol: 交易对。
            position: 最新持仓投影（``None`` 表示当前无持仓快照）。
        """
        self._projections[symbol] = position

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

    def update_from_fill(self, fill: Fill, *, reduce_only: bool) -> PositionTransition:
        """B 阶段真实成交确认入口（M12.3.2-B / ADR-023 Decision 5）。

        每个 OKX confirmed fill 经私有 WS → adapter → 应用层 ``FillReceived`` → 此处，
        推进持仓生命周期投影，并以三态 ``PositionTransition`` 返回本次跃迁结果，供
        ``TradingEngine`` 决定是否 emit ``PositionOpened`` / ``PositionClosed``
        （B-INVARIANT-07：生命周期事件而非每笔 fill 镜像）。

        委派 ``on_fill_confirmed`` 完成状态跃迁（保持兼容 seam，B-6），仅额外捕获
        before/after 以区分 ``opened`` / ``closed`` / ``none``：

        - 非 reduce_only fill 使 ``opening/flat -> open`` ⇒ ``OPENED``
        - reduce_only fill 使 ``closing/open -> flat``   ⇒ ``CLOSED``
        - 已处 ``open`` 的后续 partial fill（状态未变） ⇒ ``NONE``

        Args:
            fill: 经 ``okx_ws_fill_to_domain`` 构造的成交（不修改 domain ``Fill``，
                B-INVARIANT-01 / D-01）。
            reduce_only: 来自 OKX raw fill 的 ``reduceOnly``（B-INVARIANT-03），
                决定该 fill 为开仓还是平仓确认。

        Returns:
            ``PositionTransition``，其 ``kind`` 为 ``OPENED`` / ``CLOSED`` / ``NONE``。
        """
        symbol = fill.symbol
        before = self.get_state(symbol)
        self.on_fill_confirmed(symbol, reduce_only=reduce_only)
        after = self.get_state(symbol)
        if before != after:
            if after is PositionLifecycle.OPEN:
                return PositionTransition(PositionTransitionKind.OPENED)
            if after is PositionLifecycle.FLAT:
                return PositionTransition(PositionTransitionKind.CLOSED)
        return PositionTransition(PositionTransitionKind.NONE)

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
