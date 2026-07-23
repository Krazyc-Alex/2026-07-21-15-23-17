"""行情事件基类 — 统一行情事件抽象（P0-008 修正）。

P0-008 修正：新增 MarketEvent 统一抽象，解耦策略基类与 Candle 的直接绑定。
支持未来扩展（tick 策略、orderbook 策略、funding 策略）。
M1 仅定义基类，其他子类在后续 Milestone 添加。

依据 STRAT-020（on_signal/on_tick）、STRAT-021（信号处理/持仓管理）。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from xpr.domain.shared.events import DomainEvent
from xpr.domain.shared.types import Symbol, Timestamp


class MarketEventType(Enum):
    """行情事件类型。

    标识行情事件的来源类型，用于策略基类的分发逻辑。

    Attributes:
        CANDLE_CLOSED: K 线闭合事件（M1 实现）。
        TICK_UPDATED: Tick 更新事件（后续 Milestone）。
        ORDERBOOK_UPDATED: 深度更新事件（后续 Milestone）。
        FUNDING_RATE_UPDATED: 资金费率更新事件（后续 Milestone）。
    """

    CANDLE_CLOSED = "candle_closed"
    TICK_UPDATED = "tick_updated"
    ORDERBOOK_UPDATED = "orderbook_updated"
    FUNDING_RATE_UPDATED = "funding_rate_updated"


@dataclass(frozen=True)
class MarketEvent(DomainEvent):
    """行情事件基类。

    所有行情事件的统一抽象。策略引擎通过 on_market_event 消费。
    继承 DomainEvent，自动获取 event_id 和 occurred_at。

    Attributes:
        event_type: 事件类型。
        symbol: 交易对。
        timestamp: 行情时间戳（Unix 毫秒）。
    """

    event_type: MarketEventType = MarketEventType.CANDLE_CLOSED
    symbol: Symbol = Symbol("")
    timestamp: Timestamp = Timestamp(0)
