"""策略抽象基类 — 所有策略的统一接口。

P0-008 修正：新增 on_market_event 统一行情事件入口，
解耦策略基类与 Candle 的直接绑定。支持未来扩展（tick/orderbook/funding）。

依据 STRAT-010（纯领域逻辑）、STRAT-020（on_signal/on_tick）、STRAT-021（信号/持仓管理）。
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from xpr.domain.market.candle import Candle
from xpr.domain.market.events import MarketEvent
from xpr.domain.order.value_objects import OrderRequest
from xpr.domain.strategy.signal import Signal
from xpr.domain.strategy.state import StrategyState


class StrategyBase(ABC):
    """策略基类（满足 STRAT-010 纯领域逻辑）。

    所有策略继承此类，实现 on_signal 和 on_tick 方法。
    on_market_event 提供统一的行情事件入口，M1 阶段默认返回 None（不委托具体处理），具体策略在 M11 实现时可覆盖。

    依据 STRAT-020：实现 on_signal 和 on_tick。
    依据 STRAT-021：on_signal 处理开仓决策，on_tick 处理持仓管理。

    Attributes:
        name: 策略名称。
        state: 当前策略状态。
    """

    def __init__(self, name: str) -> None:
        """初始化策略。

        Args:
            name: 策略名称（用于日志和标识）。
        """
        self._name = name
        self._state: StrategyState = StrategyState.WAIT_SIGNAL

    @property
    def name(self) -> str:
        """策略名称。"""
        return self._name

    @property
    def state(self) -> StrategyState:
        """当前策略状态。"""
        return self._state

    @abstractmethod
    async def on_signal(self, signal: Signal) -> OrderRequest | None:
        """处理交易信号，返回下单请求或 None（依据 STRAT-021）。

        当策略处于 WAIT_SIGNAL 状态时，收到交易信号后调用此方法。
        返回 OrderRequest 表示开仓，返回 None 表示不操作。

        Args:
            signal: 交易信号。

        Returns:
            下单请求或 None。
        """

    @abstractmethod
    async def on_tick(self, candle: Candle) -> OrderRequest | None:
        """处理新 K 线闭合，返回下单请求或 None（依据 STRAT-021）。

        当策略处于持仓管理状态时，每根 K 线闭合后调用此方法。
        用于执行止损/止盈/移动止损等持仓管理操作。

        Args:
            candle: 已闭合的 K 线。

        Returns:
            下单请求（平仓/加仓）或 None。
        """

    async def on_market_event(self, event: MarketEvent) -> OrderRequest | None:
        """统一行情事件入口。

        默认实现：M1 阶段直接返回 None，不进行委托处理。
        子类/具体策略在 M11 实现时可覆盖此方法以委托到 on_tick 等方法。

        P0-008 修正：新增此方法作为统一扩展点。
        M1 阶段默认实现返回 None，具体策略在 M11 实现时可覆盖。

        Args:
            event: 行情事件。

        Returns:
            下单请求或 None。
        """
        return None
