"""交易信号测试 — signal.py。

验证 SignalDirection 枚举、Signal 值对象属性。
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from xpr.domain.shared.types import Interval, Price, Symbol, Timestamp
from xpr.domain.strategy.exceptions import InvalidSignalError
from xpr.domain.strategy.signal import Signal, SignalDirection


class TestSignalDirection:
    """SignalDirection 枚举测试。"""

    def test_long_is_long(self) -> None:
        assert SignalDirection.LONG.is_long is True

    def test_short_is_short(self) -> None:
        assert SignalDirection.SHORT.is_short is True

    def test_neutral_is_neutral(self) -> None:
        assert SignalDirection.NEUTRAL.is_neutral is True

    def test_long_is_actionable(self) -> None:
        assert SignalDirection.LONG.is_actionable is True

    def test_short_is_actionable(self) -> None:
        assert SignalDirection.SHORT.is_actionable is True

    def test_neutral_not_actionable(self) -> None:
        assert SignalDirection.NEUTRAL.is_actionable is False


class TestSignal:
    """Signal 值对象测试。"""

    def _make_signal(
        self,
        direction: SignalDirection = SignalDirection.LONG,
        strength: Decimal = Decimal("0.8"),
    ) -> Signal:
        return Signal(
            symbol=Symbol("XRP-USDT-SWAP"),
            direction=direction,
            strength=strength,
            interval=Interval("15m"),
            close_price=Price(Decimal("0.5234")),
            timestamp=Timestamp(1700000000000),
            reason="EMA 金叉",
        )

    def test_validate_passes_valid(self) -> None:
        signal = self._make_signal(strength=Decimal("0.5"))
        signal.validate()  # 不抛异常

    def test_validate_fails_negative_strength(self) -> None:
        signal = self._make_signal(strength=Decimal("-0.1"))
        with pytest.raises(InvalidSignalError, match="信号强度"):
            signal.validate()

    def test_validate_fails_over_one_strength(self) -> None:
        signal = self._make_signal(strength=Decimal("1.1"))
        with pytest.raises(InvalidSignalError, match="信号强度"):
            signal.validate()

    def test_is_actionable_long_with_strength(self) -> None:
        signal = self._make_signal(direction=SignalDirection.LONG, strength=Decimal("0.8"))
        assert signal.is_actionable is True

    def test_is_actionable_neutral(self) -> None:
        signal = self._make_signal(direction=SignalDirection.NEUTRAL, strength=Decimal("0.8"))
        assert signal.is_actionable is False

    def test_is_actionable_zero_strength(self) -> None:
        signal = self._make_signal(direction=SignalDirection.LONG, strength=Decimal("0"))
        assert signal.is_actionable is False

    def test_is_strong_above_threshold(self) -> None:
        signal = self._make_signal(strength=Decimal("0.7"))
        assert signal.is_strong is True

    def test_is_strong_below_threshold(self) -> None:
        signal = self._make_signal(strength=Decimal("0.69"))
        assert signal.is_strong is False

    def test_is_frozen(self) -> None:
        signal = self._make_signal()
        try:
            signal.strength = Decimal("0.5")  # type: ignore[misc]
            raise AssertionError("应抛出 FrozenInstanceError")
        except AttributeError:
            pass

    def test_reason_field(self) -> None:
        signal = self._make_signal()
        assert signal.reason == "EMA 金叉"
