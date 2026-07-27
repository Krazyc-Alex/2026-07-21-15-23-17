"""策略用例 — 策略调度与信号处理（M9）。

依据 M9 契约：策略层只产 `Signal`，执行唯一经 `TradingEngine.on_signal`（ADR-017/018）。
"""

from xpr.use_cases.strategy.config import StrategyConfig

__all__ = ["StrategyConfig"]
