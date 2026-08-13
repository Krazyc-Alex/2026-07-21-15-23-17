"""交易引擎 — 应用服务核心（M8, S1/S5/S6）。

TradingEngine 组合 Order/MarketData/Account/Risk 四端口 + Repository/Notification/EventStore
支撑端口，形成 Signal -> RiskGate -> OrderIntent -> Execution -> Position 闭环。
不拥有策略/信号生成/行情源/风控规则定义（属 domain 或 M9，依据 ADR-017）。
依据 Domain Freeze G-1：本文件属应用层，不改动 domain。
"""

from __future__ import annotations

import asyncio
import logging
from decimal import Decimal
from uuid import uuid4

from xpr.domain.account.position import Position
from xpr.domain.fund_safety.safety_context import FundSafetyContext
from xpr.domain.order.entities import Fill, Order
from xpr.domain.order.exceptions import InvalidOrderRequestError
from xpr.domain.order.value_objects import OrderRequest
from xpr.domain.risk.events import EmergencyStopTriggered
from xpr.domain.shared.events import DomainEvent
from xpr.domain.shared.result import Failure
from xpr.domain.shared.types import ClientOrderId, Symbol
from xpr.domain.strategy.signal import Signal
from xpr.ports.account_port import AccountPort
from xpr.ports.market_data_port import MarketDataPort
from xpr.ports.notification_port import NotificationPort
from xpr.ports.order_port import OrderPort
from xpr.ports.repository_port import EventStorePort, RepositoryPort
from xpr.ports.risk_port import RiskPort
from xpr.use_cases.trading.config import TradingEngineConfig
from xpr.use_cases.trading.events import (
    EngineStopped,
    FillReceived,
    OrderIntentCreated,
    OrderPlaced,
    OrderRejected,
    PositionClosed,
    PositionOpened,
    PositionUpdated,
    RiskGateRejected,
    SignalReceived,
)
from xpr.use_cases.trading.order_intent import OrderIntent
from xpr.use_cases.trading.position_tracker import (
    PositionTracker,
    PositionTransitionKind,
)
from xpr.use_cases.trading.risk_gate import (
    CIRCUIT_BREAKER_CHECK_ID,
    RiskEvaluationContext,
    RiskGate,
)

_logger = logging.getLogger(__name__)


