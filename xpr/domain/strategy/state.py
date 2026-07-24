"""策略状态机 — 管理策略生命周期状态。

依据 ARCH-022（策略上下文）、STRAT-040~060（策略状态机）。

状态转换图：
    WAIT_SIGNAL → POSITION_OPEN（信号触发开仓）
    POSITION_OPEN → MANAGING（进入持仓管理）
    MANAGING → POSITION_OPEN（加仓）
    MANAGING → CLOSING（触发平仓条件）
    CLOSING → WAIT_SIGNAL（平仓完成）
    任何状态 → WAIT_SIGNAL（重置）
"""

from __future__ import annotations

from enum import Enum
from typing import Protocol

from xpr.domain.strategy.exceptions import InvalidStrategyStateError


class _StrategyStateHolder(Protocol):
    """策略状态持有者协议（结构类型）。

    状态机 transition 仅需读写策略的 _state 属性。使用 Protocol 而非直接
    依赖 StrategyBase，以避免 state ↔ base 之间的循环导入（S-2）。
    """

    _state: StrategyState


class StrategyState(Enum):
    """策略状态。

    依据 STRAT-040：策略状态机 4 态。

    Attributes:
        WAIT_SIGNAL: 等待信号（空仓，监听行情）。
        POSITION_OPEN: 持仓中（刚开仓，尚未进入管理）。
        MANAGING: 持仓管理中（执行止损/止盈/移动止损）。
        CLOSING: 平仓中（已发出平仓指令，等待成交）。
    """

    WAIT_SIGNAL = "wait_signal"
    POSITION_OPEN = "position_open"
    MANAGING = "managing"
    CLOSING = "closing"

    @property
    def has_position(self) -> bool:
        """是否持有仓位。"""
        return self in (StrategyState.POSITION_OPEN, StrategyState.MANAGING, StrategyState.CLOSING)

    @property
    def is_active(self) -> bool:
        """是否为活跃状态（有仓位或正在平仓）。"""
        return self != StrategyState.WAIT_SIGNAL

    @property
    def allows_new_position(self) -> bool:
        """是否允许开新仓。"""
        return self == StrategyState.WAIT_SIGNAL


class StrategyStateMachine:
    """策略状态机。

    管理策略状态的合法转换。无状态（不持有策略引用），可安全共享。

    合法转换：
        WAIT_SIGNAL → POSITION_OPEN
        POSITION_OPEN → MANAGING
        MANAGING → POSITION_OPEN（加仓）
        MANAGING → CLOSING
        CLOSING → WAIT_SIGNAL
        任何状态 → WAIT_SIGNAL（重置）
    """

    _TRANSITIONS: dict[StrategyState, frozenset[StrategyState]] = {
        StrategyState.WAIT_SIGNAL: frozenset({StrategyState.POSITION_OPEN}),
        StrategyState.POSITION_OPEN: frozenset(
            {StrategyState.MANAGING, StrategyState.CLOSING, StrategyState.WAIT_SIGNAL}
        ),
        StrategyState.MANAGING: frozenset(
            {StrategyState.POSITION_OPEN, StrategyState.CLOSING, StrategyState.WAIT_SIGNAL}
        ),
        StrategyState.CLOSING: frozenset({StrategyState.WAIT_SIGNAL, StrategyState.POSITION_OPEN}),
    }

    def can_transition(self, from_state: StrategyState, to_state: StrategyState) -> bool:
        """检查状态转换是否合法。

        Args:
            from_state: 当前状态。
            to_state: 目标状态。

        Returns:
            True 如果转换合法。
        """
        allowed = self._TRANSITIONS.get(from_state, frozenset())
        return to_state in allowed

    def transition(self, strategy: _StrategyStateHolder, to_state: StrategyState) -> None:
        """执行状态转换。

        Args:
            strategy: 策略实体（需持有 _state 属性，满足 _StrategyStateHolder 协议）。
            to_state: 目标状态。

        Raises:
            InvalidStrategyStateError: 非法状态转换。
        """
        from_state = strategy._state
        if not self.can_transition(from_state, to_state):
            raise InvalidStrategyStateError(from_state.value, to_state.value)
        strategy._state = to_state

    def get_allowed_transitions(self, state: StrategyState) -> frozenset[StrategyState]:
        """获取当前状态的合法目标状态集合。"""
        return self._TRANSITIONS.get(state, frozenset())
