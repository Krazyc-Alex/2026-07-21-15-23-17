# M8 / Step 8 Implementation Contract
# XPR 量化交易系统 — 交易核心（Trading Core）

> **规则 `MS-008`**：在 M7（集成冒烟层）已冻结并验证后，建立「交易核心」——`TradingEngine`
> 应用服务，组合 **Order / MarketData / Account / Risk 四端口**（外加 Repository / Notification /
> EventStore 支撑端口），形成 **Signal → Risk Gate → Order Intent → Execution → Position** 闭环。
> 本文件是编码前冻结契约，全部结论基于已证实代码（非预测型设计）。
>
> **编写日期**：2026-07-27 · **状态：✅ FROZEN（架构复核 PASS，2026-07-27；进入 Step 8.0→8.9 编码）**
>
> **前置里程碑**：`m7-step7-complete-v1.0`（tag 7561f6a，含 ADR-016 / TECH-DEBT-005/006/007）已通过，
> 全量门禁全绿（ruff 0 / mypy --strict 0 / import-linter 4 KEPT / pytest 875+3 / 覆盖率 96%）。

---

## 0. 当前已证实状态（写作依据，非预测）

| 项 | 事实 | 来源 |
| --- | --- | --- |
| 四端口接口 | `OrderPort`（`place_order`→`Result[Order,AdapterError]` 等 5 方法）、`MarketDataPort`（subscribe/stream_candles/`AsyncIterator[Candle]` 等）、`AccountPort`（`get_position`/`get_all_positions`/`set_leverage` 等）、`RiskPort`（`get_risk_parameter`/`get_circuit_breaker_state`/`trigger_emergency_stop` 等） | `xpr/ports/{order,market_data,account,risk}_port.py` |
| 支撑端口 | `RepositoryPort`/`EventStorePort`（`xpr/ports/repository_port.py`）、`NotificationPort`（`send_trade_notification`/`send_risk_alert`，`xpr/ports/notification_port.py`） | 同左 |
| 信号 | `Signal`（symbol/direction/strength/interval/close_price/timestamp/reason，`is_actionable`，`xpr/domain/strategy/signal.py`） | `xpr/domain/strategy/signal.py` |
| 下单请求 | `OrderRequest`（`validate()`、`is_open_order`/`is_close_order`，含 leverage/margin_mode/td_mode/position_side，`xpr/domain/order/value_objects.py`） | 同左 |
| 订单实体 | `Order`（`from_request`、`status`、`add_fill`、`is_active`/`is_terminal`，`xpr/domain/order/entities.py`）；`OrderStatus`（PENDING…EXPIRED，`is_active`/`is_terminal`/`is_filled`） | 同左 |
| 仓位 | `Position`（symbol/side(=PositionSide)/size/entry_price/margin/leverage/unrealized_pnl、`is_open`/`is_long`/`is_short`/`notional_value`，`xpr/domain/account/position.py`） | 同左 |
| 风控规则 | `RiskRule`(ABC,`check(**kwargs)→RiskCheckResult`)、`RiskCheckResult`(`passed`/`check_type`/`check_id`/`reason`)、`RiskCheckType`（12 类），纯逻辑无 IO | `xpr/domain/risk/rules.py` |
| 熔断器 | `CircuitBreaker`/`CircuitBreakerState`(NORMAL/TRIPPED/RECOVERING/EMERGENCY_STOP，`allows_trading`/`allows_closing`) | `xpr/domain/risk/circuit_breaker.py` |
| 风控事件 | `RiskCheckTriggered`/`CircuitBreakerStateChanged`/`EmergencyStopTriggered`（均 `DomainEvent` 子类） | `xpr/domain/risk/events.py` |
| 资金安全上下文 | `FundSafetyContext`（`register_order→bool` 重复检测、`record_api_call` 频率、`update_position_snapshot`、`reset`） | `xpr/domain/fund_safety/safety_context.py` |
| 异常层次 | `OrderError`(InvalidOrderRequestError/OrderStateTransitionError/OrderRejectedError/OrderTimeoutError)、`FundSafetyError`(DuplicateOrderError/PositionOverflowError/APIAnomalyError)、`AdapterError` | `xpr/domain/order/exceptions.py`、`xpr/domain/fund_safety/exceptions.py`、`xpr/ports/errors.py` |
| 结果类型 | `Result[T,E]=Success[T]｜Failure[E]`（不可变，模式匹配） | `xpr/domain/shared/result.py` |
| 领域事件基类 | `DomainEvent`（frozen、`kw_only=True`，自动 `event_id`/`occurred_at`，ADR-009） | `xpr/domain/shared/events.py` |
| 组合根 | `ApplicationBootstrap.start()`（PAPER/LIVE 注册 Order/MarketData/Account 三端口；**RiskPort 当前未注册**；BACKTEST 经 ADR-016 守卫提前 return，无 OKX 端口） | `xpr/entry/bootstrap.py:164-198` |
| use_cases 层 | `xpr/use_cases/` 仅有空 `__init__.py`（market/order/risk/strategy），**无任何 TradingEngine 实现** | `xpr/use_cases/` |
| 既有技术债 | ① OKX 凭证 env 命名漂移（OBS-001/TECH-DEBT-008，需 M8 前修复）；② RuntimeMode 枚举扩展压力（OBS-002，保持 ADR-005） | M7 复核 OBS-001/002 |

