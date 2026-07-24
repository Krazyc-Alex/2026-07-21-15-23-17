"""熔断器状态机 — 风控熔断与紧急停止。

依据 ARCH-021（风控上下文）、PRD-049（熔断机制）、RISK-060~080。

状态转换：
    NORMAL → TRIPPED（触发条件满足时）
    TRIPPED → RECOVERING（冷却时间过后手动重置）
    RECOVERING → NORMAL（恢复后观察期通过）
    任何状态 → EMERGENCY_STOP（紧急停止）
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from xpr.domain.shared.types import Timestamp


class CircuitBreakerState(Enum):
    """熔断器状态。

    Attributes:
        NORMAL: 正常运行，风控检查通过。
        TRIPPED: 熔断触发，禁止开新仓，只允许平仓。
        RECOVERING: 恢复观察期，禁止开新仓，仅允许平仓与确认恢复。
        EMERGENCY_STOP: 紧急停止，所有仓位平仓，系统暂停。
    """

    NORMAL = "normal"
    TRIPPED = "tripped"
    RECOVERING = "recovering"
    EMERGENCY_STOP = "emergency_stop"

    @property
    def allows_trading(self) -> bool:
        """是否允许交易（开仓）。"""
        return self == CircuitBreakerState.NORMAL

    @property
    def allows_closing(self) -> bool:
        """是否允许平仓。"""
        return self in (
            CircuitBreakerState.NORMAL,
            CircuitBreakerState.TRIPPED,
            CircuitBreakerState.RECOVERING,
        )

    @property
    def is_emergency(self) -> bool:
        """是否为紧急状态。"""
        return self == CircuitBreakerState.EMERGENCY_STOP


@dataclass
class CircuitBreaker:
    """熔断器（可变实体）。

    管理风控熔断状态。当触发条件满足时切换到 TRIPPED 状态，
    禁止开新仓。冷却时间过后可手动重置到 RECOVERING 状态。

    紧急停止会立即切换到 EMERGENCY_STOP 状态，平仓所有持仓。

    Attributes:
        state: 当前状态。
        trip_reason: 触发原因（TRIPPED 时非空）。
        trip_timestamp: 触发时间戳。
        trip_count: 累计触发次数。
        cooldown_ms: 冷却时间（毫秒）。
    """

    state: CircuitBreakerState = CircuitBreakerState.NORMAL
    trip_reason: str = ""
    trip_timestamp: Timestamp = Timestamp(0)
    trip_count: int = 0
    cooldown_ms: int = 300_000  # 默认 5 分钟

    def trip(self, reason: str, timestamp: Timestamp) -> None:
        """触发熔断。

        切换（或保持）为 TRIPPED 状态。
        若当前为 EMERGENCY_STOP 则忽略（已为最高级）。
        若已处于 TRIPPED 再次触发，会重新计数并刷新 trip_timestamp
        （即重置冷却计时，而非幂等无操作）。

        Args:
            reason: 触发原因。
            timestamp: 触发时间戳。
        """
        if self.state == CircuitBreakerState.EMERGENCY_STOP:
            return  # 紧急停止状态不响应其他触发
        self.state = CircuitBreakerState.TRIPPED
        self.trip_reason = reason
        self.trip_timestamp = timestamp
        self.trip_count += 1

    def emergency_stop(self, reason: str, timestamp: Timestamp) -> None:
        """紧急停止。

        从任何状态切换到 EMERGENCY_STOP。
        触发后系统将平仓所有持仓并暂停。

        Args:
            reason: 紧急停止原因。
            timestamp: 触发时间戳。
        """
        self.state = CircuitBreakerState.EMERGENCY_STOP
        self.trip_reason = reason
        self.trip_timestamp = timestamp
        self.trip_count += 1

    def reset(self, timestamp: Timestamp) -> None:
        """重置熔断器到 RECOVERING 状态。

        仅在 TRIPPED 状态且冷却时间已过时允许重置。

        Args:
            timestamp: 重置时间戳。
        """
        if self.state != CircuitBreakerState.TRIPPED:
            return
        elapsed = timestamp - self.trip_timestamp
        if elapsed < self.cooldown_ms:
            return
        self.state = CircuitBreakerState.RECOVERING
        self.trip_reason = ""

    def confirm_recovered(self) -> None:
        """确认恢复正常。

        从 RECOVERING 状态切换到 NORMAL。
        """
        if self.state == CircuitBreakerState.RECOVERING:
            self.state = CircuitBreakerState.NORMAL

    @property
    def is_tripped(self) -> bool:
        """是否已熔断。"""
        return self.state == CircuitBreakerState.TRIPPED

    @property
    def is_normal(self) -> bool:
        """是否正常运行。"""
        return self.state == CircuitBreakerState.NORMAL
