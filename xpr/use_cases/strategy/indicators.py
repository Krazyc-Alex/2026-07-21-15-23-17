"""M9 策略层技术指标纯函数（应用层，DP-3 / ADR-018）。

EMA / MACD 仅为策略计算工具，不是交易领域不变量，故置于应用层纯函数。
依据 Step 9.2 Scope Freeze 与 ADR-018：
- 纯函数、无 IO、无日志依赖、无状态缓存、输入相同→输出确定；
- 禁止进入 `xpr/domain`（G-1）与 `Signal` 类（指标只影响 Signal.direction/strength/reason）；
- 不 import 任何执行端口（ADR-018 执行隔离；AC-Indicator-01）。

仅依赖 domain 数量类型 `Price` 与 stdlib。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal

from xpr.domain.shared.types import Price


@dataclass(frozen=True)
class MACDValue:
    """MACD 计算结果值对象（应用层，不进入 domain）。

    仅承载三个标量，禁止反查原始序列；下游用于趋势门控与强度归一化。
    """

    macd_line: Decimal
    signal_line: Decimal
    histogram: Decimal


def _ema_core(closes: Sequence[Decimal], period: int) -> list[Decimal]:
    """EMA 实现核心（对 `Decimal` 序列，确定性）。

    公式：``EMA_today = Price_today * α + EMA_prev * (1 - α)``，``α = 2 / (period + 1)``。

    约定：
    - 空输入或数据不足 ``len(closes) < period`` → 返回 ``[]``；
    - 数据充足 → 返回与输入**等长**序列：warmup 段（index < period-1）用滚动 SMA
      作为临时 EMA，index == period-1 处用首 ``period`` 点 SMA 播种，其后递归推进。
    """
    n = len(closes)
    if n == 0 or n < period:
        return []

    alpha = Decimal(2) / Decimal(period + 1)
    result: list[Decimal] = []
    running_sum = Decimal(0)
    prev = Decimal(0)
    for i, value in enumerate(closes):
        running_sum += value
        if i < period - 1:
            # warmup：滚动 SMA 作为临时 EMA（确定性、无外部状态）
            result.append(running_sum / Decimal(i + 1))
        elif i == period - 1:
            # 用首 `period` 点 SMA 播种首个正式 EMA
            seed = running_sum / Decimal(period)
            result.append(seed)
            prev = seed
        else:
            prev = value * alpha + prev * (Decimal(1) - alpha)
            result.append(prev)
    return result


def ema(closes: Sequence[Price], period: int) -> list[Decimal]:
    """指数移动平均（EMA）。

    公开接口（按 Step 9.2 契约）：接收 ``Sequence[Price]``，返回 ``list[Decimal]``。
    ``Price`` 是 ``Decimal`` 的子类型，经协变 `Sequence` 直接复用核心实现，无额外分配。

    - ``period <= 0`` → 抛 ``ValueError``；
    - 空输入 / 数据不足 ``len(closes) < period`` → 返回 ``[]``。

    纯函数：无 IO、无日志、无缓存；相同输入恒得相同输出。
    """
    if period <= 0:
        raise ValueError(f"ema period must be positive, got {period}")
    return _ema_core(closes, period)


def macd(
    closes: Sequence[Price],
    fast: int,
    slow: int,
    signal: int,
) -> MACDValue:
    """MACD 指标（MACD Line / Signal Line / Histogram）。

    公式：
    - ``macd_line = EMA(fast) - EMA(slow)``（取末值）；
    - ``signal_line = EMA(macd_line 序列, signal)``（取末值）；
    - ``histogram = macd_line - signal_line``。

    约定：
    - ``fast >= slow`` 或任一周期 ``<= 0`` → 抛 ``ValueError``（AC：fast < slow 校验）；
    - 数据不足以播种慢线（``len(closes) < slow``）或信号线 → 抛 ``ValueError``；
    - 纯函数：相同输入恒得相同输出。

    返回应用层 ``MACDValue``，不进入 domain、不进入 ``Signal``。
    """
    if fast <= 0 or slow <= 0 or signal <= 0:
        raise ValueError(
            f"macd periods must be positive, got fast={fast} slow={slow} signal={signal}"
        )
    if fast >= slow:
        raise ValueError(f"macd requires fast < slow, got fast={fast} slow={slow}")

    ema_fast = ema(closes, fast)
    ema_slow = ema(closes, slow)
    if not ema_fast or not ema_slow:
        raise ValueError(
            f"insufficient data for MACD: need at least {slow} closes, got {len(closes)}"
        )

    n = len(ema_fast)
    macd_line_series = [ema_fast[i] - ema_slow[i] for i in range(n)]
    signal_series = _ema_core(macd_line_series, signal)
    if not signal_series:
        raise ValueError(
            f"insufficient data for MACD signal line: need at least {signal} macd points"
        )

    macd_line = macd_line_series[-1]
    signal_line = signal_series[-1]
    return MACDValue(
        macd_line=macd_line,
        signal_line=signal_line,
        histogram=macd_line - signal_line,
    )
