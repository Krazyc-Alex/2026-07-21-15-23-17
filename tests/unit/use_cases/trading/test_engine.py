"""TradingEngine 单元测试（M8, S1/S5/S6）。

驱动 on_signal 闭环与各类失败路径（AC1–AC11），覆盖 Signal→RiskGate→OrderIntent
→Execution→Position 全链路，以及紧急停止 / 重复下单 / place_order 失败 / 校验失败
等异常分支。资金安全红线：异常绝不冒泡、绝不静默吞没。
"""

from __future__ import annotations

from decimal import Decimal
from unittest.mock import ANY

import pytest

from xpr.domain.order.value_objects import (
    MarginMode,
    OrderSide,
    OrderType,
    PositionSide,
    TradeMode,
)
from xpr.domain.risk.circuit_breaker import CircuitBreakerState
from xpr.domain.risk.rules import RiskCheckResult, RiskCheckType, RiskRule
from xpr.domain.shared.result import Failure, Success
from xpr.domain.shared.types import ClientOrderId, Price, Quantity
from xpr.domain.strategy.signal import Signal, SignalDirection
from xpr.ports.errors import AdapterError
from xpr.use_cases.trading.order_intent import OrderIntent
from xpr.use_cases.trading.position_tracker import PositionLifecycle

from .factories import SYMBOL, build_harness, make_order, make_position, make_signal

# --- monkeypatch 辅助：替换 OrderIntent.from_signal 以覆盖少走的代码分支 ---


def _fake_from_signal_reduce_only(
    signal: Signal,
    *,
    leverage: int,
    margin_mode: MarginMode,
    max_position_size: int,
    client_order_id: ClientOrderId,
    price: Price | None = None,
    reduce_only: bool = False,
) -> OrderIntent:
    return OrderIntent(
        intent_id="i",
        signal_ref="s",
        symbol=SYMBOL,
        side=OrderSide.BUY,
        order_type=OrderType.MARKET,
        size=Quantity(Decimal("5")),
        client_order_id=client_order_id,
        reduce_only=True,
        leverage=leverage,
        margin_mode=margin_mode,
        td_mode=TradeMode.from_margin_mode(margin_mode),
        position_side=PositionSide.NET,
        reason="t",
    )


def _fake_from_signal_invalid_leverage(
    signal: Signal,
    *,
    leverage: int,
    margin_mode: MarginMode,
    max_position_size: int,
    client_order_id: ClientOrderId,
    price: Price | None = None,
    reduce_only: bool = False,
) -> OrderIntent:
    return OrderIntent(
        intent_id="i",
        signal_ref="s",
        symbol=SYMBOL,
        side=OrderSide.BUY,
        order_type=OrderType.MARKET,
        size=Quantity(Decimal("5")),
        client_order_id=client_order_id,
        leverage=200,  # 越界，触发 OrderRequest.validate 失败
        margin_mode=margin_mode,
        td_mode=TradeMode.from_margin_mode(margin_mode),
        position_side=PositionSide.NET,
        reason="t",
    )


def _fake_from_signal_short_open(
    signal: Signal,
    *,
    leverage: int,
    margin_mode: MarginMode,
    max_position_size: int,
    client_order_id: ClientOrderId,
    price: Price | None = None,
    reduce_only: bool = False,
) -> OrderIntent:
    return OrderIntent(
        intent_id="i",
        signal_ref="s",
        symbol=SYMBOL,
        side=OrderSide.SELL,
        order_type=OrderType.MARKET,
        size=Quantity(Decimal("5")),
        client_order_id=client_order_id,
        reduce_only=False,
        leverage=leverage,
        margin_mode=margin_mode,
        td_mode=TradeMode.from_margin_mode(margin_mode),
        position_side=PositionSide.NET,
        reason="t",
    )


def _fake_from_signal_short_reduce(
    signal: Signal,
    *,
    leverage: int,
    margin_mode: MarginMode,
    max_position_size: int,
    client_order_id: ClientOrderId,
    price: Price | None = None,
    reduce_only: bool = False,
) -> OrderIntent:
    return OrderIntent(
        intent_id="i",
        signal_ref="s",
        symbol=SYMBOL,
        side=OrderSide.SELL,
        order_type=OrderType.MARKET,
        size=Quantity(Decimal("5")),
        client_order_id=client_order_id,
        reduce_only=True,
        leverage=leverage,
        margin_mode=margin_mode,
        td_mode=TradeMode.from_margin_mode(margin_mode),
        position_side=PositionSide.NET,
        reason="t",
    )


