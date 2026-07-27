"""Trading Core — 应用服务层（M8）。

交易核心包：TradingEngine 组合四端口 + 支撑端口，形成 Signal -> RiskGate ->
OrderIntent -> Execution -> Position 闭环。所有新增类型属应用层（Domain Freeze G-1）。
依据 ADR-017。
"""

from xpr.use_cases.trading.config import TradingEngineConfig
from xpr.use_cases.trading.engine import TradingEngine
from xpr.use_cases.trading.events import (
    EngineStopped,
    OrderIntentCreated,
    OrderPlaced,
    OrderRejected,
    PositionClosed,
    PositionOpened,
    RiskGateRejected,
    SignalReceived,
)
from xpr.use_cases.trading.order_intent import OrderIntent
from xpr.use_cases.trading.position_tracker import PositionLifecycle, PositionTracker
from xpr.use_cases.trading.risk_gate import (
    CIRCUIT_BREAKER_CHECK_ID,
    RiskEvaluationContext,
    RiskGate,
)

__all__ = [
    "TradingEngine",
    "TradingEngineConfig",
    "OrderIntent",
    "RiskGate",
    "RiskEvaluationContext",
    "CIRCUIT_BREAKER_CHECK_ID",
    "PositionTracker",
    "PositionLifecycle",
    "SignalReceived",
    "OrderIntentCreated",
    "RiskGateRejected",
    "OrderPlaced",
    "OrderRejected",
    "PositionOpened",
    "PositionClosed",
    "EngineStopped",
]