> 关键约束（沿用）：**Domain Freeze v1.0** — `xpr/domain/` 在 M8 冻结后仅接受 P0/P1 或阻塞性问题修改；M8 的全部新类型落 `xpr/use_cases/trading/`（应用服务层），不修改 `/domain/`。

---

## 1. Scope Freeze

### INCLUDES（本契约交付）

| ID | 项 | 内容 |
| --- | --- | --- |
| S1 | **`TradingEngine` 应用服务** | 新建 `xpr/use_cases/trading/engine.py`，组合四端口 + 支撑端口，暴露信号入口 `async def on_signal(signal: Signal) -> None` 与生命周期 `async def start()` / `async def stop()`。 |
| S2 | **Order Intent（订单意图）** | 新建应用层值对象 `OrderIntent`（`xpr/use_cases/trading/order_intent.py`）：引擎在风控前对 Signal + 当前 Position + Account 快照的内部表示；通过风控门后**物化为 `OrderRequest`**（复用既有 `OrderRequest`，不改动 domain）。 |
| S3 | **Position 状态机（持仓跟踪）** | 新建应用层 `PositionTracker`（`xpr/use_cases/trading/position_tracker.py`）：维护 per-symbol 持仓生命周期（flat→opening→open→managing→closing→flat），消费既有 `Position` 实体（只读）与 `Order` 成交（`add_fill`）更新，不产生 domain 改动。 |
| S4 | **Risk Gate（风控门）** | 新建应用层 `RiskGate`（`xpr/use_cases/trading/risk_gate.py`）：编排既有 `RiskRule` 链 + `CircuitBreaker`（经 `RiskPort.get_circuit_breaker_state`）+ `FundSafetyContext`，构建 `RiskEvaluationContext`（取自 AccountPort 余额/持仓/盈亏 + RiskPort 参数 + OrderIntent），聚合 `RiskCheckResult`；任一失败即阻断下单。 |
| S5 | **Event Flow（事件流）** | 引擎在生命周期各节点产出 `TradingEvent` 子类（`xpr/use_cases/trading/events.py`，**继承既有 `DomainEvent`**，置于应用层以保 Domain Freeze）→ 经 `EventStorePort.append_event` 落审计 + 经 `NotificationPort` 派发告警/交易通知。复用既有 `RiskCheckTriggered`/`EmergencyStopTriggered` 等 domain 事件。 |
| S6 | **Failure Handling（失败处理）** | 端口调用一律走 `Result`/`AdapterError`；捕获 `OrderError`/`FundSafetyError`/`AdapterError` 层级异常；重复下单经 `FundSafetyContext.register_order→False` 阻断；关键故障（熔断/紧急停止）经 `RiskPort.trigger_emergency_stop` + `NotificationPort.send_risk_alert`；**禁止静默吞异常**，全部带类型与上下文日志。 |
| S7 | **组合根接线** | `ApplicationBootstrap.start()`（PAPER/LIVE）在注册四端口后构造并注册 `TradingEngine`（注入四端口 + Repository + Notification + EventStore + `FundSafetyContext`）；`get_service(TradingEngine)` 可用。 |
| S8 | **测试 + 文档** | 单元/集成测试通过**注入合成 `Signal`** 驱动 `engine.on_signal`（不依赖真实策略，策略属 M9）；更新 CHANGELOG；按 §7 决定是否新增 ADR-017。 |
| S9 | **TECH-DEBT-008 前置修复** | 在进入 Step 8 编码前，统一 OKX 凭证 env 命名（见 §11）。**此为 M8 编码的硬性前置闸口**。 |