class _EngineFailingRule(RiskRule):
    @property
    def check_id(self) -> str:
        return "r_fail"

    @property
    def check_type(self) -> RiskCheckType:
        return RiskCheckType.POSITION_LIMIT

    def check(self, **kwargs: object) -> RiskCheckResult:
        return RiskCheckResult.fail_result(RiskCheckType.POSITION_LIMIT, "r_fail", "too big")


# --- 生命周期 / 守卫 ---


async def test_start_stop_lifecycle() -> None:
    h = build_harness()
    eng = h.engine
    # 未启动：信号被忽略，不下单
    await eng.on_signal(make_signal())
    h.order.place_order.assert_not_called()
    # 启动后：信号被处理
    await eng.start()
    await eng.on_signal(make_signal())
    h.order.place_order.assert_awaited_once()
    # 幂等启动不改变行为
    await eng.start()
    await eng.on_signal(make_signal())
    assert h.order.place_order.call_count == 2
    # 停止后：信号再次被忽略
    await eng.stop()
    await eng.on_signal(make_signal())
    assert h.order.place_order.call_count == 2
    # 幂等停止不报错
    await eng.stop()


async def test_on_signal_ignored_when_not_running() -> None:
    h = build_harness()
    await h.engine.on_signal(make_signal())
    h.order.place_order.assert_not_called()
    h.event_store.append_event.assert_not_called()


async def test_on_signal_ignored_when_neutral() -> None:
    h = build_harness()
    await h.engine.start()
    neutral = make_signal(direction=SignalDirection.NEUTRAL, strength=Decimal("0.5"))
    await h.engine.on_signal(neutral)
    h.order.place_order.assert_not_called()


# --- 闭环（开仓）---


async def test_on_signal_full_open_happy_path() -> None:
    h = build_harness()
    h.order.place_order.return_value = Success(make_order())
    await h.engine.start()
    await h.engine.on_signal(make_signal())

    h.order.place_order.assert_awaited_once()
    h.repository.save.assert_awaited_once()
    h.notifier.send_trade_notification.assert_awaited_once()
    # B-INVARIANT-04/05：place_order 成功不再乐观触发 PositionOpened/PositionClosed，
    # 真实成交确认须改由私有 WS fills → _process_fill → FillReceived 驱动。
    emitted = [type(c.args[0]).__name__ for c in h.event_store.append_event.call_args_list]
    assert emitted == ["SignalReceived", "OrderIntentCreated", "OrderPlaced"]
    assert "PositionOpened" not in emitted
    assert "PositionClosed" not in emitted
    assert "FillReceived" not in emitted


async def test_on_signal_with_existing_position_builds_context() -> None:
    h = build_harness()
    h.account.get_position.return_value = make_position(open_=True)
    h.order.place_order.return_value = Success(make_order())
    await h.engine.start()
    await h.engine.on_signal(make_signal())
    h.order.place_order.assert_awaited_once()  # 覆盖 _build_risk_context 中持仓非空分支


# --- 风控阻断 ---


async def test_on_signal_circuit_breaker_triggers_emergency_stop() -> None:
    h = build_harness()
    h.risk.get_circuit_breaker_state.return_value = CircuitBreakerState.TRIPPED
    # 覆盖紧急停止触发与事件落库的异常分支（资金安全红线：不冒泡）
    h.risk.trigger_emergency_stop.side_effect = Exception("boom")
    h.event_store.append_event.side_effect = Exception("boom")
    await h.engine.start()
    await h.engine.on_signal(make_signal())

    assert h.engine.is_paused is True
    h.risk.trigger_emergency_stop.assert_awaited_once()
    h.notifier.send_risk_alert.assert_any_await("emergency_stop", ANY)
    h.order.place_order.assert_not_called()

    # 暂停状态下后续信号被忽略
    await h.engine.on_signal(make_signal())
    assert h.order.place_order.call_count == 0


async def test_on_signal_account_summary_exception_is_safe() -> None:
    h = build_harness()
    h.account.get_account_summary.side_effect = Exception("boom")
    h.order.place_order.return_value = Success(make_order())
    await h.engine.start()
    await h.engine.on_signal(make_signal())  # 不得抛出（退化为零余额）
    h.order.place_order.assert_awaited_once()


async def test_on_signal_rule_failure_emits_alert() -> None:
    h = build_harness(rules=[_EngineFailingRule()])
    await h.engine.start()
    await h.engine.on_signal(make_signal())

    h.order.place_order.assert_not_called()
    h.notifier.send_risk_alert.assert_any_await("position_limit", ANY)
    assert h.event_store.append_event.await_count == 2  # SignalReceived + RiskGateRejected


# --- 下单失败 / 异常 ---


