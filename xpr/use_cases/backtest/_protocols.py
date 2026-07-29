"""Backtest 回测执行层结构协议（M10 Step 10.5, DP-25）。

ADR-019 / DP-25：在 use_cases 内定义结构协议，避免 ``use_cases → import adapters.backtest``
（import-linter 4 KEPT 合规，沿用 10.2 ``MatchingEngineProtocol`` 先例）。仅描述
BacktestRunner 对「当前回放价注入源」的最小契约；不动 ``ports/`` 层。

禁止：import xpr.adapters.okx / aiohttp / websocket（E5）。
"""

from __future__ import annotations

from typing import Protocol, runtime_checkable

from xpr.domain.shared.types import Price, Timestamp


@runtime_checkable
class PriceFeedProtocol(Protocol):
    """回测价格源协议（DP-25）。

    由 BacktestRunner 经 ``update_market`` 注入每根 K 线的收盘回放价与时间戳；
    结构满足者（如 ``SimulationBroker``）即可注入，无需继承 ``Protocol``。
    """

    def update_market(self, price: Price, timestamp: Timestamp) -> None:
        """注入当前回放价与事件时间戳（candle.close_price / candle.close_time）。"""
        ...
