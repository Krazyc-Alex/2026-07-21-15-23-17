"""订单意图 — 应用层交易意图值对象（M8, S2）。

OrderIntent 是 TradingEngine 在风控门前对 Signal + 当前持仓 + 账户快照的
内部表示；通过 RiskGate 后物化为领域 OrderRequest（不改动 domain）。
依据 ADR-017（Trading Engine Responsibility Boundary）。
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from uuid import uuid4

from xpr.domain.order.value_objects import (
    MarginMode,
    OrderSide,
    OrderType,
    PositionSide,
    TradeMode,
)
from xpr.domain.shared.types import ClientOrderId, Price, Quantity, Symbol
from xpr.domain.strategy.signal import Signal

__all__ = ["OrderIntent"]


@dataclass(frozen=True)
class OrderIntent:
    """订单意图（应用层不可变值对象）。

    由 TradingEngine.on_signal 从 Signal + PositionTracker + AccountPort 快照构造，
    通过 RiskGate 后物化为 OrderRequest。新增类型属应用层（xpr/use_cases/trading/），
    不进入 domain（Domain Freeze G-1）。

    Attributes:
        intent_id: 意图唯一标识（uuid4，审计溯源）。
        signal_ref: 来源 Signal 标识（symbol:interval:timestamp）。
        symbol: 交易对。
        side: 买卖方向。
        order_type: 订单类型（M8 默认 MARKET）。
        size: 数量（合约张数）。
        client_order_id: 客户端订单 ID（幂等键，供 FundSafetyContext 重复检测）。
        price: 价格（市价单为 None）。
        reduce_only: 是否仅平仓（M8 默认 False=开仓）。
        leverage: 杠杆倍数。
        margin_mode: 保证金模式。
        td_mode: 交易模式（OKX tdMode）。
        position_side: 持仓方向（单向模式固定 NET）。
        reason: 意图原因（来自 Signal.reason，便于审计）。
    """

    intent_id: str
    signal_ref: str
    symbol: Symbol
    side: OrderSide
    order_type: OrderType
    size: Quantity
    client_order_id: ClientOrderId
    price: Price | None = None
    reduce_only: bool = False
    leverage: int = 1
    margin_mode: MarginMode = MarginMode.CROSS
    td_mode: TradeMode = TradeMode.CROSS
    position_side: PositionSide = PositionSide.NET
    reason: str = ""

    @classmethod
    def from_signal(
        cls,
        signal: Signal,
        *,
        leverage: int,
        margin_mode: MarginMode,
        max_position_size: int,
        client_order_id: ClientOrderId,
        price: Price | None = None,
        reduce_only: bool = False,
    ) -> OrderIntent:
        """从可操作 Signal 构造开仓意图。

        Args:
            signal: 策略信号（须 is_actionable）。
            leverage: 杠杆倍数（来自 TradingConfig.leverage）。
            margin_mode: 保证金模式（来自 TradingConfig.margin_mode）。
            max_position_size: 最大持仓量（来自 RiskConfig.max_position_size），
                用于按信号强度换算下单张数。
            client_order_id: 引擎统一生成的幂等键。
            price: 限价单价格（市价单为 None）。
            reduce_only: 是否仅平仓。

        Returns:
            订单意图。
        """
        side = OrderSide.BUY if signal.direction.is_long else OrderSide.SELL
        size_units = max(1, int(round(max_position_size * float(signal.strength))))
        return cls(
            intent_id=str(uuid4()),
            signal_ref=f"{signal.symbol}:{signal.interval}:{signal.timestamp}",
            symbol=signal.symbol,
            side=side,
            order_type=OrderType.MARKET if price is None else OrderType.LIMIT,
            size=Quantity(Decimal(size_units)),
            client_order_id=client_order_id,
            price=price,
            reduce_only=reduce_only,
            leverage=leverage,
            margin_mode=margin_mode,
            td_mode=TradeMode.from_margin_mode(margin_mode),
            position_side=PositionSide.NET,
            reason=signal.reason,
        )