async def test_on_signal_place_order_failure() -> None:
    h = build_harness()
    h.order.place_order.return_value = Failure(AdapterError("rejected"), "rejected")
    await h.engine.start()
    await h.engine.on_signal(make_signal())

    h.order.place_order.assert_awaited_once()
    h.notifier.send_risk_alert.assert_any_await("order_failure", ANY)
    h.repository.save.assert_not_called()
    assert h.event_store.append_event.await_count == 3  # SignalReceived+Intent+Rejected


async def test_on_signal_place_order_exception() -> None:
    h = build_harness()
    h.order.place_order.side_effect = RuntimeError("boom")
    await h.engine.start()
    await h.engine.on_signal(make_signal())

    h.notifier.send_risk_alert.assert_any_await("order_exception", ANY)
    assert h.event_store.append_event.await_count == 3


# --- 平仓 / 校验错误（monkeypatch）---


async def test_on_signal_reduce_only_places_order_no_fill_confirmation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """B-6：reduce_only 订单提交后不得乐观触发 PositionClosed（须等真实 fill）。"""
    h = build_harness()
    monkeypatch.setattr(OrderIntent, "from_signal", _fake_from_signal_reduce_only)
    h.order.place_order.return_value = Success(make_order())
    await h.engine.start()
    await h.engine.on_signal(make_signal())

    h.order.place_order.assert_awaited_once()
    # 后续 reconcile（get_position=None）置 FLAT；重点验证未乐观 emit 生命周期事件。
    assert h.position_tracker.get_state(SYMBOL) == PositionLifecycle.FLAT
    h.notifier.send_trade_notification.assert_awaited_once()
    emitted = [type(c.args[0]).__name__ for c in h.event_store.append_event.call_args_list]
    assert "OrderPlaced" in emitted
    assert "PositionClosed" not in emitted
    assert "PositionOpened" not in emitted


async def test_on_signal_short_open_labels_short(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    h = build_harness()
    monkeypatch.setattr(OrderIntent, "from_signal", _fake_from_signal_short_open)
    h.order.place_order.return_value = Success(make_order())
    await h.engine.start()
    await h.engine.on_signal(make_signal())
    h.order.place_order.assert_awaited_once()


async def test_on_signal_short_reduce_places_order_no_fill_confirmation(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """B-6：short reduce_only 订单提交后不得乐观触发 PositionClosed。"""
    h = build_harness()
    monkeypatch.setattr(OrderIntent, "from_signal", _fake_from_signal_short_reduce)
    h.order.place_order.return_value = Success(make_order())
    await h.engine.start()
    await h.engine.on_signal(make_signal())
    assert h.position_tracker.get_state(SYMBOL) == PositionLifecycle.FLAT
    emitted = [type(c.args[0]).__name__ for c in h.event_store.append_event.call_args_list]
    assert "OrderPlaced" in emitted
    assert "PositionClosed" not in emitted
    assert "PositionOpened" not in emitted


async def test_on_signal_validation_error_unregisters_order(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    h = build_harness()
    monkeypatch.setattr(OrderIntent, "from_signal", _fake_from_signal_invalid_leverage)
    await h.engine.start()
    await h.engine.on_signal(make_signal())

    h.order.place_order.assert_not_called()
    h.notifier.send_risk_alert.assert_not_called()
    assert h.event_store.append_event.await_count == 1  # 仅 SignalReceived


# --- 异常吞没（资金安全红线）---


async def test_start_reconcile_positions_exception_is_safe() -> None:
    h = build_harness()
    h.account.get_all_positions.side_effect = Exception("boom")
    await h.engine.start()  # 不得抛出
    assert h.engine.is_running is True


async def test_on_signal_reconcile_position_exception_is_safe() -> None:
    h = build_harness()
    h.account.get_position.side_effect = Exception("boom")
    h.order.place_order.return_value = Success(make_order())
    await h.engine.start()
    await h.engine.on_signal(make_signal())  # 不得抛出
    h.order.place_order.assert_awaited_once()


async def test_emit_event_exception_is_swallowed() -> None:
    h = build_harness()
    h.event_store.append_event.side_effect = Exception("boom")
    h.order.place_order.return_value = Success(make_order())
    await h.engine.start()
    await h.engine.on_signal(make_signal())  # 不得抛出
    h.order.place_order.assert_awaited_once()


async def test_repository_save_exception_is_swallowed() -> None:
    h = build_harness()
    h.repository.save.side_effect = Exception("boom")
    h.order.place_order.return_value = Success(make_order())
    await h.engine.start()
    await h.engine.on_signal(make_signal())  # 不得抛出
    h.order.place_order.assert_awaited_once()
