"""M8 交易核心单元测试工厂（共享构造器）。

提供 Signal / Order / Position / AccountSummary 的合成构造器，及
``EngineHarness``（暴露引擎与其端口 mock），供交易核心各组件单元测试复用。
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass
from decimal import Decimal
from unittest.mock import AsyncMock, MagicMock

from xpr.domain.account.balance import AccountSummary, Balance
from xpr.domain.account.position import Position
from xpr.domain.fund_safety.safety_context import FundSafetyContext
from xpr.domain.order.entities import Order
from xpr.domain.order.value_objects import MarginMode, OrderSide, OrderType, PositionSide
from xpr.domain.risk.rules import RiskRule
from xpr.domain.shared.types import ClientOrderId, Interval, Price, Quantity, Symbol, Timestamp
from xpr.domain.strategy.signal import Signal, SignalDirection
from xpr.ports.account_port import AccountPort
from xpr.ports.market_data_port import MarketDataPort
from xpr.ports.notification_port import NotificationPort
from xpr.ports.order_port import OrderPort
from xpr.ports.repository_port import EventStorePort, RepositoryPort
from xpr.ports.risk_port import RiskPort
from xpr.use_cases.trading.config import TradingEngineConfig
from xpr.use_cases.trading.engine import TradingEngine
from xpr.use_cases.trading.position_tracker import PositionTracker
from xpr.use_cases.trading.risk_gate import RiskGate

SYMBOL = Symbol("XRP-USDT-SWAP")


@dataclass
class EngineHarness:
    """引擎及端口 mock 容器，便于测试中驱动 on_signal 与断言端口调用。"""

    engine: TradingEngine
    order: AsyncMock
    market: MagicMock
    account: AsyncMock
    risk: AsyncMock
    repository: AsyncMock
    notifier: AsyncMock
    event_store: AsyncMock
    fund_safety: FundSafetyContext
    risk_gate: RiskGate
    position_tracker: PositionTracker


def build_harness(rules: Sequence[RiskRule] | None = None) -> EngineHarness:
    """构造 TradingEngine，端口用 mock，支撑组件用真实最小实现。

    Args:
        rules: 风控门规则链（默认空）。

    Returns:
        含引擎与全部端口 mock 的容器。
    """
    order = AsyncMock(spec=OrderPort)
    market = MagicMock(spec=MarketDataPort)
    account = AsyncMock(spec=AccountPort)
    risk = AsyncMock(spec=RiskPort)
    repository = AsyncMock(spec=RepositoryPort)
    notifier = AsyncMock(spec=NotificationPort)
    event_store = AsyncMock(spec=EventStorePort)

    account.get_account_summary.return_value = make_account_summary()
    account.get_position.return_value = None
    account.get_all_positions.return_value = []

    fund_safety = FundSafetyContext()
    config = TradingEngineConfig(leverage=3, margin_mode=MarginMode.CROSS, max_position_size=10)
    risk_gate = RiskGate(risk=risk, fund_safety=fund_safety, rules=rules or [])
    position_tracker = PositionTracker()
    engine = TradingEngine(
        order=order,
        market=market,
        account=account,
        risk=risk,
        repository=repository,
        notifier=notifier,
        event_store=event_store,
        fund_safety=fund_safety,
        config=config,
        risk_gate=risk_gate,
        position_tracker=position_tracker,
    )
    return EngineHarness(
        engine=engine,
        order=order,
        market=market,
        account=account,
        risk=risk,
        repository=repository,
        notifier=notifier,
        event_store=event_store,
        fund_safety=fund_safety,
        risk_gate=risk_gate,
        position_tracker=position_tracker,
    )


def make_signal(
    direction: SignalDirection = SignalDirection.LONG,
    strength: Decimal = Decimal("0.5"),
) -> Signal:
    """构造合成交易信号。"""
    return Signal(
        symbol=SYMBOL,
        direction=direction,
        strength=strength,
        interval=Interval("15m"),
        close_price=Price(Decimal("0.5")),
        timestamp=Timestamp(1700000000000),
        reason="test",
    )


def make_order(client_order_id: str = "xpr-1") -> Order:
    """构造合成 Order 实体（place_order 成功返回）。"""
    return Order(
        client_order_id=ClientOrderId(client_order_id),
        symbol=SYMBOL,
        side=OrderSide.BUY,
        order_type=OrderType.MARKET,
        size=Quantity(Decimal("5")),
        price=None,
    )


def make_position(symbol: Symbol = SYMBOL, open_: bool = True) -> Position:
    """构造合成 Position（open_=True 表示有持仓）。"""
    if open_:
        return Position(
            symbol=symbol,
            side=PositionSide.LONG,
            size=Quantity(Decimal("1")),
            entry_price=Price(Decimal("0.5")),
            margin=Decimal("0.1"),
            leverage=3,
        )
    return Position(
        symbol=symbol,
        side=PositionSide.NONE,
        size=Quantity(Decimal("0")),
        entry_price=Price(Decimal("0.5")),
        margin=Decimal("0"),
        leverage=3,
    )


def make_account_summary(available: Decimal = Decimal("100")) -> AccountSummary:
    """构造合成 AccountSummary（账户端口默认返回）。"""
    return AccountSummary(
        balance=Balance(
            currency="USDT",
            total=available,
            available=available,
            frozen=Decimal("0"),
        ),
        positions=[],
    )
