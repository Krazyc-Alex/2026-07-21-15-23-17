"""策略基类测试 — base.py（P0-008 验收）。

验证 StrategyBase 抽象基类、on_market_event 方法存在。
"""

from __future__ import annotations

from decimal import Decimal

import pytest

from xpr.domain.market.candle import Candle
from xpr.domain.market.events import MarketEvent, MarketEventType
from xpr.domain.order.value_objects import OrderRequest, OrderSide, OrderType
from xpr.domain.shared.types import Quantity, Symbol, Timestamp
from xpr.domain.strategy.base import StrategyBase
from xpr.domain.strategy.signal import Signal
from xpr.domain.strategy.state import StrategyState


class TestStrategyBaseABC:
    """StrategyBase 抽象基类测试。"""

    def test_cannot_instantiate_directly(self) -> None:
        with pytest.raises(TypeError):
            StrategyBase("test")  # type: ignore[abstract]

    def test_concrete_implementation(self) -> None:
        class TestStrategy(StrategyBase):
            async def on_signal(self, signal: Signal) -> OrderRequest | None:
                return None

            async def on_tick(self, candle: Candle) -> OrderRequest | None:
                return None

        strategy = TestStrategy("test-strategy")
        assert strategy.name == "test-strategy"
        assert strategy.state == StrategyState.WAIT_SIGNAL


class TestStrategyBaseOnMarketEvent:
    """on_market_event 方法测试（P0-008 验收）。"""

    def test_on_market_event_exists(self) -> None:
        # P0-008: StrategyBase 必须有 on_market_event 方法
        assert hasattr(StrategyBase, "on_market_event")

    @pytest.mark.asyncio
    async def test_on_market_event_default_returns_none(self) -> None:
        class TestStrategy(StrategyBase):
            async def on_signal(self, signal: Signal) -> OrderRequest | None:
                return None

            async def on_tick(self, candle: Candle) -> OrderRequest | None:
                return None

        strategy = TestStrategy("test")
        event = MarketEvent(
            event_type=MarketEventType.CANDLE_CLOSED,
            symbol=Symbol("XRP-USDT-SWAP"),
            timestamp=Timestamp(1700000000000),
        )
        result = await strategy.on_market_event(event)
        assert result is None

    @pytest.mark.asyncio
    async def test_on_market_event_can_be_overridden(self) -> None:
        class TestStrategy(StrategyBase):
            async def on_signal(self, signal: Signal) -> OrderRequest | None:
                return None

            async def on_tick(self, candle: Candle) -> OrderRequest | None:
                return None

            async def on_market_event(self, event: MarketEvent) -> OrderRequest | None:
                return OrderRequest(
                    symbol=Symbol("XRP-USDT-SWAP"),
                    side=OrderSide.BUY,
                    order_type=OrderType.MARKET,
                    size=Quantity(Decimal("1")),
                )

        strategy = TestStrategy("test")
        event = MarketEvent()
        result = await strategy.on_market_event(event)
        assert result is not None
        assert result.side == OrderSide.BUY
