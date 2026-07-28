"""Step 9.2 指标纯函数单元测试（覆盖率目标 ≥90%）。

覆盖：
- EMA：period=1 / 正常窗口 / 空输入 / 数据不足 / 非法 period
- MACD：fast<slow 校验 / histogram 正确 / 确定性输出 / 数据不足
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from xpr.domain.shared.types import Price
from xpr.use_cases.strategy.indicators import MACDValue, ema, macd


def _p(values: list[str]) -> list[Price]:
    return [Price(Decimal(v)) for v in values]


# --- EMA ---


def test_ema_period_one_returns_closes() -> None:
    closes = _p(["1", "2", "3", "4"])
    result = ema(closes, period=1)
    assert result == [Decimal("1"), Decimal("2"), Decimal("3"), Decimal("4")]


def test_ema_empty_returns_empty() -> None:
    assert ema([], period=12) == []


def test_ema_insufficient_data_returns_empty() -> None:
    # period=5 但只有 2 个收盘价 → 不足以播种
    assert ema(_p(["1", "2"]), period=5) == []


def test_ema_normal_window_matches_known() -> None:
    # closes=[1,2,3,4,5], period=3, α=0.5
    # i0 warmup SMA=1; i1 warmup SMA=1.5; i2 seed=(1+2+3)/3=2;
    # i3=4*0.5+2*0.5=3; i4=5*0.5+3*0.5=4
    closes = _p(["1", "2", "3", "4", "5"])
    assert ema(closes, period=3) == [
        Decimal("1"),
        Decimal("1.5"),
        Decimal("2"),
        Decimal("3"),
        Decimal("4"),
    ]


def test_ema_negative_period_raises() -> None:
    with pytest.raises(ValueError, match="period must be positive"):
        ema(_p(["1", "2", "3"]), period=0)


def test_ema_full_length_output() -> None:
    closes = _p(["10", "20", "30", "40", "50", "60"])
    result = ema(closes, period=3)
    assert len(result) == len(closes)  # 等长（含 warmup）


# --- MACD ---


def test_macd_requires_fast_less_than_slow() -> None:
    closes = _p(["1", "2", "3", "4", "5"])
    with pytest.raises(ValueError, match="fast < slow"):
        macd(closes, fast=26, slow=12, signal=9)


def test_macd_non_positive_period_raises() -> None:
    closes = _p(["1", "2", "3", "4", "5"])
    with pytest.raises(ValueError, match="must be positive"):
        macd(closes, fast=0, slow=12, signal=9)


def test_macd_histogram_correct() -> None:
    # 手工可验证小例：fast=2, slow=3, signal=2, closes=[1,2,3,4,5]
    # ema_fast = [1, 1.5, 2.5, 3.5, 4.5]
    # ema_slow = [1, 1.5, 2, 3, 4]
    # macd_line_series = [0, 0, 0.5, 0.5, 0.5] → macd_line=0.5
    # signal_line = EMA(macd_line_series, 2) 末值 = 13/27 ≈ 0.481481
    # histogram = 0.5 - 13/27 = 1/54 ≈ 0.0185185
    closes = _p(["1", "2", "3", "4", "5"])
    mv = macd(closes, fast=2, slow=3, signal=2)
    assert isinstance(mv, MACDValue)
    # histogram 严格等于 macd_line - signal_line（不变量，精确）
    assert mv.histogram == mv.macd_line - mv.signal_line
    # macd_line 手算为 0.5；Decimal 除法累积存在 ~1e-27 漂移，放宽至 1e-9
    assert abs(mv.macd_line - Decimal("0.5")) < Decimal("1e-9")
    # signal_line 精确等于 13/27（同上放宽）
    assert abs(mv.signal_line - Decimal(13) / Decimal(27)) < Decimal("1e-9")


def test_macd_macd_line_equals_ema_diff() -> None:
    closes = _p(["1", "2", "3", "4", "5", "6", "7", "8"])
    ef = ema(closes, 2)
    es = ema(closes, 3)
    mv = macd(closes, fast=2, slow=3, signal=2)
    assert mv.macd_line == ef[-1] - es[-1]


def test_macd_insufficient_data_raises() -> None:
    # 仅有 2 个收盘价，slow=5 → 不足以播种
    closes = _p(["1", "2"])
    with pytest.raises(ValueError, match="insufficient data"):
        macd(closes, fast=2, slow=5, signal=2)


def test_macd_deterministic() -> None:
    closes = _p(["1", "2", "3", "4", "5", "6", "7", "8", "9", "10"])
    a = macd(closes, fast=4, slow=8, signal=3)
    b = macd(closes, fast=4, slow=8, signal=3)
    assert a == b
    assert a.macd_line == b.macd_line
    assert a.signal_line == b.signal_line
    assert a.histogram == b.histogram
