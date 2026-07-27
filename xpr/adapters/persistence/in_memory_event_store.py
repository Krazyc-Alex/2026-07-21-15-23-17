"""内存事件存储适配器 — 最小实现（M8, C3）。

提供 EventStorePort 的受控 paper/dev 实现（进程内列表）。仅用于 paper/dev，
不得进入 LIVE money path。依据 ADR-017 + M8 契约 C3。
"""

from __future__ import annotations

from uuid import UUID, uuid4

from xpr.domain.shared.events import DomainEvent
from xpr.domain.shared.types import Timestamp
from xpr.ports.repository_port import EventStorePort

__all__ = ["InMemoryEventStoreAdapter"]


class InMemoryEventStoreAdapter(EventStorePort):
    """最小事件存储适配器（内存，无 IO）。"""

    def __init__(self) -> None:
        self._events: list[DomainEvent] = []

    async def append_event(self, event: DomainEvent) -> UUID:
        """追加事件到内存列表。"""
        self._events.append(event)
        return uuid4()

    async def get_events(
        self,
        aggregate_id: str,
        start: Timestamp | None = None,
        end: Timestamp | None = None,
    ) -> list[DomainEvent]:
        """按聚合 ID 查询事件（内存过滤）。"""
        return [e for e in self._events if e.aggregate_id == aggregate_id]

    async def get_events_by_type(
        self,
        event_type: str,
        limit: int = 100,
    ) -> list[DomainEvent]:
        """按事件类型查询（内存过滤，截断至 limit）。"""
        return [e for e in self._events if type(e).__name__ == event_type][:limit]