### EXCLUDES（明确禁止，防范围蔓延）

| ID | 禁止项 |
| --- | --- |
| E1 | **不实现任何策略逻辑**（EMA / MACD / Trend / ML Signal）。信号由未来 M9 Strategy Layer 产出并调用 `engine.on_signal`。 |
| E2 | **不新增 `StrategyPort` / 策略驱动端口**（保持「组合四端口」字面成立；策略边界留 M9 决策）。 |
| E3 | 不修改 `xpr/domain/`（G-1 Domain 零改动；新类型一律落 `xpr/use_cases/trading/`）。 |
| E4 | 不新增 `RuntimeMode` 枚举（保持 ADR-005；OBS-002 延后单独 ADR）。 |
| E5 | 不实现 Backtest Feed / Backtest 撮合（ADR-016 空组合根不变；回测执行路径属未来独立契约）。 |
| E6 | 不重写 `OrderRequest`/`Position`/`RiskRule`/`CircuitBreaker`（仅消费，不改动）。 |
| E7 | 不引入 Vault / 新 SecretProvider（沿用 M6 抽象 seam）。 |

### 已证实资产（直接复用，不重造）

| 资产 | 位置 | 状态 |
| --- | --- | --- |
| 四端口接口 | `xpr/ports/{order,market_data,account,risk}_port.py` | ✅ 接口稳定 |
| `Signal` / `OrderRequest` / `Order` / `Position` | `xpr/domain/...` | ✅ 冻结，只读消费 |
| `RiskRule` / `CircuitBreaker` | `xpr/domain/risk/` | ✅ 纯逻辑，引擎编排 |
| `FundSafetyContext` | `xpr/domain/fund_safety/safety_context.py` | ✅ 重复下单/频率检测 |
| `NotificationPort` / `EventStorePort` | `xpr/ports/` | ✅ 告警与审计落地 |
| `Result` / `DomainEvent` | `xpr/domain/shared/` | ✅ 错误与事件基类 |
| `ApplicationBootstrap` | `xpr/entry/bootstrap.py` | ✅ 仅扩展 `start()` 注册引擎 |

---

## 2. 交易核心拓扑与生命周期

```
                              [未来 M9 Strategy Layer]
                                     │ on_signal(Signal)
                                     │   (MarketDataPort 由策略消费)
                                     ▼
  组合根 ApplicationBootstrap.start()  (PAPER / LIVE)
        │  注册 Order / MarketData / Account / Risk 四端口
        │  + Repository / Notification / EventStore
        │  + FundSafetyContext 实例
        ▼
   TradingEngine  (xpr/use_cases/trading/engine.py)
        │
        │  on_signal(signal: Signal)
        ▼
   ┌───────────────────────── Order Lifecycle ─────────────────────────┐
   │  S2 build OrderIntent(signal, Position, Account)                   │
   │        │                                                           │
   │        ▼                                                           │
   │  S4 RiskGate.check(intent, ctx)                                    │
   │        ├─ CircuitBreaker.allows_trading?  (RiskPort)               │
   │        ├─ RiskRule[0..n].check(**ctx)  (既有纯逻辑规则)            │
   │        └─ FundSafetyContext.register_order(client_oid)?            │
   │        │                                                           │
   │     [FAIL] ──► emit RiskCheckTriggered / DuplicateOrderError      │
   │        │          NotificationPort.send_risk_alert                │
   │        │          return (不下单)                                  │
   │        │                                                           │
   │     [PASS] ──► materialize OrderRequest (复用既有 OrderRequest)   │
   │        │                                                           │
   │        ▼                                                           │
   │  S1 OrderPort.place_order(request) → Result[Order, AdapterError]  │
   │        │                                                           │
   │     [Failure] ─► OrderError/AdapterError 处理 (S6)：日志+通知+标记 │
   │        │                                                           │
   │     [Success] ─► S3 PositionTracker.update(fill)                  │
   │                 S5 EventStore.append(OrderPlaced/PositionOpened)  │
   │                 NotificationPort.send_trade_notification          │
   └───────────────────────────────────────────────────────────────────┘

   BACKTEST 模式：经 ADR-016 守卫，start() 提前 return，无 OKX 端口 →
                  TradingEngine 不注册（M8 执行路径仅在 PAPER/LIVE 组合）。
```

