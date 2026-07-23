"""订单状态机测试 — state_machine.py。

验证合法/非法状态转换、终态集合。
"""

from __future__ import annotations

import pytest

from xpr.domain.order.exceptions import OrderStateTransitionError
from xpr.domain.order.state_machine import OrderStateMachine
from xpr.domain.order.value_objects import OrderStatus


class TestOrderStateMachineTransitions:
    """状态转换合法性测试。"""

    def setup_method(self) -> None:
        self.machine = OrderStateMachine()

    def test_pending_to_submitted_allowed(self) -> None:
        assert self.machine.can_transition(OrderStatus.PENDING, OrderStatus.SUBMITTED) is True

    def test_pending_to_rejected_allowed(self) -> None:
        assert self.machine.can_transition(OrderStatus.PENDING, OrderStatus.REJECTED) is True

    def test_pending_to_filled_not_allowed(self) -> None:
        assert self.machine.can_transition(OrderStatus.PENDING, OrderStatus.FILLED) is False

    def test_submitted_to_partially_filled_allowed(self) -> None:
        assert (
            self.machine.can_transition(OrderStatus.SUBMITTED, OrderStatus.PARTIALLY_FILLED) is True
        )

    def test_submitted_to_filled_allowed(self) -> None:
        assert self.machine.can_transition(OrderStatus.SUBMITTED, OrderStatus.FILLED) is True

    def test_submitted_to_cancelled_allowed(self) -> None:
        assert self.machine.can_transition(OrderStatus.SUBMITTED, OrderStatus.CANCELLED) is True

    def test_partially_filled_to_partially_filled_allowed(self) -> None:
        assert (
            self.machine.can_transition(OrderStatus.PARTIALLY_FILLED, OrderStatus.PARTIALLY_FILLED)
            is True
        )

    def test_partially_filled_to_filled_allowed(self) -> None:
        assert self.machine.can_transition(OrderStatus.PARTIALLY_FILLED, OrderStatus.FILLED) is True

    def test_filled_to_anything_not_allowed(self) -> None:
        for target in OrderStatus:
            if target != OrderStatus.FILLED:
                assert self.machine.can_transition(OrderStatus.FILLED, target) is False

    def test_cancelled_to_anything_not_allowed(self) -> None:
        for target in OrderStatus:
            if target != OrderStatus.CANCELLED:
                assert self.machine.can_transition(OrderStatus.CANCELLED, target) is False


class TestOrderStateMachineTransition:
    """transition 方法测试。"""

    def setup_method(self) -> None:
        self.machine = OrderStateMachine()

    def test_transition_success(self) -> None:
        # Arrange
        class FakeOrder:
            status = OrderStatus.PENDING

        order = FakeOrder()

        # Act
        self.machine.transition(order, OrderStatus.SUBMITTED)

        # Assert
        assert order.status == OrderStatus.SUBMITTED

    def test_transition_invalid_raises(self) -> None:
        # Arrange
        class FakeOrder:
            status = OrderStatus.FILLED

        order = FakeOrder()

        # Act & Assert
        with pytest.raises(OrderStateTransitionError):
            self.machine.transition(order, OrderStatus.SUBMITTED)


class TestOrderStateMachineTerminalStates:
    """终态集合测试。"""

    def test_terminal_states_contains_four(self) -> None:
        machine = OrderStateMachine()
        assert len(machine.terminal_states) == 4

    def test_terminal_states_contains_filled(self) -> None:
        machine = OrderStateMachine()
        assert OrderStatus.FILLED in machine.terminal_states

    def test_terminal_states_contains_cancelled(self) -> None:
        machine = OrderStateMachine()
        assert OrderStatus.CANCELLED in machine.terminal_states

    def test_terminal_states_contains_rejected(self) -> None:
        machine = OrderStateMachine()
        assert OrderStatus.REJECTED in machine.terminal_states

    def test_terminal_states_contains_expired(self) -> None:
        machine = OrderStateMachine()
        assert OrderStatus.EXPIRED in machine.terminal_states


class TestOrderStateMachineGetAllowed:
    """get_allowed_transitions 方法测试。"""

    def test_pending_allowed_set(self) -> None:
        machine = OrderStateMachine()
        allowed = machine.get_allowed_transitions(OrderStatus.PENDING)
        assert OrderStatus.SUBMITTED in allowed
        assert OrderStatus.REJECTED in allowed

    def test_filled_allowed_empty(self) -> None:
        machine = OrderStateMachine()
        allowed = machine.get_allowed_transitions(OrderStatus.FILLED)
        assert len(allowed) == 0
