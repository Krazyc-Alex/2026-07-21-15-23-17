"""策略状态机测试 — state.py。

验证 StrategyState 枚举、StrategyStateMachine 转换。
"""

from __future__ import annotations

import pytest

from xpr.domain.strategy.exceptions import InvalidStrategyStateError
from xpr.domain.strategy.state import StrategyState, StrategyStateMachine


class TestStrategyState:
    """StrategyState 枚举测试。"""

    def test_four_states_exist(self) -> None:
        assert len(list(StrategyState)) == 4

    def test_wait_signal_not_active(self) -> None:
        assert StrategyState.WAIT_SIGNAL.is_active is False

    def test_position_open_is_active(self) -> None:
        assert StrategyState.POSITION_OPEN.is_active is True

    def test_wait_signal_allows_new_position(self) -> None:
        assert StrategyState.WAIT_SIGNAL.allows_new_position is True

    def test_managing_not_allows_new_position(self) -> None:
        assert StrategyState.MANAGING.allows_new_position is False

    def test_wait_signal_no_position(self) -> None:
        assert StrategyState.WAIT_SIGNAL.has_position is False

    def test_position_open_has_position(self) -> None:
        assert StrategyState.POSITION_OPEN.has_position is True

    def test_closing_has_position(self) -> None:
        assert StrategyState.CLOSING.has_position is True


class TestStrategyStateMachine:
    """StrategyStateMachine 测试。"""

    def test_wait_to_position_open_allowed(self) -> None:
        sm = StrategyStateMachine()
        assert sm.can_transition(StrategyState.WAIT_SIGNAL, StrategyState.POSITION_OPEN) is True

    def test_wait_to_managing_not_allowed(self) -> None:
        sm = StrategyStateMachine()
        assert sm.can_transition(StrategyState.WAIT_SIGNAL, StrategyState.MANAGING) is False

    def test_position_open_to_managing_allowed(self) -> None:
        sm = StrategyStateMachine()
        assert sm.can_transition(StrategyState.POSITION_OPEN, StrategyState.MANAGING) is True

    def test_managing_to_closing_allowed(self) -> None:
        sm = StrategyStateMachine()
        assert sm.can_transition(StrategyState.MANAGING, StrategyState.CLOSING) is True

    def test_closing_to_wait_signal_allowed(self) -> None:
        sm = StrategyStateMachine()
        assert sm.can_transition(StrategyState.CLOSING, StrategyState.WAIT_SIGNAL) is True

    def test_any_to_wait_signal_allowed(self) -> None:
        sm = StrategyStateMachine()
        assert sm.can_transition(StrategyState.POSITION_OPEN, StrategyState.WAIT_SIGNAL) is True
        assert sm.can_transition(StrategyState.MANAGING, StrategyState.WAIT_SIGNAL) is True

    def test_transition_success(self) -> None:
        sm = StrategyStateMachine()

        class FakeStrategy:
            _state = StrategyState.WAIT_SIGNAL

        strategy = FakeStrategy()
        sm.transition(strategy, StrategyState.POSITION_OPEN)
        assert strategy._state == StrategyState.POSITION_OPEN

    def test_transition_invalid_raises(self) -> None:
        sm = StrategyStateMachine()

        class FakeStrategy:
            _state = StrategyState.WAIT_SIGNAL

        strategy = FakeStrategy()
        with pytest.raises(InvalidStrategyStateError):
            sm.transition(strategy, StrategyState.MANAGING)

    def test_get_allowed_transitions(self) -> None:
        sm = StrategyStateMachine()
        allowed = sm.get_allowed_transitions(StrategyState.WAIT_SIGNAL)
        assert StrategyState.POSITION_OPEN in allowed