引擎生命周期（`xpr/use_cases/trading/engine.py`）：

- `def __init__(self, *, order: OrderPort, market: MarketDataPort, account: AccountPort,
    risk: RiskPort, repository: RepositoryPort, notifier: NotificationPort,
    event_store: EventStorePort, fund_safety: FundSafetyContext, config: SystemConfig)`
  → 依赖注入（泛型键依据 ARCH-066；`RiskPort` 为 M8 新增注册）。
- `async def start(self) -> None`：置 `self._running=True`；可启动后台持仓对账任务（基于 `account.get_all_positions` 校正 `PositionTracker`）。**不订阅行情**（行情订阅属 M9 策略）。
- `async def stop(self) -> None`：置 `self._running=False`；flush 事件；取消后台任务。
- `async def on_signal(self, signal: Signal) -> None`：唯一信号入口（in-process，由 M9 策略或测试调用）。
- 幂等/线程安全：`_running` 守卫；`FundSafetyContext` 单例贯穿交易生命周期。

---

## 3. 内核冻结细节

### 3.1 Order Intent（S2）

`OrderIntent`（`xpr/use_cases/trading/order_intent.py`，应用层 dataclass）：

```python
@dataclass(frozen=True)
class OrderIntent:
    intent_id: str                       # uuid4，幂等键
    signal_ref: str                      # 来源 Signal 标识（审计溯源）
    symbol: Symbol
    side: OrderSide
    order_type: OrderType
    size: Quantity
    price: Price | None = None
    reduce_only: bool = False            # 平仓单 True
    leverage: int = 1
    margin_mode: MarginMode = MarginMode.CROSS
    td_mode: TradeMode = TradeMode.CROSS
    position_side: PositionSide = PositionSide.NET
    reason: str = ""
```

- 由 `engine.on_signal` 从 `Signal` + `PositionTracker` + `AccountPort` 快照构造。
- 通过 `RiskGate` 后调用 `OrderRequest(...)` 物化（复用既有 `OrderRequest.validate()`，不改动 domain）。
- `client_order_id` 由引擎统一生成（`ClientOrderId(uuid4)`），注入 `FundSafetyContext.register_order` 做重复检测。

### 3.2 Position 状态机（S3）

`PositionTracker`（`xpr/use_cases/trading/position_tracker.py`）维护 per-symbol 生命周期：

```
flat ──(下单成功)──► opening ──(首笔 fill)──► open
  ▲                     │                        │
  │                (部分成交)               (管理: 加/减仓)
  │                     │                        │
  └────(平仓 fill 完成)──────(平仓单)──────────► closing ──► flat
```

- 状态字段为应用层枚举（如 `PositionLifecycle`），**不进入 domain**。
- 消费既有 `Position` 实体（只读 `is_open`/`is_long`/`is_short`/`notional_value`）与 `Order.add_fill` 更新持仓规模/均价。
- 单一真相源仍为 `AccountPort.get_position`（对账任务周期性校正 `PositionTracker`，防漂移）。
- **C2（冻结点）**：`AccountPort` 是持仓的**唯一真相源（Source of Truth）**；`PositionTracker`
  仅是账户状态的**投影（Projection）**，周期性对账校正，绝不成为第二个 Position 来源。

### 3.3 Risk Gate（S4）

`RiskGate`（`xpr/use_cases/trading/risk_gate.py`）编排既有纯逻辑：

