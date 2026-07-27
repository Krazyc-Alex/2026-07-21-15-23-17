"""RiskGate 单元测试（M8, S4）。

覆盖熔断优先 / 重复下单 / 规则链编排，以及 C1 返回类型 Result[None, RiskCheckResult]。
"""

from __future__ import annotations

from collections.abc import Sequence
from decimal import Decimal
from unittest.mock import AsyncMock

from xpr.domain.fund_safety.safety_context import FundSafetyContext
from xpr.domain.order.value_objects import MarginMode, OrderSide
from xpr.domain.risk.circuit_breaker import CircuitBreakerState
from xpr.domain.risk.rules import RiskCheckResult, RiskCheckType, RiskRule
from xpr.domain.shared.result import Failure, Success
from xpr.domain.shared.types import ClientOrderId, Quantity
from xpr.domain.strategy.signal import SignalDirection
from xpr.ports.risk_port import RiskPort
from xpr.use_cases.trading.order_intent import OrderIntent
from xpr.use_cases.trading.risk_gate import (
    CIRCUIT_BREAKER_CHECK_ID,
    RiskEvaluationContext,
    RiskGate,
)

from .factories import SYMBOL, make_signal


def _make_intent(client_order_id: str = "xpr-1") -> OrderIntent:
    return OrderIntent.from_signal(
        make_signal(direction=SignalDirection.LONG, strength=Decimal("0.5")),
        leverage=3,
        margin_mode=MarginMode.CROSS,
        max_position_size=10,
        client_order_id=ClientOrderId(client_order_id),
    )


def _make_ctx() -> RiskEvaluationContext:
    return RiskEvaluationContext(
        symbol=SYMBOL,
        side=OrderSide.BUY,
        size=Quantity(Decimal("5")),
        price=None,
        leverage=3,
        available_balance=Decimal("100"),
        current_position_size=Decimal("0"),
        unrealized_pnl=Decimal("0"),
        max_position_size=Decimal("10"),
        max_leverage=3,
    )


class _FailingRule(RiskRule):
    @property
    def check_id(self) -> str:
        return "r_fail"

    @property
    def check_type(self) -> RiskCheckType:
        return RiskCheckType.POSITION_LIMIT

    def check(self, **kwargs: object) -> RiskCheckResult:
        return RiskCheckResult.fail_result(RiskCheckType.POSITION_LIMIT, "r_fail", "too big")


class _PassingRule(RiskRule):
    @property
    def check_id(self) -> str:
        return "r_pass"

    @property
    def check_type(self) -> RiskCheckType:
        return RiskCheckType.BALANCE_CHECK

    def check(self, **kwargs: object) -> RiskCheckResult:
        return RiskCheckResult.pass_result(RiskCheckType.BALANCE_CHECK, "r_pass")


def _make_gate(rules: Sequence[RiskRule] | None = None) -> RiskGate:
    risk = AsyncMock(spec=RiskPort)
    return RiskGate(risk=risk, fund_safety=FundSafetyContext(), rules=rules or [])


async def test_evaluate_passes_when_normal_and_empty_rules() -> None:
    gate = _make_gate()
    result = await gate.evaluate(_make_intent(), _make_ctx())
    assert isinstance(result, Success)
    assert result.value is None


async def test_evaluate_blocks_on_circuit_breaker() -> None:
    risk = AsyncMock(spec=RiskPort)
    gate = RiskGate(risk=risk, fund_safety=FundSafetyContext(), rules=[])
    risk.get_circuit_breaker_state.return_value = CircuitBreakerState.TRIPPED
    result = await gate.evaluate(_make_intent(), _make_ctx())
    assert isinstance(result, Failure)
    assert result.error.check_id == CIRCUIT_BREAKER_CHECK_ID
    assert result.error.check_type == RiskCheckType.STRATEGY_STATE


async def test_evaluate_blocks_on_duplicate_order() -> None:
    gate = _make_gate()
    intent = _make_intent(client_order_id="dup-1")
    first = await gate.evaluate(intent, _make_ctx())
    assert isinstance(first, Success)
    second = await gate.evaluate(intent, _make_ctx())
    assert isinstance(second, Failure)
    assert second.error.check_id == "duplicate_order"


async def test_evaluate_blocks_on_rule_failure() -> None:
    gate = _make_gate(rules=[_FailingRule()])
    result = await gate.evaluate(_make_intent(), _make_ctx())
    assert isinstance(result, Failure)
    assert result.error.check_id == "r_fail"
    assert result.error.reason == "too big"


async def test_evaluate_rule_pass_then_success() -> None:
    gate = _make_gate(rules=[_PassingRule()])
    result = await gate.evaluate(_make_intent(), _make_ctx())
    assert isinstance(result, Success)


def test_as_kwargs_returns_all_keys() -> None:
    ctx = _make_ctx()
    keys = set(ctx.as_kwargs().keys())
    assert keys == {
        "symbol",
        "side",
        "size",
        "price",
        "leverage",
        "available_balance",
        "current_position_size",
        "unrealized_pnl",
        "max_position_size",
        "max_leverage",
    }
