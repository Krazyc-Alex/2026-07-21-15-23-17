"""交易事件流 — 应用层 TradingEvent 子类（M8, S5）。

TradingEvent 子类继承 DomainEvent，置于应用层 xpr/use_cases/trading/ 以保 Domain Freeze
（不反向污染 domain）。既有 domain 风控事件（RiskCheckTriggered / EmergencyStopTriggered）
由引擎直接复用并经 EventStorePort 落地。
依据 ADR-017。
"""

from __future__ import annotations

from dataclasses import dataclass

from xpr.domain.shared.events import DomainEvent
from xpr.domain.shared.types import ClientOrderId, Symbol

__all__ = [
    "SignalReceived",
    "OrderIntentCreated",
    "RiskGateRejected",
    "OrderPlaced",
    "OrderRejected",
    "PositionOpened",
    "PositionClosed",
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
class EngineStopped(DomainEvent):
    """引擎停止。"""

    reason: str = ""