```python
class RiskGate:
    def __init__(self, risk: RiskPort, fund_safety: FundSafetyContext,
                 rules: Sequence[RiskRule]) -> None:
        ...
    async def evaluate(self, intent: OrderIntent, ctx: RiskEvaluationContext) -> Result[None, RiskCheckResult]:
        # C1（冻结点）：返回类型保持 Result[None, RiskCheckResult]；未来 M10/M11 可扩展为
        # Result[RiskDecision, RiskCheckResult]（如降仓/只允许平仓/调 leverage），不属 M8。
        # 1) 熔断优先：RiskPort.get_circuit_breaker_state(symbol)
        state = await self._risk.get_circuit_breaker_state(intent.symbol)
        if not state.allows_trading:                      # NORMAL 才允许开仓
            return Failure(RiskCheckResult.fail_result(
                RiskCheckType.STRATEGY_STATE, "circuit_breaker_not_normal",
                f"熔断状态={state.state.value}"))
        # 2) 重复下单检测（FundSafetyContext）
        if not self._fund_safety.register_order(intent.client_order_id):
            return Failure(RiskCheckResult.fail_result(
                RiskCheckType.STRATEGY_STATE, "duplicate_order",
                "client_order_id 重复"))
        # 3) 运行既有 RiskRule 链（纯逻辑，数据来自 ctx）
        for rule in self._rules:
            result = rule.check(**ctx.as_kwargs())
            if not result.passed:
                self._fund_safety.unregister_order(intent.client_order_id)
                return Failure(result)
        return Success(None)
```

- `RiskEvaluationContext`（应用层）由 `AccountPort.get_account_summary` / `get_all_positions` + `RiskPort.get_risk_parameter` + `intent` 组装，注入 `rule.check(**kwargs)`。
- 规则实例（具体 `RiskRule` 实现）由组合根注入；M8 **提供空/最小规则集即可**，具体阈值规则延后（不阻断引擎闭环）。
- 熔断触发（规则或外部）→ 见 §3.5。

### 3.4 Event Flow（S5）

`TradingEvent` 子类（`xpr/use_cases/trading/events.py`，继承 `DomainEvent`）：

| 事件 | 触发点 | 落地 |
| --- | --- | --- |
| `SignalReceived` | `on_signal` 入口 | EventStore + （可选）Notification INFO |
| `RiskGateRejected` | `RiskGate.evaluate` 失败 | EventStore + Notification WARNING |
| `OrderIntentCreated` | 物化 `OrderRequest` 前 | EventStore |
| `OrderPlaced` | `OrderPort.place_order` 成功 | EventStore + Notification（交易通知） |
| `OrderRejected` | `place_order` 返回 Failure/异常 | EventStore + Notification CRITICAL |
| `PositionOpened` / `PositionClosed` | `PositionTracker` 状态跃迁 | EventStore |
| `EngineStopped` | `stop()` | EventStore |

> 复用既有 domain 事件 `RiskCheckTriggered` / `CircuitBreakerStateChanged` / `EmergencyStopTriggered`（来自 `xpr/domain/risk/events.py`），不在应用层重定义。
> **事件放置决策（保 Domain Freeze）**：M8 新增 `TradingEvent` 子类置于应用层 `xpr/use_cases/trading/events.py`（依赖 domain 基类，不反向）；是否未来迁移至 `domain/` 由 ADR-017 记录为待复审项。

### 3.5 Failure Handling（S6）

| 故障 | 处理 | 出口 |
| --- | --- | --- |
| `RiskGate` 失败 | 不下单；`RiskCheckTriggered`（domain 事件）+ `NotificationPort.send_risk_alert` | 返回，标记 intent 失败 |
| 重复下单（`FundSafetyContext.register_order→False`） | 抛/返回 `DuplicateOrderError`（domain `FundSafetyError` 子类），阻断 | 返回 |
| `OrderPort.place_order` 返回 `Failure(AdapterError)` | 类型化日志 + `NotificationPort` CRITICAL + 标记 intent 终态；**异常不向上冒泡** | 返回 |
| `OrderRejectedError` / `OrderTimeoutError` | 日志 + 通知 + 取消（如超时）→ `OrderPort.cancel_order`；更新 `PositionTracker` | 返回 |
| 熔断触发（规则/外部） | `RiskPort.trigger_emergency_stop(reason)` + `NotificationPort.send_risk_alert` + 发 `EmergencyStopTriggered`；引擎置"暂停新单" | 引擎降级 |
| API 频率异常 | `FundSafetyContext.record_api_call(timestamp)→False` → `APIAnomalyError`，告警 | 返回/降级 |

