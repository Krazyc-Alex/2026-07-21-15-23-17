"""策略用例 — 策略调度与信号处理（M9）。

依据 M9 契约：策略层只产 `Signal`，执行唯一经 `TradingEngine.on_signal`（ADR-017/018）。
"""

from xpr.use_cases.strategy.config import StrategyConfig
from xpr.use_cases.strategy.indicators import MACDValue, ema, macd
from xpr.use_cases.strategy.runner import StrategyRunner
from xpr.use_cases.strategy.signal_generator import SignalGenerator
from xpr.use_cases.strategy.trend_model import TrendDecision, TrendModel

__all__ = [
    "StrategyConfig",
    "MACDValue",
    "ema",
    "macd",
    "TrendDecision",
    "TrendModel",
    "SignalGenerator",
    "StrategyRunner",
]
