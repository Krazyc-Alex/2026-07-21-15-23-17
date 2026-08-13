"""交易事件流 — 应用层 TradingEvent 子类（M8, S5）。

TradingEvent 子类继承 DomainEvent，置于应用层 xpr/use_cases/trading/ 以保 Domain Freeze
（不反向污染 domain）。既有 domain 风控事件（RiskCheckTriggered / EmergencyStopTriggered）
由引擎直接复用并经 EventStorePort 落地。
依据 ADR-017。
"""

from __future__ import annotations

from dataclasses import dataclass

from xpr.domain.account.position import Position
from xpr.domain.order.entities import Fill
from xpr.domain.shared.events import DomainEvent
from xpr.domain.shared.types import (
    ClientOrderId,
    Symbol,
)

__all__ = [
    "SignalReceived",
    "OrderIntentCreated",
    "RiskGateRejected",
    "OrderPlaced",
    "OrderRejected",
    "FillReceived",
    "PositionOpened",
    "PositionClosed",
    "PositionUpdated",
    "EngineStopped",
]


@dataclass(frozen=True)
class SignalReceived(DomainEvent):
    """信号已接收（on_signal 入口）。"""

    signal_ref: str = ""
    symbol: Symbol = Symbol("")
    direction: str = ""


@dataclass(frozen=True)
class OrderIntentCreated(DomainEvent):
    """订单意图已构建（物化 OrderRequest 前）。"""

    intent_id: str = ""
    symbol: Symbol = Symbol("")
    side: str = ""
    size: str = ""


@dataclass(frozen=True)
class RiskGateRejected(DomainEvent):
    """风控门拒绝下单。"""

    intent_id: str = ""
    reason: str = ""
    check_type: str = ""


@dataclass(frozen=True)
class OrderPlaced(DomainEvent):
    """订单已提交交易所（place_order 成功）。"""

    client_order_id: ClientOrderId = ClientOrderId("")
    symbol: Symbol = Symbol("")
    side: str = ""
    size: str = ""


@dataclass(frozen=True)
class OrderRejected(DomainEvent):
    """订单被拒（端口返回 Failure 或异常）。"""

    client_order_id: ClientOrderId = ClientOrderId("")
    symbol: Symbol = Symbol("")
    reason: str = ""


@dataclass(frozen=True)
class FillReceived(DomainEvent):
    """成交已接收（M12.3.2-B / ADR-023 D-02 定稿）。

    B 阶段**唯一的应用层成交事实入口**（B-INVARIANT-02）。每个 OKX confirmed
    fill 经私有 WS → ``FillReceived``，由 ``TradingEngine._process_fill`` 构造并经
    事件存储落地，再驱动 ``PositionTracker.update_from_fill``。

    ``reduce_only`` 来自 OKX raw fill 的 ``reduceOnly``，在 adapter→application 边界
    不得丢失（B-INVARIANT-03）；``Fill`` 为既有领域值对象（禁止为 B 增加字段，
    B-INVARIANT-01 / D-01）。

    注意：这是外部执行事实进入交易应用层的事件，**不是** domain Order Aggregate 状态
    变化事件，故为 application event 而非 domain event（D-02）。
    """

    fill: Fill
    reduce_only: bool = False


@dataclass(frozen=True)
class PositionOpened(DomainEvent):
    """持仓开启（成交确认）。"""

    symbol: Symbol = Symbol("")
    side: str = ""
    size: str = ""


@dataclass(frozen=True)
class PositionClosed(DomainEvent):
    """持仓平仓（成交确认）。"""

    symbol: Symbol = Symbol("")
    size: str = ""


@dataclass(frozen=True)
class PositionUpdated(DomainEvent):
    """持仓快照已接收（M12.3.2-C / ADR-023 Decision 5）。

    这是 OKX ``positions`` 私有频道推送的**快照事件**（snapshot），不是持仓
    生命周期事件（lifecycle event）。它仅把交易所当前持仓投影传入应用层，
    由 ``TradingEngine._process_position`` 驱动 ``PositionTracker.update_projection``，
    **绝不**触发 ``PositionOpened`` / ``PositionClosed``（C-INVARIANT-05 / C-R3）。

    注意：这是外部执行事实的"当前状态快照"进入交易应用层的事件，
    非 domain Position Aggregate 状态变化事件，故为 application event 而非
    domain event（ADR-017）。
    """

    position: Position      # domain Position：symbol/side/size/entry_price/margin/...
                            #   position.timestamp 已承载快照发生时间


@dataclass(frozen=True)
class EngineStopped(DomainEvent):
    """引擎停止。"""

    reason: str = ""