**纪律**：所有失败路径不得 `except: pass`；必须用既有异常层次 + 带 `context` 的结构化日志（AI-050）+ 经 `NotificationPort` 告警（fund-safety 红线）。

---

## 4. 组合根接线（S7）

`xpr/entry/bootstrap.py` 的 `start()` 在 PAPER/LIVE 分支内扩展（**不改动 BACKTEST 守卫**）：

```python
# 现有：PAPER/LIVE 注册 Order/MarketData/Account
self._container.register(OrderPort, adapters.order)
self._container.register(MarketDataPort, adapters.market)
self._container.register(AccountPort, adapters.account)

# M8 新增：
risk_adapter = build_risk_adapter(self._config.risk, self._redis)   # 既有 Redis 风控适配器
self._container.register(RiskPort, risk_adapter)

# 构造并注册 TradingEngine（依赖注入四端口 + 支撑端口 + FundSafetyContext）
engine = TradingEngine(
    order=adapters.order, market=adapters.market, account=adapters.account,
    risk=risk_adapter, repository=..., notifier=..., event_store=...,
    fund_safety=FundSafetyContext(), config=self._config,
)
self._container.register(TradingEngine, engine)
```

- `RiskPort` 此前未在 `start()` 注册 → M8 补齐（依据 `xpr/ports/risk_port.py` 既有 Redis 实现）。
- `BACKTEST` 分支：保持 `return`（ADR-016），**不注册 TradingEngine**（M8 执行路径仅 PAPER/LIVE）。
- 支撑端口（Repository/Notification/EventStore）若尚未在组合根构造，M8 一并补齐构造（复用 M4 资源 `self._engine`/`self._redis`）。
- **C3（冻结点）**：若 `RepositoryPort`/`EventStorePort`/`NotificationPort` 尚无 production adapter，
  允许注入受控应用层最小实现（`InMemoryRepositoryAdapter` / `InMemoryEventStoreAdapter` /
  `LoggingNotificationAdapter`），**仅用于 paper/dev，不得进入 LIVE money path**，不影响 Domain Freeze 与
  LIVE safety gate。

---

## 5. Paper Safety / Fund Safety（最高优先级，延续 ADR-015/013）

| 检查 | 要求 |
| --- | --- |
| 默认模式 | `XPR_RUNTIME_MODE` 未设置 → `paper`（绝不 `live`）✅ 已在 M6 落地，M8 不改 |
| Paper 执行 | 引擎经 `simulated=1` 适配器下单（既有无真实资金路径）；`on_signal` 在 paper 下不得绕过 Paper Safety Gate |
| Live 凭证 | `live` 需真实凭证（M6 已校验）；M8 前须修 TECH-DEBT-008 使签名可用（§11） |
| 熔断/紧急停止 | 引擎强制经 `RiskPort` 熔断器 + `NotificationPort` 告警，绝不经引擎内部旁路 |
| 重复下单 | `FundSafetyContext.register_order` 全局单例贯穿，阻断同 `client_order_id` 重发 |

---

## 6. Acceptance Criteria