class TradingEngine:
    """交易核心引擎（应用服务）。

    闭环：``on_signal`` -> 构建 OrderIntent -> RiskGate 评估 -> 物化 OrderRequest
    -> OrderPort.place_order -> PositionTracker 更新 -> 事件流 + 通知。
    所有失败路径均带类型化日志并经 NotificationPort 告警，绝不静默吞异常（AI-050）。
    """

    def __init__(
        self,
        *,
        order: OrderPort,
        market: MarketDataPort,
        account: AccountPort,
        risk: RiskPort,
        repository: RepositoryPort[Order],
        notifier: NotificationPort,
        event_store: EventStorePort,
        fund_safety: FundSafetyContext,
        config: TradingEngineConfig,
        risk_gate: RiskGate,
        position_tracker: PositionTracker,
    ) -> None:
        """初始化交易引擎。

        Args:
            order: 订单端口。
            market: 行情端口（M8 引擎不订阅行情，策略属 M9）。
            account: 账户端口（持仓真相源）。
            risk: 风控端口（熔断状态 / 参数）。
            repository: 仓储端口（订单审计持久化）。
            notifier: 通知端口（交易/风控告警）。
            event_store: 事件存储端口（审计溯源）。
            fund_safety: 资金安全上下文（重复下单/频率，贯穿交易生命周期）。
            config: 系统配置（trading/risk 参数）。
            risk_gate: 风控门（已组合 RiskPort + FundSafetyContext + 规则链）。
            position_tracker: 持仓跟踪器（应用层投影，C2）。
        """
        self._order = order
        self._market = market
        self._account = account
        self._risk = risk
        self._repository = repository
        self._notifier = notifier
        self._event_store = event_store
        self._fund_safety = fund_safety
        self._config = config
        self._risk_gate = risk_gate
        self._position_tracker = position_tracker
        self._running = False
        self._paused = False

    @property
    def is_running(self) -> bool:
        """引擎是否已启动。"""
        return self._running

    @property
    def is_paused(self) -> bool:
        """引擎是否因熔断/紧急停止暂停。"""
        return self._paused

    async def start(self) -> None:
        """启动引擎：置运行标志并异步对账持仓投影。

        对账（AccountPort 私有接口）改为后台任务，启动不阻塞、不在启动阶段
        发起任何网络请求（M7 约束）；引擎立即进入 running 态以接收信号，
        持仓投影在连接可用后异步补齐（per-signal 对账同样兜底，依据 ADR-017）。
        """
        if self._running:
            return
        self._running = True
        self._paused = False
        asyncio.create_task(self._reconcile_positions())

    async def stop(self) -> None:
        """停止引擎：置非运行标志并落 EngineStopped 事件。"""
        if not self._running:
            return
        self._running = False
        await self._emit_event(EngineStopped(reason="engine_stopped"))

    async def on_signal(self, signal: Signal) -> None:
        """唯一信号入口（in-process，由 M9 策略或测试调用）。

        Args:
            signal: 交易信号（须 is_actionable 才会处理）。
        """
        if not self._running:
            _logger.warning("TradingEngine 未启动，忽略信号", extra={"symbol": str(signal.symbol)})
            return
        if self._paused:
            _logger.warning(
                "TradingEngine 已暂停（熔断/紧急停止），忽略信号",
                extra={"symbol": str(signal.symbol)},
            )
            return
        if not signal.is_actionable:
            _logger.info("收到中性信号，忽略", extra={"symbol": str(signal.symbol)})
            return

        await self._emit_event(
            SignalReceived(
                signal_ref=f"{signal.symbol}:{signal.interval}:{signal.timestamp}",
                symbol=signal.symbol,
                direction=signal.direction.value,
            )
        )

        client_order_id = ClientOrderId(f"xpr-{uuid4()}")
        intent = OrderIntent.from_signal(
            signal,
            leverage=self._config.leverage,
            margin_mode=self._config.margin_mode,
            max_position_size=self._config.max_position_size,
            client_order_id=client_order_id,
        )

        ctx = await self._build_risk_context(intent)
        gate_result = await self._risk_gate.evaluate(intent, ctx)
        if isinstance(gate_result, Failure):
            rc = gate_result.error
            await self._emit_event(
                RiskGateRejected(
                    intent_id=intent.intent_id, reason=rc.reason, check_type=rc.check_type.value
                )
            )
            if rc.check_id == CIRCUIT_BREAKER_CHECK_ID:
                await self._handle_emergency_stop(rc.reason)
            else:
                await self._notifier.send_risk_alert(rc.check_type.value, rc.reason)
            return

        request = self._materialize(intent)
        try:
            request.validate()
        except InvalidOrderRequestError as exc:
            _logger.error(
                "OrderRequest 校验失败，不下单",
                extra={"symbol": str(intent.symbol), "error": str(exc)},
            )
            self._fund_safety.unregister_order(intent.client_order_id)
            return

        await self._emit_event(
            OrderIntentCreated(
                intent_id=intent.intent_id,
                symbol=intent.symbol,
                side=intent.side.value,
                size=str(intent.size),
            )
        )

        try:
            order_result = await self._order.place_order(request)
        except Exception as exc:  # 端口异常（fund-safety 红线：不冒泡、不静默）
            _logger.error(
                "place_order 抛出异常", extra={"symbol": str(intent.symbol), "error": str(exc)}
            )
            await self._notifier.send_risk_alert("order_exception", f"place_order 异常: {exc}")
            await self._emit_event(
                OrderRejected(
                    client_order_id=intent.client_order_id,
                    symbol=intent.symbol,
                    reason=f"exception:{exc}",
                )
            )
            self._fund_safety.unregister_order(intent.client_order_id)
            return

        if isinstance(order_result, Failure):
            err = order_result.error
            _logger.error(
                "下单失败（端口返回 Failure）",
                extra={"symbol": str(intent.symbol), "error": str(err)},
            )
            await self._notifier.send_risk_alert("order_failure", f"place_order 失败: {err}")
            await self._emit_event(
                OrderRejected(
                    client_order_id=intent.client_order_id,
                    symbol=intent.symbol,
                    reason=str(err),
                )
            )
            self._fund_safety.unregister_order(intent.client_order_id)
            return

        order = order_result.value
        self._position_tracker.on_order_placed(intent.symbol, reduce_only=intent.reduce_only)
        await self._reconcile_position(intent.symbol)
        try:
            await self._repository.save(order)
        except Exception as exc:
            _logger.error(
                "订单持久化失败",
                extra={"client_order_id": str(intent.client_order_id), "error": str(exc)},
            )

        action = self._action_label(intent)
        await self._emit_event(
            OrderPlaced(
                client_order_id=order.client_order_id,
                symbol=order.symbol,
                side=order.side.value,
                size=str(order.size),
            )
        )
        # B-INVARIANT-04/05（M12.3.2-B / ADR-023 Decision 5）：Order accepted ≠ Order filled。
        # 不再在 place_order 成功时乐观触发 on_fill_confirmed / PositionOpened / PositionClosed；
        # 真实成交确认改由私有 WS fills → 入口层 create_task → _process_fill → FillReceived
        # → PositionTracker.update_from_fill 驱动（见下方 _process_fill）。
        await self._notifier.send_trade_notification(
            intent.symbol, action, f"size={intent.size} leverage={intent.leverage}"
        )

    async def _process_fill(self, fill: Fill, reduce_only: bool) -> None:
        """B 阶段真实成交确认入口（M12.3.2-B / ADR-023 Decision 5）。

        每个 OKX confirmed fill 经私有 WS → adapter → 入口层同步回调 → ``create_task``
        转入异步后到达此处，构成 B 阶段**唯一应用层成交事实管道**（B-INVARIANT-02/05）：

        1. 构造并 emit 应用层 ``FillReceived``（B-INVARIANT-03：携带 reduce_only，
           不修改 domain ``Fill``，D-01 / B-INVARIANT-01）；
        2. 由 ``PositionTracker.update_from_fill`` 推进生命周期投影，返回三态 transition；
        3. 仅当发生真实生命周期跃迁时 emit ``PositionOpened`` / ``PositionClosed``
           （B-INVARIANT-07：非每笔 partial fill 镜像）。

        Args:
            fill: 经 ``okx_ws_fill_to_domain`` 构造的成交（domain 值对象，不修改）。
            reduce_only: 来自 OKX raw fill 的 ``reduceOnly``（B-INVARIANT-03）。
        """
        await self._emit_event(FillReceived(fill=fill, reduce_only=reduce_only))
        transition = self._position_tracker.update_from_fill(
            fill, reduce_only=reduce_only
        )
        if transition.kind is PositionTransitionKind.OPENED:
            await self._emit_event(
                PositionOpened(
                    symbol=fill.symbol,
                    side="long" if fill.side.is_buy else "short",
                    size=str(fill.quantity),
                )
            )
        elif transition.kind is PositionTransitionKind.CLOSED:
            await self._emit_event(
                PositionClosed(symbol=fill.symbol, size=str(fill.quantity))
            )

    async def _process_position(self, position: Position) -> None:
        """C 阶段持仓快照处理入口（M12.3.2-C / ADR-023 Decision 5）。

        OKX ``positions`` 私有频道 → 入口层同步回调 → ``create_task`` 转入异步后
        到达此处：

        1. 构造并 emit 应用层 ``PositionUpdated``（快照事件，非生命周期事件）；
        2. 由 ``PositionTracker.update_projection`` 仅更新投影，不触动 ``_lifecycle``。

        **绝不**调用 ``update_from_fill`` / ``on_fill_confirmed``，**绝不** emit
        ``PositionOpened`` / ``PositionClosed``（C-5 / C-INVARIANT-05 / C-R3）。
        持仓生命周期继续由 B 的 fill 流唯一驱动。

        Args:
            position: 经 ``okx_position_to_domain`` 构造的持仓快照（domain 实体，
                只读，不修改，C-INVARIANT-01）。
        """
        await self._emit_event(PositionUpdated(position=position))
        self._position_tracker.update_projection(position.symbol, position)

    # --- 内部辅助 ---

    def _action_label(self, intent: OrderIntent) -> str:
        if intent.reduce_only:
            return "平多" if intent.side.is_sell else "平空"
        return "开多" if intent.side.is_buy else "开空"

    def _materialize(self, intent: OrderIntent) -> OrderRequest:
        return OrderRequest(
            symbol=intent.symbol,
            side=intent.side,
            order_type=intent.order_type,
            size=intent.size,
            price=intent.price,
            reduce_only=intent.reduce_only,
            client_order_id=intent.client_order_id,
            leverage=intent.leverage,
            margin_mode=intent.margin_mode,
            td_mode=intent.td_mode,
            position_side=intent.position_side,
        )

    async def _build_risk_context(self, intent: OrderIntent) -> RiskEvaluationContext:
        try:
            summary = await self._account.get_account_summary()
            available_balance = summary.balance.available
        except Exception as exc:
            _logger.warning(
                "账户摘要查询失败，风控上下文退化为零余额",
                extra={"symbol": str(intent.symbol), "error": str(exc)},
            )
            available_balance = Decimal("0")
        try:
            current = await self._account.get_position(intent.symbol)
        except Exception as exc:
            _logger.warning(
                "持仓查询失败，风控上下文退化为零持仓",
                extra={"symbol": str(intent.symbol), "error": str(exc)},
            )
            current = None
        current_size = current.size if current is not None else Decimal("0")
        unrealized = current.unrealized_pnl if current is not None else Decimal("0")
        return RiskEvaluationContext(
            symbol=intent.symbol,
            side=intent.side,
            size=intent.size,
            price=intent.price,
            leverage=intent.leverage,
            available_balance=available_balance,
            current_position_size=current_size,
            unrealized_pnl=unrealized,
            max_position_size=Decimal(self._config.max_position_size),
            max_leverage=self._config.leverage,
        )

    async def _reconcile_positions(self) -> None:
        try:
            positions = await self._account.get_all_positions()
        except Exception as exc:
            _logger.warning("启动持仓对账失败", extra={"error": str(exc)})
            return
        self._position_tracker.reconcile(positions)

    async def _reconcile_position(self, symbol: Symbol) -> None:
        try:
            pos = await self._account.get_position(symbol)
        except Exception as exc:
            _logger.warning("持仓对账失败", extra={"symbol": str(symbol), "error": str(exc)})
            return
        self._position_tracker.reconcile_position(symbol, pos)

    async def _handle_emergency_stop(self, reason: str) -> None:
        self._paused = True
        _logger.critical("触发紧急停止", extra={"reason": reason})
        try:
            await self._risk.trigger_emergency_stop(reason)
        except Exception as exc:
            _logger.error("紧急停止触发失败", extra={"error": str(exc)})
        await self._notifier.send_risk_alert("emergency_stop", reason)
        try:
            await self._event_store.append_event(EmergencyStopTriggered(reason=reason))
        except Exception as exc:
            _logger.error("紧急停止事件落库失败", extra={"error": str(exc)})

    async def _emit_event(self, event: DomainEvent) -> None:
        try:
            await self._event_store.append_event(event)
        except Exception as exc:
            _logger.error(
                "事件落库失败", extra={"event_type": type(event).__name__, "error": str(exc)}
            )
