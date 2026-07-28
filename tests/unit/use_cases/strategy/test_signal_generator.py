"""Step 9.4 信号生成器单元测试（覆盖率目标 ≥90%，AC-SG-*）。

覆盖（依据 Step 9.4 Scope Freeze）：
- 方向映射（AC-SG-03）：LONG → LONG Signal、SHORT → SHORT Signal、NEUTRAL → None。
- 可操作过滤（AC-SG-04）：strength=0（及 <0）→ None，避免进入 M8。
- 字段映射：symbol / strength / reason / interval（取自 candle）/ close_price / timestamp。
- 生成的 Signal 满足 domain 不变量（is_actionable）。

注：本模块不构造任何执行对象，仅验证「判定 → 领域 Signal」纯转换。
"""

from __future__ import annotations

from decimal import Decimal

from xpr.domain.market.candle import Candle, CandleInterval
from xpr.domain.shared.types import Price, Quantity, Symbol, Timestamp
from xpr.domain.strategy.signal import SignalDirection
from xpr.use_cases.strategy.config import StrategyConfig
from xpr.use_cases.strategy.signal_generator import SignalGenerator
from xpr.use_cases.strategy.trend_model import TrendDecision

SYMBOL = Symbol("XRP-USDT-SWAP")
M15_MS = 900_000
H1_MS = 3_600_000


def _candle(close: Decimal, interval: CandleInterval, ct: int) -> Candle:
    hi = close + Decimal("0.01")
    lo = close - Decimal("0.01")
    return Candle(
        symbol=SYMBOL,
        interval=interval,
        open_time=Timestamp(ct - M15_MS),
        close_time=Timestamp(ct),
        open_price=Price(close),
        high_price=Price(hi),
        low_price=Price(lo),
        close_price=Price(close),
        volume=Quantity(Decimal("1")),
        volume_quote=Decimal("1"),
    )


def _generator() -> SignalGenerator:
    return SignalGenerator(StrategyConfig(symbol=SYMBOL))


# --- 方向映射（AC-SG-03） ---


def test_long_decision_yields_long_signal() -> None:
    gen = _generator()
    decision = TrendDecision(
        SignalDirection.LONG,
        Decimal("0.6"),
        "h1_uptrend+m15_ema12_above_ema26",
    )
    sig = gen.generate(decision, _candle(Decimal("0.50"), CandleInterval.M15, 1_700_000_000_000))
    assert sig is not None
    assert sig.direction is SignalDirection.LONG
    assert sig.strength == Decimal("0.6")
    assert sig.reason == "h1_uptrend+m15_ema12_above_ema26"


def test_short_decision_yields_short_signal() -> None:
    gen = _generator()
    decision = TrendDecision(
        SignalDirection.SHORT,
        Decimal("0.4"),
        "h1_downtrend+m15_ema12_below_ema26",
    )
    sig = gen.generate(decision, _candle(Decimal("0.60"), CandleInterval.M15, 1_700_000_000_000))
    assert sig is not None
    assert sig.direction is SignalDirection.SHORT
    assert sig.strength == Decimal("0.4")
    assert sig.reason == "h1_downtrend+m15_ema12_below_ema26"


def test_neutral_decision_yields_none() -> None:
    gen = _generator()
    decision = TrendDecision(SignalDirection.NEUTRAL, Decimal("0"), "trend_entry_misaligned")
    assert gen.generate(decision, _candle(Decimal("0.50"), CandleInterval.M15, 1)) is None


# --- 可操作过滤（AC-SG-04） ---


def test_zero_strength_is_filtered() -> None:
    gen = _generator()
    decision = TrendDecision(
        SignalDirection.LONG,
        Decimal("0"),
        "h1_uptrend+m15_ema12_above_ema26",
    )
    assert gen.generate(decision, _candle(Decimal("0.50"), CandleInterval.M15, 1)) is None


def test_negative_strength_is_filtered() -> None:
    gen = _generator()
    decision = TrendDecision(SignalDirection.LONG, Decimal("-0.1"), "x")
    assert gen.generate(decision, _candle(Decimal("0.50"), CandleInterval.M15, 1)) is None


# --- 字段映射 ---


def test_signal_copies_context_fields() -> None:
    gen = _generator()
    ct = 1_700_000_000_000
    decision = TrendDecision(SignalDirection.LONG, Decimal("0.55"), "r")
    sig = gen.generate(decision, _candle(Decimal("0.50"), CandleInterval.M15, ct))
    assert sig is not None
    assert sig.symbol == SYMBOL
    assert sig.close_price == Price(Decimal("0.50"))
    assert sig.timestamp == Timestamp(ct)
    assert sig.interval == "15m"


def test_signal_interval_uses_candle_interval() -> None:
    gen = _generator()
    decision = TrendDecision(SignalDirection.SHORT, Decimal("0.5"), "r")
    sig = gen.generate(decision, _candle(Decimal("0.60"), CandleInterval.H1, 1_700_000_000_000))
    assert sig is not None
    assert sig.interval == "1H"


def test_generated_signal_is_actionable() -> None:
    gen = _generator()
    decision = TrendDecision(SignalDirection.SHORT, Decimal("0.7"), "r")
    sig = gen.generate(decision, _candle(Decimal("0.60"), CandleInterval.M15, 1))
    assert sig is not None
    assert sig.is_actionable
