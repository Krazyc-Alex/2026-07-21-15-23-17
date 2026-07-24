"""风控领域事件 — 熔断与风控触发事件。

依据 ARCH-013（领域事件驱动）、ARCH-021（风控上下文）。
所有事件继承 DomainEvent，自动获取 event_id 和 occurred_at（P0-004）。
"""

from __future__ import annotations

from dataclasses import dataclass

from xpr.domain.risk.circuit_breaker import CircuitBreakerState
from xpr.domain.risk.rules import RiskCheckResult, RiskCheckType
from xpr.domain.shared.events import DomainEvent


@dataclass(frozen=True)
class RiskCheckTriggered(DomainEvent):
    """风控检查触发事件。

    当某项风控检查未通过时触发。

    Attributes:
        check_id: 检查项 ID。
        check_type: 检查类型。
        reason: 失败原因。
        threshold: 检查阈值。
        actual: 实际值。
    """

    check_type: RiskCheckType
    check_id: str = ""
    reason: str = ""
    threshold: str = ""
    actual: str = ""

    @classmethod
    def from_result(cls, result: RiskCheckResult) -> RiskCheckTriggered:
        """从风控检查结果创建事件。

        Args:
            result: 风控检查结果。

        Returns:
            风控检查触发事件。
        """
        return cls(
            check_id=result.check_id,
            check_type=result.check_type,
            reason=result.reason,
            threshold=result.threshold,
            actual=result.actual,
        )


@dataclass(frozen=True)
class CircuitBreakerStateChanged(DomainEvent):
    """熔断器状态变更事件。

    熔断器状态发生转换时触发。

    Attributes:
        from_state: 转换前状态。
        to_state: 转换后状态。
        reason: 触发原因。
    """

    from_state: CircuitBreakerState = CircuitBreakerState.NORMAL
    to_state: CircuitBreakerState = CircuitBreakerState.NORMAL
    reason: str = ""


@dataclass(frozen=True)
class EmergencyStopTriggered(DomainEvent):
    """紧急停止触发事件。

    系统执行紧急停止时触发。这是最高优先级的风控事件。

    Attributes:
        reason: 紧急停止原因。
        positions_to_close: 需要平仓的持仓数量。
    """

    reason: str = ""
    positions_to_close: int = 0
