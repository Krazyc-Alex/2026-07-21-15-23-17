"""Step 9.3 趋势模型单元测试（覆盖率目标 ≥90%，AC-TM-04）。

覆盖（依据 Step 9.3 Scope Freeze §6）：
- Case 1：H1 上行 + M15 多头 → LONG，strength > 0
- Case 2：H1 下行 + M15 空头 → SHORT
- Case 3：周期方向冲突（H1 上行 + M15 空头）→ NEUTRAL
- Case 4：窗口不足（M15 / H1）→ NEUTRAL（失败安全，不崩溃）
- 白盒：H1 趋势过滤（上行/下行/无偏向/不足）、M15 入场（多头/空头/无交叉/不足）、
  _combine / _strength 归一化夹取 / _neutral_reason 三分支。

注：中间「偏向」以 `SignalDirection.LONG`(上行) / `SHORT`(下行) 承载（Step 9.3 不创建新方向枚举）。
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from xpr.domain.market.candle import Candle, CandleInterval
from xpr.domain.shared.types import Price, Quantity, Symbol, Timestamp
from xpr.domain.strategy.signal import SignalDirection
from xpr.use_cases.strategy.config import StrategyConfig
from xpr.use_cases.strategy.trend_model import TrendDecision, TrendModel

# --- 构造助手 ---

SYMBOL = Symbol("XRP-USDT-SWAP")
H1_MS = 3_600_000
M15_MS = 900_000


def _one(close: Decimal, interval: CandleInterval, ot: int, ct: int) -> Candle:
    hi = close + Decimal("0.01")
    lo = close - Decimal("0.01")
    return Candle(
        symbol=SYMBOL,
        interval=interval,
        open_time=Timestamp(ot),
        close_time=Timestamp(ct),
        open_price=Price(close),
        high_price=Price(hi),
        low_price=Price(lo),
        close_price=Price(close),
        volume=Quantity(Decimal("1")),
        volume_quote=Decimal("1"),
    )


def _series(
    n: int,
    start: Decimal,
    step: Decimal,
    interval: CandleInterval,
    interval_ms: int,
) -> list[Candle]:
    out: list[Candle] = []
    price = start
    for i in range(n):
        ot = i * interval_ms
        ct = ot + interval_ms
        out.append(_one(price, interval, ot, ct))
        price += step
    return out


def _model() -> TrendModel:
    return TrendModel(StrategyConfig(symbol=SYMBOL))


# --- 双周期序列（模块级，复用） ---

H1_UP = _series(250, Decimal("0.50"), Decimal("0.001"), CandleInterval.H1, H1_MS)
H1_DOWN = _series(250, Decimal("2.00"), Decimal("-0.001"), CandleInterval.H1, H1_MS)
M15_UP = _series(40, Decimal("0.50"), Decimal("0.001"), CandleInterval.M15, M15_MS)
M15_DOWN = _series(40, Decimal("0.60"), Decimal("-0.001"), CandleInterval.M15, M15_MS)


# --- Case 1：H1 上行 + M15 多头 → LONG ---

def test_case1_h1_up_m15_long_yields_long_with_strength() -> None:
    decision = _model().evaluate(M15_UP, H1_UP)
    assert decision.direction is SignalDirection.LONG
    assert decision.strength > 0
    assert decision.strength <= 1
    assert decision.reason == "h1_uptrend+m15_ema12_above_ema26"


# --- Case 2：H1 下行 + M15 空头 → SHORT ---

def test_case2_h1_down_m15_short_yields_short() -> None:
    decision = _model().evaluate(M15_DOWN, H1_DOWN)
    assert decision.direction is SignalDirection.SHORT
    assert decision.strength > 0
    assert decision.strength <= 1
    assert decision.reason == "h1_downtrend+m15_ema12_below_ema26"


# --- Case 3：周期方向冲突 → NEUTRAL ---

def test_case3_conflict_h1_up_m15_short_yields_neutral() -> None:
    decision = _model().evaluate(M15_DOWN, H1_UP)
    assert decision.direction is SignalDirection.NEUTRAL
    assert decision.strength == 0
    assert decision.reason == "trend_entry_misaligned"


# --- Case 4：窗口不足 → NEUTRAL（失败安全） ---

def test_case4_insufficient_m15_window_yields_neutral() -> None:
    m15_short = _series(10, Decimal("0.50"), Decimal("0.001"), CandleInterval.M15, M15_MS)
    decision = _model().evaluate(m15_short, H1_UP)
    assert decision.direction is SignalDirection.NEUTRAL
    assert decision.strength == 0
    assert decision.reason == "insufficient_m15_window"


def test_case4_insufficient_h1_window_yields_neutral() -> None:
    h1_short = _series(10, Decimal("0.50"), Decimal("0.001"), CandleInterval.H1, H1_MS)
    decision = _model().evaluate(M15_UP, h1_short)
    assert decision.direction is SignalDirection.NEUTRAL
    assert decision.strength == 0
    assert decision.reason == "insufficient_h1_window"


# --- 白盒：H1 趋势过滤 ---

def test_h1_trend_up_down_neutral() -> None:
    model = TrendModel(StrategyConfig(symbol=SYMBOL, trend_ema_period=3))
    asc = _series(5, Decimal("1.00"), Decimal("0.01"), CandleInterval.H1, H1_MS)
    desc = _series(5, Decimal("2.00"), Decimal("-0.01"), CandleInterval.H1, H1_MS)
    flat = _series(5, Decimal("1.00"), Decimal("0"), CandleInterval.H1, H1_MS)
    assert model._h1_trend(asc) is SignalDirection.LONG  # 上行偏向
    assert model._h1_trend(desc) is SignalDirection.SHORT  # 下行偏向
    assert model._h1_trend(flat) is SignalDirection.NEUTRAL


def test_h1_trend_insufficient_returns_none() -> None:
    model = TrendModel(StrategyConfig(symbol=SYMBOL, trend_ema_period=3))
    assert model._h1_trend([]) is None
    short = _series(2, Decimal("1.00"), Decimal("0.01"), CandleInterval.H1, H1_MS)
    assert model._h1_trend(short) is None


# --- 白盒：M15 入场 + 指标 ---

def test_m15_entry_up_down_neutral() -> None:
    model = _model()
    asc = _series(40, Decimal("0.50"), Decimal("0.001"), CandleInterval.M15, M15_MS)
    desc = _series(40, Decimal("0.60"), Decimal("-0.001"), CandleInterval.M15, M15_MS)
    flat = _series(40, Decimal("0.50"), Decimal("0"), CandleInterval.M15, M15_MS)
    fast, slow = model._m15_indicators(asc)
    assert model._entry_from(fast, slow) is SignalDirection.LONG  # 多头入场偏向
    fast_d, slow_d = model._m15_indicators(desc)
    assert model._entry_from(fast_d, slow_d) is SignalDirection.SHORT  # 空头入场偏向
    fast_f, slow_f = model._m15_indicators(flat)
    assert model._entry_from(fast_f, slow_f) is SignalDirection.NEUTRAL


def test_m15_indicators_insufficient_returns_none() -> None:
    model = _model()
    assert model._m15_indicators([]) is None
    short = _series(10, Decimal("0.50"), Decimal("0.001"), CandleInterval.M15, M15_MS)
    assert model._m15_indicators(short) is None


# --- 白盒：方向合成 ---

def test_combine_all_branches() -> None:
    assert (
        TrendModel._combine(SignalDirection.LONG, SignalDirection.LONG)
        is SignalDirection.LONG
    )
    assert (
        TrendModel._combine(SignalDirection.SHORT, SignalDirection.SHORT)
        is SignalDirection.SHORT
    )
    assert (
        TrendModel._combine(SignalDirection.LONG, SignalDirection.SHORT)
        is SignalDirection.NEUTRAL
    )
    assert (
        TrendModel._combine(SignalDirection.LONG, SignalDirection.NEUTRAL)
        is SignalDirection.NEUTRAL
    )
    assert (
        TrendModel._combine(SignalDirection.NEUTRAL, SignalDirection.LONG)
        is SignalDirection.NEUTRAL
    )


# --- 白盒：强度归一化夹取 ---

def test_strength_normalizes_and_clamps() -> None:
    model = _model()
    # deviation = (1.02 - 1.00) / 1.00 = 0.02; scale 0.02 → raw = 1.0
    assert model._strength([Decimal("1.02")], [Decimal("1.00")], Decimal("1.00")) == Decimal(
        "1"
    )
    # deviation = 0.01 / 1.00 = 0.01; scale 0.02 → raw = 0.5
    assert model._strength([Decimal("1.01")], [Decimal("1.00")], Decimal("1.00")) == Decimal(
        "0.5"
    )
    # deviation = 0.05 / 1.00 = 0.05; scale 0.02 → raw = 2.5 → clamp 1
    assert model._strength([Decimal("1.05")], [Decimal("1.00")], Decimal("1.00")) == Decimal(
        "1"
    )


# --- 白盒：NEUTRAL 理由三分支 ---

def test_neutral_reason_branches() -> None:
    assert (
        TrendModel._neutral_reason(SignalDirection.NEUTRAL, SignalDirection.LONG)
        == "h1_no_trend_bias"
    )
    assert (
        TrendModel._neutral_reason(SignalDirection.LONG, SignalDirection.NEUTRAL)
        == "m15_no_cross"
    )
    assert (
        TrendModel._neutral_reason(SignalDirection.LONG, SignalDirection.SHORT)
        == "trend_entry_misaligned"
    )


# --- TrendDecision 不可变 ---

def test_trend_decision_is_frozen() -> None:
    d = TrendDecision(SignalDirection.LONG, Decimal("0.5"), "reason")
    # frozen dataclass 赋值抛 FrozenInstanceError（AttributeError 子类）
    with pytest.raises(AttributeError):
        d.strength = Decimal("1")  # type: ignore[misc]
