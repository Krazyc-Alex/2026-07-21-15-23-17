"""领域事件测试 — events.py（P0-004 验收）。

验证 DomainEvent UUID 自动生成、时间戳自动填充、不可变性。
"""

from __future__ import annotations

from datetime import UTC, datetime
from uuid import UUID

from xpr.domain.shared.events import DomainEvent


class TestDomainEventUUID:
    """DomainEvent UUID 自动生成测试（P0-004 验收）。"""

    def test_event_id_auto_generated(self) -> None:
        # Arrange & Act
        event = DomainEvent()

        # Assert
        assert event.event_id is not None
        assert isinstance(event.event_id, UUID)

    def test_event_id_unique(self) -> None:
        # Arrange & Act
        event1 = DomainEvent()
        event2 = DomainEvent()

        # Assert
        assert event1.event_id != event2.event_id

    def test_event_id_no_manual_required(self) -> None:
        # P0-004 验收：创建事件无需手动 event_id
        # Arrange & Act
        event = DomainEvent(aggregate_id="order-123")

        # Assert
        assert event.event_id is not None
        assert event.aggregate_id == "order-123"


class TestDomainEventTimestamp:
    """DomainEvent 时间戳测试。"""

    def test_occurred_at_auto_generated(self) -> None:
        # Arrange
        before = datetime.now(UTC)

        # Act
        event = DomainEvent()

        # Assert
        after = datetime.now(UTC)
        assert before <= event.occurred_at <= after

    def test_occurred_at_is_utc(self) -> None:
        # Arrange & Act
        event = DomainEvent()

        # Assert
        assert event.occurred_at.tzinfo is not None
        assert event.occurred_at.utcoffset() is not None


class TestDomainEventImmutability:
    """DomainEvent 不可变性测试。"""

    def test_event_is_frozen(self) -> None:
        # Arrange
        event = DomainEvent(aggregate_id="test")

        # Act & Assert
        try:
            event.aggregate_id = "modified"  # type: ignore[misc]
            raise AssertionError("应抛出 FrozenInstanceError")
        except AttributeError:
            pass

    def test_event_context_default_empty(self) -> None:
        # Arrange & Act
        event = DomainEvent()

        # Assert
        assert event.context == {}

    def test_event_with_context(self) -> None:
        # Arrange & Act
        event = DomainEvent(context={"user": "trader", "ip": "127.0.0.1"})

        # Assert
        assert event.context["user"] == "trader"
        assert event.context["ip"] == "127.0.0.1"

    def test_event_aggregate_id_default_empty(self) -> None:
        # Arrange & Act
        event = DomainEvent()

        # Assert
        assert event.aggregate_id == ""
