"""风控事件测试 — events.py。

验证风控领域事件继承 DomainEvent。
"""

from __future__ import annotations

from uuid import UUID

from xpr.domain.risk.events import (
    CircuitBreakerStateChanged,
    EmergencyStopTriggered,
    RiskCheckTriggered,
)
from xpr.domain.risk.rules import RiskCheckType
from xpr.domain.shared.events import DomainEvent


class TestRiskCheckTriggered:
    """RiskCheckTriggered 事件测试。"""

    def test_inherits_domain_event(self) -> None:
        event = RiskCheckTriggered(check_type=RiskCheckType.BALANCE_CHECK)
        assert isinstance(event, DomainEvent)

    def test_auto_event_id(self) -> None:
        event = RiskCheckTriggered(check_type=RiskCheckType.BALANCE_CHECK)
        assert isinstance(event.event_id, UUID)


class TestCircuitBreakerStateChanged:
    """CircuitBreakerStateChanged 事件测试。"""

    def test_inherits_domain_event(self) -> None:
        event = CircuitBreakerStateChanged()
        assert isinstance(event, DomainEvent)

    def test_auto_event_id(self) -> None:
        event = CircuitBreakerStateChanged()
        assert isinstance(event.event_id, UUID)


class TestEmergencyStopTriggered:
    """EmergencyStopTriggered 事件测试。"""

    def test_inherits_domain_event(self) -> None:
        event = EmergencyStopTriggered()
        assert isinstance(event, DomainEvent)

    def test_auto_event_id(self) -> None:
        event = EmergencyStopTriggered()
        assert isinstance(event.event_id, UUID)