| ID | 验收标准 | 验证方式 |
| --- | --- | --- |
| AC1 | `TradingEngine` 仅在 Order/MarketData/Account/Risk 四端口齐备时构造；`get_service(TradingEngine)` 在 PAPER/LIVE 可用；**BACKTEST 下不注册**（grep/assert `container.has(TradingEngine)` 为 False） | 单元 + 集成测试 |
| AC2 | `on_signal(actionable Signal)` → 构造 `OrderIntent` → `RiskGate` 通过 → `OrderPort.place_order` 被调用（mock）→ `Order` 经 `RepositoryPort`/`EventStorePort` 记录 → `PositionTracker` 更新 | 集成测试（注入合成 Signal + mock 端口） |
| AC3 | `CircuitBreaker` 非 NORMAL（`allows_trading=False`）→ 不下单；发 `RiskCheckTriggered` + `NotificationPort.send_risk_alert` | 集成测试（mock `get_circuit_breaker_state`） |
| AC4 | 某条 `RiskRule` 失败 → 不下单；`RiskGateRejected` 事件落地 + 通知 | 集成测试（注入 failing rule） |
| AC5 | 重复 `client_order_id`（`FundSafetyContext.register_order→False`）→ 阻断 + `DuplicateOrderError`，无 `place_order` | 集成测试 |
| AC6 | `OrderPort.place_order` 返回 `Failure(AdapterError)` 或抛 `OrderRejectedError` → 引擎类型化日志 + CRITICAL 通知 + 标记终态；**异常不向上冒泡** | 集成测试（mock failure） |
| AC7 | 紧急停止路径：风控触发 → `RiskPort.trigger_emergency_stop` + `NotificationPort.send_risk_alert` + `EmergencyStopTriggered`；引擎暂停新单 | 集成测试 |
| AC8 | Event Flow：每个生命周期节点经 `EventStorePort.append_event` + `NotificationPort` 派发（mock 断言调用次数/类型） | 集成测试 |
| AC9 | **Domain Freeze**：`git diff xpr/domain/` 为空（仅消费，不改动）；新类型全部位于 `xpr/use_cases/trading/` | import-linter + 代码评审 + CI diff 门禁 |
| AC10 | 不新增 `StrategyPort`/策略逻辑；`StrategyBase`/`Signal` 仅被消费（grep 确认无策略实现落入 `use_cases/trading/`） | grep 门禁 |
| AC11 | 全量门禁：ruff 0 / mypy --strict 0 / import-linter 4 KEPT / pytest 全绿 / 覆盖率 ≥90% | CI |
| AC12 | **TECH-DEBT-008 前置闸口**：进入 Step 8 编码前，`signer`/`ConfigLoader` OKX 凭证 env 命名统一（§11），否则 M8 LIVE 签名路径不可用 | grep 门禁（§11） |

---

## 7. ADR 决策

- **建议新增 ADR-017**：*Trading Engine Responsibility Boundary*（交易引擎职责边界）。
  - 决策：① `TradingEngine`（应用服务）拥有 **订单/持仓工作流 + 风控门编排 + 事件流 + 失败处理**；② 引擎**不拥有**策略/信号生成/行情源/风控规则定义（属 domain 或 M9）；③ 新增 `TradingEvent` 子类置于应用层（`xpr/use_cases/trading/events.py`）以保 Domain Freeze，是否未来迁 `domain/` 待复审；④ 引擎信号入口为 `on_signal(Signal)`，不引入 `StrategyPort`（M9 决策）。
  - 与既有 ADR 关系：ADR-005（RuntimeMode 定义）、ADR-013（Risk/FundSafety 边界）、ADR-016（组合根门控）共同构成「核心职责闭环」。
- 不新增运行模式枚举（ADR-005 足够，OBS-002 延后单独 ADR）。

---

## 8. 治理纪律（沿用 M5/M6/M7）

| # | 纪律 | 依据 |
| --- | --- | --- |
| G-1 | **Domain 层只读**：M8 不修改 `xpr/domain/`；新类型落 `xpr/use_cases/trading/` | `domain-frozen-v1.0` |
| G-2 | 不引入预测型抽象；仅做已证实需要的闭环 | `ADR-012` |
| G-3 | 遵循 13 条 AI 红线（无 demo / 无 TODO / 分层 / 不硬编码密钥 / 不静默吞异常） | `00_AI_DEVELOPMENT_SPEC.md` |
| G-4 | `use_cases` 可 import `ports`/`domain`（ARCH-064），反之禁止 | import-linter `adapter-deps` |
| G-5 | 每个子步：编码 → ruff → mypy → import-linter → pytest → commit → tag（沿用 M5 节奏） | 项目纪律 |

---

## 9. 执行顺序（复核 PASS 冻结后）

