# ADR-017: Trading Engine Responsibility Boundary

- 状态：Accepted
- 日期：2026-07-27
- 关联：ADR-016（RuntimeMode 组件装配门控）、ADR-013（Risk / FundSafety 边界）、M8 / Step 8 Trading Core Contract、Domain Freeze G-1

## 背景（Context）

M8 引入 `TradingEngine`（`xpr/use_cases/trading/engine.py`），作为交易核心应用服务，组合
`Order` / `MarketData` / `Account` / `Risk` 四端口 + `Repository` / `Notification` / `EventStore`
支撑端口，形成 `Signal → RiskGate → OrderIntent → Execution → Position` 闭环。

在落地过程中，必须明确界定 `TradingEngine` 的**职责边界**：它身处应用层（use_cases），
既要编排各端口完成下单闭环，又绝不能越界吞掉本属于其他层的职责。若不固化该边界，
未来 M9 策略模块、回测模块、风控规则库膨胀时，`TradingEngine` 会被逐步「吸」成上帝对象
（God Object），破坏六边形架构分层与 Domain Freeze G-1。

具体张力点：
- 策略/信号生成逻辑（趋势跟踪、EMA/MACD 等）应落在何处？是否要新增 `StrategyPort` 让引擎调用？
- 行情采集（WebSocket / REST）是否应内嵌引擎？
- `RiskRule` 的定义与注册是否应归引擎所有？
- `TradingEvent` 子类（SignalReceived / OrderPlaced 等）是否应上提到 domain 事件体系？

## 决策（Decision）

**`TradingEngine` 是应用服务（Application Service），仅负责「编排」，不拥有「产生」与「定义」。**

### 边界一：属于 Application Service（应用层）
- `TradingEngine` 位于 `xpr/use_cases/trading/`，是 M8 交易核心的唯一编排者。
- 它消费端口契约、聚合 `FundSafetyContext` / `RiskGate` / `PositionTracker` 等应用层组件，
  对领域实体（`Order` / `Position` / `Signal`）与值对象（`OrderRequest` / `MarginMode`）只读消费。
- 信号入口为 `on_signal(Signal)`（in-process 调用，非网络），不新增 `StrategyPort`。

### 边界二：不拥有策略 / 信号生成
- 策略计算（趋势判定、强度打分、多周期共振）**不**在 M8 范围，属 M9。
- `TradingEngine.on_signal()` 仅接收已生成的 `Signal` 并推进闭环，**不**自行产生 `Signal`。
- 信号来源（实时策略 / 回测回放）对引擎透明；引擎不解耦具体策略实现。

### 边界三：不拥有行情采集
- 行情源（OKX WebSocket / REST、历史 K 线）由 `MarketDataPort` 抽象隔离。
- 引擎持有 `MarketDataPort` 引用以满足未来旁路查询（如 `_build_risk_context` 取价），
  **但** 不实例化、不驱动任何行情流；行情生命周期由 `OKXMarketDataAdapter` / `ApplicationBootstrap` 管理（ADR-014 / ADR-016）。

### 边界四：不定义 RiskRule
- `RiskRule` 属 domain（`xpr/domain/risk/rules.py`）。`RiskGate` 是应用层编排器，接收规则列表注入，
  引擎**仅**把规则链透传给 `RiskGate(rules=...)`，**不**定义、不实现、不注册具体规则。
- 风控判定结果经 `RiskGate.evaluate()` → `Result[None, RiskCheckResult]` 回到引擎；熔断状态经
  `RiskPort.get_circuit_breaker_state()` 读取；紧急停止经 `RiskPort.trigger_emergency_stop()` 触发
  （均经端口，不直达 adapter，满足 LIVE 不绕过 RiskPort）。

### 边界五：不修改 Domain（G-1）
- M8 所有新类型（`TradingEngine` / `OrderIntent` / `PositionTracker` / `RiskGate` / `TradingEvent`
  子类 / `TradingEngineConfig`）一律落在 `xpr/use_cases/trading/`，**不触及** `xpr/domain/`。
- `TradingEngineConfig` 是应用层配置值对象，仅依赖 domain 的 `MarginMode`，规避 use_cases 依赖
  infrastructure（import-linter 契约「Use cases depend only on domain and ports」）。

### 边界六：TradingEvent 暂留 Application Layer
- 8 个 `TradingEvent` 子类（`SignalReceived` / `OrderIntentCreated` / `RiskGateRejected` /
  `OrderPlaced` / `OrderRejected` / `PositionOpened` / `PositionClosed` / `EngineStopped`）
  定义为应用层事件（继承 `DomainEvent` 仅作结构复用，不含 domain 行为），经 `EventStorePort`
  落库、经 `NotificationPort` 推送。
- 不强行上提到 `xpr/domain/shared/events.py` 的「领域事件」体系——它们描述引擎内部状态流转，
  而非领域不变量变更；未来若需跨上下文领域事件，再经独立 ADR 评估上提。

## 后果（Consequences）

**正面**
- `TradingEngine` 保持瘦编排器，单测可完全以端口 mock + 真实支撑组件完成（当前覆盖率 100%）。
- 与 M9（策略）、回测模块解耦：引擎无需知道信号从何而来，未来策略模块可独立演进。
- 与 Domain Freeze G-1 一致：domain 零改动，领域契约稳定。
- 与 ADR-013（Risk / FundSafety 边界）一致：风控判定经 `RiskGate` + 端口，引擎不直接耦合风控实现。
- 与 ADR-016 一致：引擎在 `PAPER` / `LIVE` 下由组合根装配；`BACKTEST` 仍不构造引擎（保持隔离）。

**负面 / 代价**
- 策略 / 行情 / 风控规则的具体实现被推到 M9 / 后续里程碑，M8 引擎在缺少真实策略时仅能由
  `on_signal()` 直接驱动（即外部注入 `Signal`），回测 / 实盘信号源需后续接入。
- `TradingEvent` 与领域事件体系并存两套事件模型（应用层 vs domain），需文档与命名约定避免混淆。

**可检测性（CDC 友好）**
- `grep "StrategyPort"` 在 `xpr/` 内必须为零（无策略端口抽象，AC10）。
- `git diff xpr/domain/` 在 M8 内必须为空（G-1，AC9）。
- `use_cases` 不得导入 `infrastructure`（import-linter 4 KEPT，否则契约 broken）。
- OKX 凭证 env 命名必须统一为 `XPR_OKX__API_SECRET` / `XPR_OKX__API_PASSPHRASE`（修复
  TECH-DEBT-008，源码不得出现 `XPR_OKX__SECRET_KEY` / `XPR_OKX__PASSPHRASE`，AC12=0）。

## 参考
- `xpr/use_cases/trading/engine.py` — `TradingEngine` 编排落点
- `xpr/use_cases/trading/risk_gate.py` — `RiskGate` 应用层编排器
- `xpr/use_cases/trading/order_intent.py` / `position_tracker.py` / `events.py` — 应用层新类型
- `docs/M8_TRADING_CORE_CONTRACT.md` — §3 范围 INCLUDES / EXCLUDES，冻结 C1 / C2 / C3
- ADR-013（Risk / FundSafety 边界）、ADR-016（RuntimeMode 组件装配门控）
