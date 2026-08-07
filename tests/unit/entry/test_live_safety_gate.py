"""M12.3.1 LIVE C3 安全门禁单测（ADR-022 P0-1）。

验证 ``_enforce_live_safety_gate``：LIVE + 最小内存占位适配器 → 拒绝；
PAPER/BACKTEST + 占位 → 放行；LIVE + 生产级 stub（非占位类）→ 放行
（证明门禁仅阻止占位实现，不会误伤真实生产适配器）。
"""

from __future__ import annotations

from decimal import Decimal
from uuid import UUID

import pytest

from xpr.adapters.notification.logging_notification import LoggingNotificationAdapter
from xpr.adapters.persistence.in_memory_event_store import InMemoryEventStoreAdapter
from xpr.adapters.persistence.in_memory_repository import InMemoryRepositoryAdapter
from xpr.adapters.risk.in_memory_risk_adapter import InMemoryRiskAdapter
from xpr.domain.order.entities import Order
from xpr.domain.risk.circuit_breaker import CircuitBreakerState
from xpr.domain.shared.environment import RuntimeMode
from xpr.domain.shared.events import DomainEvent
from xpr.domain.shared.types import Symbol, Timestamp
from xpr.entry.bootstrap import LiveSafetyGateError, _enforce_live_safety_gate
from xpr.ports.notification_port import NotificationLevel, NotificationPort
from xpr.ports.repository_port import EventStorePort, RepositoryPort
from xpr.ports.risk_port import RiskPort


def _placeholder_adapters() -> tuple[
    InMemoryRiskAdapter,
    RepositoryPort[Order],
    InMemoryEventStoreAdapter,
    LoggingNotificationAdapter,
]:
    return (
        InMemoryRiskAdapter(),
        InMemoryRepositoryAdapter[Order](),
        InMemoryEventStoreAdapter(),
        LoggingNotificationAdapter(),
    )


def test_live_with_placeholder_adapters_raises() -> None:
    risk, repo, store, note = _placeholder_adapters()
    with pytest.raises(LiveSafetyGateError):
        _enforce_live_safety_gate(RuntimeMode.LIVE, risk, repo, store, note)


def test_paper_with_placeholder_adapters_passes() -> None:
    risk, repo, store, note = _placeholder_adapters()
    _enforce_live_safety_gate(RuntimeMode.PAPER, risk, repo, store, note)


def test_backtest_with_placeholder_adapters_passes() -> None:
    risk, repo, store, note = _placeholder_adapters()
    _enforce_live_safety_gate(RuntimeMode.BACKTEST, risk, repo, store, note)


class _ProdRisk(RiskPort):
    """生产级风控适配器替身（非最小内存占位类）。"""

    async def get_risk_parameter(self, key: str) -> Decimal | None:
        return None

    async def set_risk_parameter(self, key: str, value: Decimal) -> None: ...

    async def get_circuit_breaker_state(self, symbol: Symbol | None = None) -> CircuitBreakerState:
        return CircuitBreakerState.NORMAL

    async def reset_circuit_breaker(self, symbol: Symbol | None = None) -> None: ...

    async def trigger_emergency_stop(self, reason: str) -> None: ...


class _ProdRepository(RepositoryPort[Order]):
    """生产级仓储适配器替身（非最小内存占位类）。"""

    async def save(self, entity: Order) -> None: ...

    async def get_by_id(self, entity_id: str) -> Order | None:
        return None

    async def delete(self, entity_id: str) -> None: ...


class _ProdEventStore(EventStorePort):
    """生产级事件存储适配器替身（非最小内存占位类）。"""

    async def append_event(self, event: DomainEvent) -> UUID:
        return UUID(int=0)

    async def get_events(
        self, aggregate_id: str, start: Timestamp | None = None, end: Timestamp | None = None
    ) -> list[DomainEvent]:
        return []

    async def get_events_by_type(self, event_type: str, limit: int = 100) -> list[DomainEvent]:
        return []


class _ProdNotification(NotificationPort):
    """生产级通知适配器替身（非最小内存占位类）。"""

    async def send_notification(
        self, title: str, message: str, level: NotificationLevel = NotificationLevel.INFO
    ) -> None: ...

    async def send_trade_notification(self, symbol: Symbol, action: str, details: str) -> None: ...

    async def send_risk_alert(self, alert_type: str, message: str) -> None: ...


def test_live_with_production_adapters_passes() -> None:
    # 生产级 stub（非最小内存占位类）→ 门禁放行，证明仅阻止占位实现。
    _enforce_live_safety_gate(
        RuntimeMode.LIVE,
        _ProdRisk(),
        _ProdRepository(),
        _ProdEventStore(),
        _ProdNotification(),
    )
