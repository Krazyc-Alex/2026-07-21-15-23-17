"""行情事件测试 — events.py（P0-008 验收）。

验证 MarketEvent 继承 DomainEvent、MarketEventType 枚举。
"""

from __future__ import annotations

from uuid import UUID

from xpr.domain.market.events import MarketEvent, MarketEventType
from xpr.domain.shared.events import DomainEvent
from xpr.domain.shared.types import Symbol, Timestamp


class TestMarketEventType:
    """MarketEventType 枚举测试。"""

    def test_candle_closed_value(self) -> None:
        assert MarketEventType.CANDLE_CLOSED.value == "candle_closed"

    def test_tick_updated_value(self) -> None:
        assert MarketEventType.TICK_UPDATED.value == "tick_updated"

    def test_orderbook_updated_value(self) -> None:
        assert MarketEventType.ORDERBOOK_UPDATED.value == "orderbook_updated"

    def test_funding_rate_updated_value(self) -> None:
        assert MarketEventType.FUNDING_RATE_UPDATED.value == "funding_rate_updated"

    def test_four_types_exist(self) -> None:
        assert len(list(MarketEventType)) == 4


class TestMarketEvent:
    """MarketEvent 事件测试（P0-008 验收）。"""

    def test_inherits_domain_event(self) -> None:
        event = MarketEvent()
        assert isinstance(event, DomainEvent)

    def test_auto_event_id(self) -> None:
        event = MarketEvent()
        assert isinstance(event.event_id, UUID)

    def test_auto_occurred_at(self) -> None:
        event = MarketEvent()
        assert event.occurred_at is not None

    def test_default_event_type(self) -> None:
        event = MarketEvent()
        assert event.event_type == MarketEventType.CANDLE_CLOSED

    def test_with_fields(self) -> None:
        event = MarketEvent(
            event_type=MarketEventType.TICK_UPDATED,
            symbol=Symbol("XRP-USDT-SWAP"),
            timestamp=Timestamp(1700000000000),
        )
        assert event.event_type == MarketEventType.TICK_UPDATED
        assert event.symbol == "XRP-USDT-SWAP"
        assert event.timestamp == 1700000000000

    def test_unique_event_ids(self) -> None:
        event1 = MarketEvent()
        event2 = MarketEvent()
        assert event1.event_id != event2.event_id

    def test_is_frozen(self) -> None:
        event = MarketEvent()
        try:
            event.event_type = MarketEventType.TICK_UPDATED  # type: ignore[misc]
            raise AssertionError("应抛出 FrozenInstanceError")
        except AttributeError:
            pass
