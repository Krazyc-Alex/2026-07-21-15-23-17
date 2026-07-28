"""M9 策略层配置值对象（应用层，仅依赖 domain）。

`StrategyConfig` 由组合根从 `SystemConfig` 映射注入（同 M8 `TradingEngineConfig` 模式）。
依据 M9 契约 DP-3 / DP-4 / DP-5：指标周期、双周期、强度归一化尺度均在此配置，
不持有任何端口 / IO 引用（G-2 无预测型抽象）。
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from xpr.domain.market.candle import CandleInterval
from xpr.domain.shared.types import Symbol


@dataclass(frozen=True)
class StrategyConfig:
    """M9 策略层配置（不可变值对象）。

    仅描述策略需要的参数；执行路径无关（策略层只产 `Signal`，见 ADR-018）。
    """

    symbol: Symbol
    entry_interval: CandleInterval = CandleInterval.M15
    trend_interval: CandleInterval = CandleInterval.H1
    ema_fast_period: int = 12
    ema_slow_period: int = 26
    # 1H 趋势过滤用的长期 EMA 周期（如 200）；定多/空偏向，门控 15m 入场方向。
    trend_ema_period: int = 200
    macd_fast_period: int = 12
    macd_slow_period: int = 26
    macd_signal_period: int = 9
    # 强度归一化尺度：指标价格偏离达到该比例（如 2%）即映射为 strength=1.0
    strength_scale: Decimal = Decimal("0.02")
