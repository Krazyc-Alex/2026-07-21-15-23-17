# ADR-018: Strategy Layer Boundary & Signal Lifecycle

- 状态：Accepted
- 日期：2026-07-28
- 关联：ADR-017（Trading Engine 职责边界）、ADR-016（RuntimeMode 组件装配门控）、ADR-013（Risk / FundSafety 边界）、ADR-011（CDC 评审闸口）、M9 / Step 9 Strategy Layer Contract、Domain Freeze G-1

## 背景（Context）

M9 在应用层（`xpr/use_cases/strategy/`）引入策略闭环：`StrategyRunner` 订阅 `MarketDataPort`
双周期行情 → 滚动窗口 → `TrendModel` → `SignalGenerator` → `TradingEngine.on_signal()`，
首次将 M9 策略层与 M8 交易核心经 `on_signal(Signal)` 闭合成端到端链路（Step 9.5 / 9.6 已落地并冻结）。

在 M9 收口前，必须正式固化**策略层的职责边界**与 **Signal 的生命周期**，原因是：

- M8 已规定 `TradingEngine` 是瘦编排器、**不拥有信号产生**（ADR-017 边界二）。M9 的对称要求是：
  **策略层只产生 Signal，绝不拥有执行**。两条边界必须互相咬合，否则会出现「策略直接下单」的
  上帝对象式越界，破坏六边形分层与 ADR-013 风控/资金安全边界。
- domain 中已存在 legacy 抽象 `StrategyBase`（`xpr/domain/strategy/base.py`），其
  `on_signal` / `on_tick` / `on_market_event` 直接返回 `OrderRequest | None`，该路径**绕过**
  M8 `on_signal()` 的 `RiskGate → OrderIntent → Execution` 闭环。M9 需明确声明该路径为 legacy
  且不路由，避免新旧两套范式混用。
- 指标（EMA / MACD 等）应落在应用层还是 domain 层？若不界定，未来指标类型会被塞入 domain，
  违反 Domain Freeze G-1。
- 回测（M10）将复用同一策略层，需预先冻结「策略层 → Signal」契约，确保回测-实盘一致性。

## 决策（Decision）

**策略层是「信号生产者」，执行层是「信号消费者」；二者单向解耦，Signal 是唯一的跨层契约。**

### Decision 1 — Strategy Layer 职责边界

策略层位于 `xpr/use_cases/strategy/`（应用层），与 ADR-017 的 `TradingEngine` 同层但方向严格单向：

```
MarketData (MarketDataPort)
        ↓
Strategy Layer (StrategyRunner → TrendModel → SignalGenerator)
        ↓
Signal (domain 值对象)
        ↓
TradingEngine.on_signal()
        ↓
M8 RiskGate / FundSafety / OrderIntent / Execution
```

**可以（INCLUDES）**
- 消费 `MarketDataPort`（订阅行情、读取 K 线）。
- 计算指标（`indicators.py` 纯函数：ema / macd / MACDValue）。
- 评估趋势（`TrendModel.evaluate` → `TrendDecision`）。
- 生成 `Signal`（`SignalGenerator.generate` → `Signal | None`）。

**禁止（EXCLUDES）**
- `OrderPort` / `OrderRequest` / `place_order` —— 任何下单语义。
- `RiskGate` / 风控规则定义 —— 风控属 M8（ADR-013）。
- 持仓管理（Position management）—— 平仓/加仓/止损止盈待 M11。

证据约束：
- `grep -E "OrderPort|OrderRequest|place_order"` 在 `xpr/use_cases/strategy/` 必须为零（AC-SG-01）。
- import-linter 4 KEPT：use_cases 不得导入 infrastructure / adapters / entry。

### Decision 2 — Signal 生命周期（最小契约）

`Signal` 定义于 `xpr/domain/strategy/signal.py`（domain 既有不可变值对象，M9 **未改动**）。
其字段固定为：

```
Signal(
    symbol,        # 交易对
    direction,     # 信号方向 (LONG / SHORT / NEUTRAL)
    strength,      # 信号强度 (Decimal, 0.0-1.0)
    interval,      # 信号来源 K 线周期
    close_price,   # 信号产生时收盘价
    timestamp,     # 信号时间戳 (Unix 毫秒)
    reason,        # 产生原因 (日志/审计)
)
```

**不增加**以下任何字段/包装：
- `signal_id` —— 不引入全局信号标识。
- `expiry` —— 不设信号有效期。
- event wrapper —— 不把 Signal 包成领域事件。
- `SignalContext` —— 不引入信号上下文对象。

原因：避免预测型设计（项目铁律「仅修已证实问题，禁预测型设计」）。Signal 是跨层契约：
domain 定义、use_cases 产生、`TradingEngine` 消费，字段最小即足够支撑 M8→M9 闭环与 M10 回测复用。