```
Step 8.0  修复 TECH-DEBT-008（OKX 凭证 env 命名统一，§11）        ← 前置闸口 AC12
   ↓
Step 8.1  xpr/use_cases/trading/ 包骨架 + OrderIntent (S2)
   ↓
Step 8.2  RiskGate 编排 CircuitBreaker + RiskRule 链 + FundSafetyContext (S4)
   ↓
Step 8.3  PositionTracker 状态机 (S3)
   ↓
Step 8.4  TradingEngine.on_signal / start / stop 主闭环 (S1/S5/S6)
   ↓
Step 8.5  TradingEvent 事件流 + EventStore/Notification 接线 (S5)
   ↓
Step 8.6  bootstrap.start() 注册 RiskPort + TradingEngine (S7)
   ↓
Step 8.7  ADR-017（新增）+ CHANGELOG
   ↓
Step 8.8  全量门禁 (ruff / mypy / import-linter / pytest / coverage / AC9 domain-diff)
   ↓
Step 8.9  commit + tag m8-step8-complete-v1.0
```

---

## 10. 冻结闸口勾选（提交 `m8-start-v1.0` 前由复核确认）

- [ ] §1 INCLUDES/EXCLUDES 已确认，无范围蔓延（尤其 E1/E2 策略排除）
- [ ] §0 「Domain Freeze」约束被接受（新类型落 `use_cases/trading/`）
- [ ] §4 组合根接线接受（BACKTEST 仍不注册引擎，ADR-016 不变）
- [ ] §6 AC1–AC12 被接受（含 AC12 TECH-DEBT-008 前置闸口）
- [ ] §7 ADR-017 草案被接受（或用户决定不新增）
- [ ] §11 TECH-DEBT-008 修复方案被接受（M8 编码前落地）
- [ ] **C1/C2/C3 冻结点已并入契约**（RiskGate 返回类型扩展预留 / PositionTracker=Projection / 最小 adapter 允许）
- [ ] 用户架构复核 PASS

---

## 11. 前置技术债：TECH-DEBT-008（OBS-001，M8 编码前必须修复）

**问题（已证实）**：OKX 凭证 env 命名在 `ConfigLoader`（配置镜像路径）与 `Signer`/`EnvSecretProvider`（auth 路径）间漂移：

```
ConfigLoader / SystemConfig.okx:   XPR_OKX__API_KEY / XPR_OKX__API_SECRET / XPR_OKX__API_PASSPHRASE
Signer / EnvSecretProvider:        XPR_OKX__API_KEY / XPR_OKX__SECRET_KEY / XPR_OKX__PASSPHRASE
                                                          ^^^^^^^^^^^    ^^^^^^^^^^^
```

**风险**：LIVE 下单时 `Signer.get_secret("XPR_OKX__SECRET_KEY")` 在 `EnvSecretProvider` 中找不到（loader 写入的是 `XPR_OKX__API_SECRET`），导致 `SecretNotFoundError` 或签名失败；若两来源同时存在更易环境不一致。

**冻结修复方案（统一为单一真相源）**：

- 统一采用 **`XPR_OKX__API_KEY` / `XPR_OKX__API_SECRET` / `XPR_OKX__API_PASSPHRASE`**（与 `ConfigLoader` + `schema.py` 一致）。
- `Signer` / `EnvSecretProvider` 的密钥常量改为读取 `XPR_OKX__API_SECRET` / `XPR_OKX__API_PASSPHRASE`（消除 `SECRET_KEY`/`PASSPHRASE` 旧名）。
- 边界纪律不变：adapters/entry 仍经 `SecretProvider.get_secret`，不得直接 `os.getenv("XPR_OKX__*")`（沿用 M6 AC5 grep 门禁）。
- **此修复属 M8 前置（Step 8.0），不计入 M8 交易核心范围**，但为 M8 LIVE 路径签名可用性硬闸口（AC12）。

---

## 12. 沿用技术债（来自 M7 复核，本次不修）

- **TECH-DEBT-006**：`run()` 用 `asyncio.new_event_loop()`；M15 CLI 扩展时统一迁移 `asyncio.run()`。
- **TECH-DEBT-007**：`_DEFAULT_CONFIG_DIR = Path(__file__).parents[3]` 依赖仓库结构；M14+ 部署阶段改用包资源/环境变量。
- **OBS-002**：RuntimeMode 枚举扩展压力（RESEARCH/SIMULATION/REPLAY 等）；当前保持 ADR-005，未来需单独 ADR，不在 M8 引入。
