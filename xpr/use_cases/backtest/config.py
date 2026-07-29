"""BacktestConfig — 回测纯数据配置（M10 Step 10.7, DP-39）。

承载回测装配所需的最小不可变输入。禁止读取 ``.env`` / OKX 凭证 / ``SecretProvider`` /
``ConfigLoader`` / ``RuntimeMode`` 判断（DP-39）；纯值对象，零端口引用（ADR-012 G-2 无
预测型抽象）。

依据 §19 冻结字段集：``symbol / initial_balance / candles / strategy_config /
fee_rate / slippage / leverage``。引擎下单尺寸所需的 ``max_position_size`` 不在此列，
由组合根按既有字段派生（见 ``xpr/entry/backtest.py``），不扩展本配置（ADR-012）。
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from decimal import Decimal

from xpr.domain.account.balance import Balance
from xpr.domain.market.candle import Candle, CandleInterval
from xpr.domain.shared.types import Symbol
from xpr.use_cases.strategy.config import StrategyConfig


@dataclass(frozen=True)
class BacktestConfig:
    """回测配置（纯数据，DP-39）。

    Attributes:
        symbol: 交易对（如 ``XRP-USDT``）。
        initial_balance: 初始账户余额（USDT）。
        candles: 按周期分组的已闭合历史 K 线，喂入 ``HistoricalMarketDataAdapter``。
        strategy_config: 策略配置（双周期 / 指标周期 / 强度尺度）。
        fee_rate: 成交手续费率（``Decimal``，如 ``Decimal("0.0005")``）。
        slippage: 滑点（``Decimal``，默认 0）。
        leverage: 杠杆倍数（默认 1）。
    """

    symbol: Symbol
    initial_balance: Balance
    candles: Mapping[CandleInterval, Sequence[Candle]]
    strategy_config: StrategyConfig
    fee_rate: Decimal
    slippage: Decimal = Decimal("0")
    leverage: int = 1