### Decision 3 — Indicator Boundary

指标实现定位于 `xpr/use_cases/strategy/indicators.py`（**应用层纯函数**），**不**置于
`xpr/domain/strategy/`。

原因：
- 指标（EMA / MACD 等）是策略实现细节，属于「如何判断趋势」的算法，而非交易领域不变量。
- domain 仅持有通用策略抽象（`Signal` / `StrategyBase` / `StrategyState`），不承载具体指标算法。
- 与 Domain Freeze G-1 一致：M9 未向 domain 新增任何指标类型，domain 零改动。

### Decision 4 — StrategyBase 历史兼容

`StrategyBase`（`xpr/domain/strategy/base.py`）是 **legacy** 抽象：
其 `on_signal` / `on_tick` / `on_market_event` 直接返回 `OrderRequest | None`，
该路径**绕过** M8 `TradingEngine.on_signal()` 的 `RiskGate → OrderIntent → Execution` 闭环，
与 ADR-013（Risk / FundSafety 边界）冲突。

M9 处理：
- `StrategyBase` 标记 legacy，**不路由**到 M9 策略闭环。
- 当前路径为 `StrategyRunner`（`xpr/use_cases/strategy/runner.py`）：其 `on_signal` 仅把
  `Signal` 交给 `TradingEngine`，由引擎统一走风控闭环。
- **不修改 domain**（G-1）。未来若需将 `StrategyBase` 子类迁移到 M9 路径，必须：
  CDC 评审（ADR-011）+ 新 ADR 评估，禁止无闸口直接改造。

### Decision 5 — Backtest Compatibility

M9 在 `BACKTEST` 下仍由 ADR-016 守卫：
- `ApplicationBootstrap` 不装配 `StrategyRunner`，不改变 M8 运行模式边界（Step 9.6 已冻结）。
- 策略层到 Signal 的产出契约在实盘 / 回测**完全一致**，保证回测-实盘一致性（项目核心偏好）。

M9 **不包含**回测执行组件：
- matcher（成交撮合）
- simulator（行情/账户模拟）
- portfolio accounting（组合会计）

M10 衔接（冻结衔接点，不在 M9 实现）：
```
Historical MarketDataPort → StrategyRunner → Signal → Simulation Execution (M10)
```
即 M10 用自研回测复用同一 `StrategyRunner` 与 `Signal`，仅替换执行侧为模拟器。

## 后果（Consequences）

**正面**
- 策略层与执行层单向解耦：`StrategyRunner` 单测可完全以 `MarketDataPort` mock + 真实
  `TrendModel` / `SignalGenerator` 完成（Step 9.5 覆盖率 100%）。
- 与 ADR-017 互补：引擎不拥有信号产生，策略层不拥有执行，职责边界对称清晰。
- 与 Domain Freeze G-1 一致：M9 全程 domain 零改动。
- `Signal` 作为最小跨层契约，实盘 / 回测可复用，回测-实盘一致性有架构保障。
- legacy `StrategyBase` 与 current `StrategyRunner` 职责边界经本 ADR 显式分离，避免混用。

**负面 / 代价**
- domain 中 `StrategyBase`（legacy）与 use_cases 中 `StrategyRunner`（current）并存两套策略范式，
  需文档与命名约定避免混淆（本 ADR Decision 4 已声明 legacy 不路由）。
- 持仓管理（止损/止盈/移动止损，原 `on_tick` 职责）仍待 M11；M9 仅覆盖入场信号生成。
- 回测执行（matcher / simulator / portfolio）不在 M9，需 M10 单独落地。

**可检测性（CDC 友好）**
- `grep -E "OrderPort|OrderRequest|place_order"` 在 `xpr/use_cases/strategy/` 必须为零（AC-SG-01）。
- `grep "StrategyPort"` 在 `xpr/` 必须为零（ADR-017 已固化，M9 不新增策略端口）。
- `git diff xpr/domain/` 在 M9 内必须为空（G-1）。
- import-linter 4 KEPT：use_cases 不 import infrastructure / adapters / entry。

## 参考
- `xpr/use_cases/strategy/` — `runner.py` / `trend_model.py` / `signal_generator.py` / `indicators.py` / `config.py`
- `xpr/domain/strategy/signal.py` — `Signal` 值对象（字段契约）
- `xpr/domain/strategy/base.py` — `StrategyBase`（legacy，Decision 4）
- `docs/M9_STRATEGY_LAYER_CONTRACT.md` — M9 契约冻结
- ADR-016（RuntimeMode 组件装配门控）、ADR-017（Trading Engine 职责边界）、ADR-013（Risk / FundSafety 边界）、ADR-011（CDC 评审闸口）
