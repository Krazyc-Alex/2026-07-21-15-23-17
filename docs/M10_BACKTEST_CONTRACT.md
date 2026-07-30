# M10 / Step 10 Implementation Contract
# XPR 量化交易系统 — 回测系统（Backtesting Engine）

> **规则 `MS-010`**：在 M9（策略层，已冻结并验证 `m9-step9-complete-v1.0`）之上，建立「回测系统」——
> 复用 M9 `StrategyRunner` + 领域 `Signal`，将 M8 `TradingEngine.on_signal` 闭环的**执行侧**由实盘 OKX 适配器
> 替换为**模拟执行环境**（Historical MarketDataPort → StrategyRunner → Signal → Simulation Execution → Performance Analysis）。
> 本文件是编码前冻结契约，全部结论基于已证实代码与既有 ADR（非预测型设计）。
>
> **编写日期**：2026-07-28 · **状态：✅ FROZEN（CDC Review PASS → 已打 `m10-start-v1.0`）**
>
> **前置里程碑**：`m9-step9-complete-v1.0`（tag 0155804，含 ADR-018）已通过，
> 全量门禁全绿（ruff 0 / mypy --strict 0(120文件) / import-linter 4 KEPT / pytest 966 / 覆盖率 96.52%）。

---

## 0. 当前已证实状态（写作依据，非预测）

| 项 | 事实 | 来源 |
| --- | --- | --- |
| 策略闭环入口 | `StrategyRunner.start()` 订阅 `MarketDataPort` 双周期 → 消费 `stream_candles()` → `TrendModel` → `SignalGenerator` → `engine.on_signal(signal)`（仅 actionable） | `xpr/use_cases/strategy/runner.py` (M9) |
| 交易核心闭环 | `TradingEngine.on_signal(signal)` → `OrderIntent` → `RiskGate`（CircuitBreaker + RiskRule + FundSafetyContext）→ `OrderPort.place_order` → `PositionTracker` → EventStore/Notification | `xpr/use_cases/trading/engine.py` (M8) |
| 领域 Signal | `Signal`（symbol/direction/strength/interval/close_price/timestamp/reason；`is_actionable`/`is_strong`），**无 signal_id / 过期字段**（ADR-018 D2） | `xpr/domain/strategy/signal.py` |
| 领域 Candle | `Candle`（OHLCV + `CandleInterval` M15/H1）；`fetch_historical_candles` / `stream_candles` 已就绪 | `xpr/domain/market/candle.py` + `MarketDataPort` |
| 订单端口（关键证据） | `OrderPort` 接口 docstring 明示：**"实盘模式由 OKX REST 适配器实现，回测模式由模拟撮合器实现"**；5 方法 `place_order/cancel_order/get_order_status/get_order/get_active_orders` | `xpr/ports/order_port.py` |
| 账户端口（关键证据） | `AccountPort` 接口 docstring 明示：**"实盘模式由 OKX REST 适配器实现，回测模式由模拟账户实现"**；5 方法 `get_balance/get_position/get_all_positions/get_account_summary/set_leverage` | `xpr/ports/account_port.py` |
| 组合根门控 | `ApplicationBootstrap.start()` 在 `BACKTEST` 下 `return`（不注册任何 OKX 端口）；ADR-016 已预留"未来 backtest 须在此 Gate 内注册独立的 Backtest 端口实现（新契约）" | `xpr/entry/bootstrap.py` + `docs/adr/ADR-016-*.md` |
| 策略层边界 | ADR-018 D5：M9 **不含** matcher / simulator / portfolio accounting（**属 M10**）；冻结衔接点 `Historical MarketDataPort → StrategyRunner → Signal → Simulation Execution` | `docs/adr/ADR-018-*.md` |
| 既有 backtest 包桩 | `xpr/adapters/backtest/__init__.py` 已存在（空包），docstring 标"模拟行情与撮合实现（**M12 填充**）"——**早期 M1–M18 排期把回测放在 M12 的遗留注释，与当前 M10 指令冲突，实现时同步更新该注释** | `xpr/adapters/backtest/__init__.py` |
| 领域资产（只读复用） | `OrderRequest` / `Order` / `Position` / `OrderStatus` / `SizingRule` / `FundSafetyContext` / `RiskGate` / `CircuitBreaker` / `Result` / `DomainEvent` | `xpr/domain/...` + `xpr/use_cases/trading/` |
| 端口契约 | `RiskPort` / `RepositoryPort` / `EventStorePort` / `NotificationPort`（M8 已用，backtest 复用其内存/最小实现） | `xpr/ports/` |

> 关键约束（沿用）：**Domain Freeze v1.0** — `xpr/domain/` 在 M10 默认只读；M10 全部新类型落 `xpr/use_cases/backtest/`（应用层）与 `xpr/adapters/backtest/`（适配层），不修改 `/domain/`（`Position`/`Order`/`Signal` 等仅消费）。

---

## 1. Scope Freeze

### INCLUDES（本契约交付）

| ID | 项 | 内容 |
| --- | --- | --- |
| S1 | **Historical MarketData Adapter** | 新建 `xpr/adapters/backtest/historical_market_data.py`：**实现 `MarketDataPort` 接口**，按时间顺序回放历史 K 线（`fetch_historical_candles` 返回历史窗口；`stream_candles()` 为按时间升序 yield 的 `AsyncIterator[Candle]`）。零 OKX / 零网络依赖。 |
| S2 | **Simulation Broker** | 新建 `xpr/adapters/backtest/simulation_broker.py`：**实现 `OrderPort` 接口**（对应 OrderPort docstring"回测模拟撮合器"）。内置撮合（S3）+ 手续费计算，返回 `Result[Order, AdapterError]`（复用 domain `Order`）。 |
| S3 | **Matching Engine** | 新建 `xpr/adapters/backtest/matching.py`（或置于 SimulationBroker 内）：确定性撮合——市价单以当前回放 K 线 `close` 成交（可加滑点模型，默认 0）；限价单以触及价成交；产出 fill 并回调 `PositionLedger`。**无随机源、无实时时钟**（事件时间 = `Candle.timestamp`）。 |
| S4 | **Position Ledger** | 新建 `xpr/use_cases/backtest/position_ledger.py`（应用层模拟持仓账本）：消费 fill → 更新 `Position`（复用 domain 实体，只读构造）→ 维护保证金/未实现盈亏/权益曲线快照序列。是 backtest 下持仓的**唯一真相源**（类比 M8 `AccountPort` 角色）。 |
| S5 | **Simulation Account** | 新建 `xpr/adapters/backtest/simulation_account.py`：**实现 `AccountPort` 接口**（对应 AccountPort docstring"回测模拟账户"），委托 `PositionLedger` + 起始 `Balance` 满足 5 方法；`get_all_positions` 返回账本当前持仓。 |
| S6 | **Backtest Runner** | 新建 `xpr/use_cases/backtest/backtest_runner.py`（**回测执行编排器**：负责回测执行生命周期，由 CLI/测试驱动）：在 `BACKTEST` 模式下替代 `return`，装配 backtest 栈（S1/S2/S5）+ 复用 `StrategyRunner` + 复用 `TradingEngine`（注入 backtest 端口 + 复用 `RiskPort`/`FundSafetyContext`/`Repository`/`Notification`/`EventStore`），驱动历史回放至流耗尽，收集 **Trade Ledger**（成交序列）+ **Equity Curve**（权益快照序列）。 |
| S7 | **Performance Metrics** | 新建 `xpr/use_cases/backtest/metrics.py`：由 Trade Ledger + Equity Curve 计算绩效指标（见 §3.5，仅计算型，不含优化）。 |
| S8 | **组合根接线（扩展 ADR-016）** | `ApplicationBootstrap.start()` 的 `BACKTEST` 分支由 `return` 改为：注册 `HistoricalMarketDataPort`(`MarketDataPort`) + `SimulationBroker`(`OrderPort`) + `SimulationAccount`(`AccountPort`) + `StrategyRunner` + `TradingEngine`（backtest 注入）。**仍不注册任何 OKX 适配器**（ADR-016 红线不变，仅把"空 return"替换为"backtest 端口注册"，与 ADR-016 预留完全一致）。 |
| S9 | **测试 + 文档** | 以合成历史 `Candle` 序列驱动 backtest，断言：Signal 经 M8 闭环 → SimulationBroker 撮合 → PositionLedger 更新 → Metrics 输出；更新 CHANGELOG；按 §7 决定是否新增 ADR-019（Backtest Execution Boundary）。 |

### EXCLUDES（明确禁止，防范围蔓延）

| ID | 禁止项 |
| --- | --- |
| E1 | **不修改 `StrategyRunner`**（M9 已冻结）：backtest 经 `HistoricalMarketDataPort` 复用同一份策略代码，证明"无策略漂移"。 |
| E2 | **不修改领域 `Signal`**（`xpr/domain/strategy/signal.py`）：沿用 ADR-018 D2 最小契约。 |
| E3 | **不修改 `xpr/domain/`**（G-1）：`Position`/`Order`/`OrderRequest` 等仅消费；新类型落 `use_cases/backtest` + `adapters/backtest`。 |
| E4 | **不修改 `TradingEngine`**（M8 已冻结）：backtest 经依赖注入换端口实现，不改引擎代码（ADR-017 边界）。 |
| E5 | **不引入实时交易依赖**：`xpr/adapters/backtest/` 零 `import xpr.adapters.okx` / 零 `aiohttp` / 零 `websocket`；grep 门禁确认。 |
| E6 | **不新增 `RuntimeMode` 枚举**（保持 ADR-005）。 |
| E7 | **不做 Portfolio Accounting 迁移**：`domain/portfolio/` 仍为**未来**包（M11/M14），M10 仅在应用层 `PositionLedger` 维护模拟账本，不建 portfolio domain 聚合。 |
| E8 | **不引入预测型/优化型能力**：Sharpe **优化** / 参数搜索 / 遗传算法 / ML 预测器 / 策略市场 / 多策略组合管理（属 M11/M12，DP-7 显式排除）。基础 Sharpe **比率计算**作为指标允许（非优化）。 |
| E9 | **不引入 Vault / 改 `SecretProvider`**（backtest 无凭证需求，沿用 M6 抽象 seam）。 |
| E10 | **不做撮合随机化**：回测必须确定性（同输入同输出），禁止随机数/实时时钟；滑点模型默认关闭，如需引入须显式可配置且可关闭。 |

### 已证实资产（直接复用，不重造）

| 资产 | 位置 | 状态 |
| --- | --- | --- |
| `StrategyRunner` | `xpr/use_cases/strategy/runner.py` | ✅ M9 冻结，backtest 复用 |
| `TradingEngine.on_signal` / `RiskGate` / `PositionTracker` / `FundSafetyContext` | `xpr/use_cases/trading/` | ✅ M8 闭环，backtest 复用（注入换端口） |
| `Signal` / `Candle` / `OrderRequest` / `Order` / `Position` | `xpr/domain/` | ✅ 冻结，只读消费 |
| `MarketDataPort` / `OrderPort` / `AccountPort` | `xpr/ports/` | ✅ 接口稳定，backtest 提供新实现 |
| `SizingRule` | `xpr/domain/strategy/sizing.py` | ✅ 纯逻辑，`OrderIntent.from_signal` 已消费 |
| `RiskPort` / `RepositoryPort` / `EventStorePort` / `NotificationPort` | `xpr/ports/` | ✅ M8 已用，backtest 复用最小内存实现 |
| `ApplicationBootstrap` | `xpr/entry/bootstrap.py` | ✅ 扩展 BACKTEST 分支（ADR-016 预留） |

---

## 2. 回测系统拓扑与生命周期

```
                        [ Historical MarketDataPort (M10, S1) ]
                                 回放历史 K 线（AsyncIterator[Candle]）
                                        │
                                        │ subscribe_candles(symbol, M15) + (symbol, H1)
                                        │ stream_candles() → 按时间升序 yield
                                        ▼
   ┌──────────────────── StrategyRunner (M9 复用, 零修改) ────────────────────┐
   │  双周期滚动窗口 → 指标 → 趋势模型 → SignalGenerator → engine.on_signal   │
   │  （NEUTRAL / 零强度 静默抑制，与 PAPER/LIVE 完全一致）                    │
   └──────────────────────────────────────────────────────────────────────────┘
                                        │  Signal（领域契约，不变）
                                        ▼
   ┌──────────── TradingEngine.on_signal (M8 复用, 零修改) ──────────────────┐
   │  OrderIntent → RiskGate(CircuitBreaker+RiskRule+FundSafetyContext)      │
   │        │ PASS                                                          │
   │        ▼                                                               │
   │  OrderPort.place_order(request)  ── 执行侧替换为 ↓                      │
   └──────────────────────────────────────────────────────────────────────────┘
                                        │
                                        ▼
        ┌────────── Simulation Broker (M10, S2 实现 OrderPort) ──────────┐
        │  S3 Matching Engine（确定性撮合，事件时间=Candle.timestamp）    │
        │        │ fill                                                  │
        │        ▼                                                       │
        │  Fee Calculation（taker/maker 费率，可配置）                    │
        │        │                                                       │
        │        ▼                                                       │
        │  Position Ledger(S4, 应用层) apply_fill → 更新 Position        │
        │        │ 快照                                                  │
        │        ▼                                                       │
        │  Equity Curve（权益快照序列）                                  │
        └────────────────────────────────────────────────────────────────┘
                                        │
                                        ▼
        Simulation Account (S5 实现 AccountPort)：委托 PositionLedger + 起始 Balance
        PositionTracker (M8) 周期对账 → SimulationAccount.get_all_positions（模拟持仓）

   Backtest Runner (S6)：驱动 stream_candles 至流耗尽 → 收集 Trade Ledger + Equity Curve
        │
        ▼
   Metrics (S7)：total return / win rate / max drawdown / profit factor / 基础 Sharpe
```

**生命周期（Backtest Runner，应用层）**：

- `async def run(self) -> BacktestReport`：
  1. 构造 `HistoricalMarketDataAdapter`（加载历史 K 线，按 symbol+interval 切片双周期）。
  2. 构造 `SimulationBroker` + `PositionLedger` + `SimulationAccount`（起始 `Balance`）。
  3. 从组合根/DI 取得或构造 `TradingEngine`（注入 backtest 端口 + 复用 `RiskPort`/`FundSafetyContext`/`Repository`/`Notification`/`EventStore`）。
  4. 构造 `StrategyRunner(market=hist_adapter, engine=engine, config=strategy_config)`。
  5. `await engine.start()`（后台对账将读 `SimulationAccount`，安全）→ `await runner.start()`（驱动回放）。
  6. 回放耗尽（`stream_candles` 结束）→ `await runner.stop()` → `await engine.stop()`。
  7. 收集 Trade Ledger（来自 `SimulationBroker`/`EventStore`）+ Equity Curve（来自 `PositionLedger`）→ `Metrics.compute()` → 返回 `BacktestReport`。
- 确定性：全程无实时时钟，事件时间取 `Candle.timestamp` / `Order` 成交时间；同输入 → 同 `BacktestReport`。

---

## 3. 内核冻结细节

### 3.1 端口实现映射（D2，关键设计）

| 端口（M8 已定义） | PAPER/LIVE 实现 | **BACKTEST 实现（M10 新增）** | 依据 |
| --- | --- | --- | --- |
| `MarketDataPort` | `OKXMarketDataAdapter`（WS+REST） | `HistoricalMarketDataAdapter`（回放，S1） | ADR-018 D5 衔接点 |
| `OrderPort` | `OKXRestClient` | `SimulationBroker`（S2，撮合+费） | **OrderPort docstring 明示"回测模拟撮合器"** |
| `AccountPort` | `OKXRestClient` | `SimulationAccount`（S5，委托 PositionLedger） | **AccountPort docstring 明示"回测模拟账户"** |

> 此映射使 M8 `TradingEngine` 与 M9 `StrategyRunner` **零修改**即运行于回测——只需在组合根注入不同端口实现。这正是 ADR-018 D5"只替换执行侧"的精确落地，也是 ADR-016"BACKTEST 下注册独立 Backtest 端口"的兑现。

### 3.2 Historical MarketData Adapter（S1）

```python
class HistoricalMarketDataAdapter(MarketDataPort):
    def __init__(self, candles: Mapping[CandleInterval, Sequence[Candle]]) -> None:
        # 预存 15m / 1h 历史 K 线（按 timestamp 升序）
        ...

    async def fetch_historical_candles(self, symbol, interval, start, end) -> list[Candle]:
        # 按窗口过滤 + 升序返回（对齐 OKXMarketDataAdapter 语义）
        ...

    def stream_candles(self) -> AsyncIterator[Candle]:
        # 按时间升序逐个 yield 双周期合并后的 K 线（事件驱动回放）
        ...
    # subscribe_candles / unsubscribe_candles：回放场景下为 fire-and-forget no-op（或记录订阅周期）
```

- 数据来源：DB（M4 资源）或文件；**绝不**连接 OKX。
- `stream_candles` **必须按 event timestamp 全局升序**产出全部 K 线（双周期混合为单一升序流，不区分先后）（双周期混合为单一升序流，不区分先后）。**Adapter 不负责解释周期关系**——`StrategyRunner` 自行按 `Candle.interval` 维护各周期滚动窗口（与实盘 WS 多周期订阅语义一致）。

### 3.3 Simulation Broker + Matching Engine（S2/S3）

> **冻结修订（Step 10.2，DP-8/DP-9/DP-10）**：`SimulationBroker` 不再直接持有 `PositionLedger`（应用层），改为依赖 `PositionLedgerPort`（端口层，DP-10）；当前回放价由 `BacktestRunner` 经 `update_market()` 注入（DP-8）；撮合协作者类型化为 `MatchingEngineProtocol`（本地协议，DP-9）。详见 §14。

```python
class SimulationBroker(OrderPort):
    def __init__(self, ledger: PositionLedgerPort, matcher: MatchingEngineProtocol,
                 *, fee_rate: Decimal = Decimal("0.0005"),
                 slippage: Decimal = Decimal("0")) -> None:
        # DP-10: ledger 为端口抽象（implements by PositionLedger，use_cases 层）
        # DP-9:  matcher 为本地协议（10.3 MatchingEngine 实现）
        # fee_rate 默认 taker 5bps；slippage 默认 0（DP-7 确定性要求）
        self._current_price: Price | None = None
        self._current_ts: Timestamp | None = None
        ...

    def update_market(self, price: Price, timestamp: Timestamp) -> None:
        # DP-8: 由 BacktestRunner 每根 K 线注入当前回放价与事件时间戳
        # fill.timestamp 统一取 candle.close_time，禁止 datetime.now()/time.time()
        self._current_price = price
        self._current_ts = timestamp

    async def place_order(self, request: OrderRequest) -> Result[Order, AdapterError]:
        # 1) 取"当前回放价格"（DP-8 注入的当前 Candle.close）
        #    无价 → Failure(AdapterError("market price unavailable"))
        # 2) matcher.match(request, current_price, slippage) → fill(s)   # DP-9
        # 3) 扣手续费；ledger.apply_fill(fill) 更新 Position            # DP-10
        # 4) 构造 domain Order（status=FILLED），返回 Success(Order)
        ...
    # cancel_order / get_order_status / get_order / get_active_orders：基于内部订单表
```

- 撮合确定性：市价单以"当前回放 K 线收盘价 + slippage"成交；限价单以触及价成交（不成交则挂起，后续 K 线检测）。
- 禁止随机：滑点模型默认关闭（E10）；如需开启须显式可配置且默认 0。
- 复用 domain `Order` / `OrderRequest.validate()`（不改动 domain）。

### 3.4 Position Ledger（S4，模拟持仓账本）

```python
class PositionLedger:
    """应用层模拟持仓账本——backtest 下持仓唯一真相源（类比 M8 AccountPort 角色）。"""

    def apply_fill(self, fill: Fill) -> Position:
        # 消费 fill → 更新 Position（复用 domain Position，只读构造）
        # 维护 size / entry_price / margin / unrealized_pnl / liquidation_price
        ...

    def snapshot(self) -> EquityPoint:
        # 产出权益快照（balance + unrealized_pnl + equity），供 Equity Curve
        ...

    def equity_curve(self) -> list[EquityPoint]: ...
    def trades(self) -> list[Trade]: ...   # Trade Ledger（成交序列）
```

- `PositionLedger` 是应用层**模拟状态唯一真相源**（类比 M8 `AccountPort` 角色，而非投影）。
- Backtest 下 `PositionTracker` 行为保持 **M8 原契约不变**：实际账户状态唯一来源为 `SimulationAccount → PositionLedger`；`PositionTracker` 仅消费 `AccountPort`（周期对账读 `get_all_positions`），**不**与本账本双写。

### 3.5 Performance Metrics（S7，仅计算型）

由 `PositionLedger.trades()`（Trade Ledger）+ `PositionLedger.equity_curve()` 计算：

| 指标 | 说明 | 范围 |
| --- | --- | --- |
| `total_return` | 期末权益 / 期初权益 − 1 | ✅ M10 |
| `trade_count` / `win_rate` | 成交笔数 / 盈利占比 | ✅ M10 |
| `max_drawdown` | 权益曲线最大回撤（%） | ✅ M10 |
| `profit_factor` | 总盈利 / 总亏损 | ✅ M10 |
| `sharpe_ratio`（基础） | 由权益曲线逐期收益计算年化 Sharpe **比率** | ✅ M10（仅计算，非优化） |

**禁止（属 M11/M12，DP-7）**：Sharpe/参数**优化**、网格搜索、遗传算法、ML 预测器、策略市场、多策略组合再平衡。

### 3.6 风险一致性（D7）

backtest 下 `RiskGate` + `FundSafetyContext` + `CircuitBreaker` **仍生效**（复用 M8 闭环，注入不改动）。
理由：真实风控约束须贯穿回测，否则回测收益会因"无风控假象"而虚高（过拟合陷阱）。这即"**只替换 execution side**"的精确含义——风控/资金安全轴不变，仅把"下单→真实交易所"换成"下单→模拟撮合"。

---

## 4. 组合根接线（S8，扩展 ADR-016）

`xpr/entry/bootstrap.py` 的 `start()`：原 `BACKTEST` 分支 `return` 改为注册 backtest 栈（与 ADR-016 预留一致，**不违反**其"禁止 OKX 组合"红线）：

```python
if self._mode is RuntimeMode.BACKTEST:
    # ADR-016 扩展：注册独立 Backtest 端口（无 OKX / 无网络）
    hist_adapter = HistoricalMarketDataAdapter(load_candles(...))
    ledger = PositionLedger(starting_balance=...)
    sim_broker = SimulationBroker(ledger, fee_rate=...)
    sim_account = SimulationAccount(ledger, starting_balance=...)
    self._container.register(MarketDataPort, hist_adapter)
    self._container.register(OrderPort, sim_broker)
    self._container.register(AccountPort, sim_account)
    # 引擎 + 策略以 backtest 端口注入（同 M8/M9 构造，不改代码）
    engine = TradingEngine(order=sim_broker, market=hist_adapter, account=sim_account, ...)
    self._container.register(TradingEngine, engine)
    # StrategyRunner 复用 M9 构造（market=hist_adapter）
    runner = StrategyRunner(market=hist_adapter, engine=engine, config=strategy_config)
    self._container.register(StrategyRunner, runner)
    return   # 注意：此处 return 仍在 OKX 装配之前，ADR-016 红线保持
```

- 红线保持：`BACKTEST` 下**绝不**构造 `OKXRestClient` / `OKXWebSocketClient` / `Signer` / `aiohttp session`（ADR-016）。
- `PAPER`/`LIVE` 分支：保持不变（OKX 三端口 + StrategyRunner + TradingEngine，M8/M9 已冻结）。
- **职责分离（冻结，修正 3）**：`ApplicationBootstrap` **仅负责依赖装配**（注册 backtest 端口 + 引擎 + runner）；**回测执行生命周期由 `BacktestRunner.run()` 拥有**（驱动回放、收集产物、产出报告）。Bootstrap 不得变成业务调度器。
- `xpr/adapters/backtest/__init__.py` 旧注释"M12 填充"在 10.1 实现时同步改为"M10 实现"，消除排期冲突。

---

## 5. Safety / Determinism（最高优先级）

| 检查 | 要求 |
| --- | --- |
| 执行侧隔离 | backtest 适配器零 `import xpr.adapters.okx` / 零 `aiohttp` / 零 `websocket`（E5，grep 门禁） |
| 确定性 | 同输入 → 同输出；无随机源（除可配置且默认关闭的滑点）、无实时时钟；事件时间取 K 线时间戳 |
| 风控贯穿 | 回测仍经 `RiskGate` + `FundSafetyContext` + `CircuitBreaker`（D7），不得旁路 |
| 无凭证 | backtest 无 `SecretProvider` 需求（E9）；组合根在 BACKTEST 下不读取 OKX 凭证 |
| 域冻结 | `git diff xpr/domain/` 为空（E3）；`StrategyRunner`/`TradingEngine`/`Signal` 零修改（E1/E2/E4） |

---

## 6. Acceptance Criteria

| ID | 验收标准 | 验证方式 |
| --- | --- | --- |
| AC1 | **执行侧替换**：BACKTEST 下注册 `HistoricalMarketDataPort`(`MarketDataPort`) + `SimulationBroker`(`OrderPort`) + `SimulationAccount`(`AccountPort`)；**不注册任何 OKX 适配器**（`grep -rn "xpr.adapters.okx" xpr/adapters/backtest/` = 0） | 集成测试 + grep 门禁 |
| AC2 | **策略复用零漂移**：同一份 `StrategyRunner` 在 PAPER/LIVE（实盘行情）与 BACKTEST（历史行情）下运行，代码不依赖 `RuntimeMode` 分支判断 | 单元/集成测试（同 Runner 双模式） |
| AC3 | **闭环复用**：Signal 经 `TradingEngine.on_signal` → `RiskGate` → `SimulationBroker.place_order`（mock/真实断言调用链），无旁路 | 集成测试（合成历史 K 线） |
| AC4 | **Domain Freeze**：`git diff xpr/domain/` 为空；`StrategyRunner`/`TradingEngine`/`Signal` 字节级未改（E1/E2/E3/E4） | CI diff 门禁 + 代码评审 |
| AC5 | **端口完整性**：`SimulationBroker` 实现 `OrderPort` 5 方法；`SimulationAccount` 实现 `AccountPort` 5 方法；`HistoricalMarketDataAdapter` 实现 `MarketDataPort` 订阅/流/历史方法 | 类型检查 + 单测 |
| AC6 | **回测产物**：输出 `BacktestReport` 含 Trade Ledger（每笔成交）+ Equity Curve（权益快照）+ Metrics（§3.5 全部指标） | 集成测试断言字段 |
| AC7 | **确定性**：同一历史输入两次运行 → `BacktestReport` 逐字段相等 | 集成测试（双跑比对） |
| AC8 | **风控贯穿**：注入触发熔断/重复下单的 `client_order_id` → backtest 不下单（复用 M8 AC3/AC5 行为） | 集成测试 |
| AC9 | **import-linter**：`use_cases/backtest` 仅依赖 domain+ports（+stdlib）；`adapters/backtest` 仅依赖 ports+domain（+stdlib）；无 `entry`/`infrastructure` 反向依赖 | import-linter 4 KEPT |
| AC10 | **全量门禁**：ruff 0 / mypy --strict 0 / import-linter 4 KEPT / pytest 全绿 / 覆盖率 ≥90% | CI |
| AC11 | **无预测型能力**：grep 确认无 `genetic`/`optimizer`/`parameter_search`/`ml_predict` 等优化型符号落入 M10（E8） | grep 门禁 |

---

## 7. ADR 决策

- **新增 ADR-019（已裁决 ✅）**：*Backtest Execution Boundary*（回测执行边界）。
  - 决策：① M10 复用 M8 `TradingEngine.on_signal` 闭环与 M9 `StrategyRunner`，**仅将执行侧端口实现替换为 backtest 变体**（SimulationBroker=OrderPort / SimulationAccount=AccountPort / HistoricalMarketDataAdapter=MarketDataPort），不修改策略层/交易核心/domain；② 回测须确定性（无随机/无实时时钟）；③ 风控/资金安全轴贯穿回测（D7）；④ 绩效指标仅计算型，优化/搜索/ML 属 M11/M12（DP-7）。
  - 与既有 ADR 关系：ADR-005（RuntimeMode）/ ADR-016（组合根门控，BACKTEST 注册 backtest 端口）/ ADR-017（TradingEngine 职责边界，引擎零改）/ ADR-018（策略层边界 + D5 将 matcher/simulator/portfolio 划归 M10）共同构成「策略 → 信号 → 执行 → 回测验证」完整职责链。
- 不新增运行模式枚举（ADR-005 足够）。

---

## 8. 治理纪律（沿用 M5–M9）

| # | 纪律 | 依据 |
| --- | --- | --- |
| G-1 | **Domain 层只读（默认）**：M10 新类型落 `use_cases/backtest` + `adapters/backtest`；domain 改动须走 CDC 闸口 | `domain-frozen-v1.0` |
| G-2 | 不引入预测型抽象/优化；仅做已证实需要的回测闭环（无参数搜索/ML） | `ADR-012` + DP-7 |
| G-3 | 遵循 AI 红线（无 demo / 无 TODO / 分层 / 不硬编码密钥 / 不静默吞异常） | `00_AI_DEVELOPMENT_SPEC.md` |
| G-4 | `use_cases`/`adapters` 仅依赖 `ports`/`domain`（+stdlib），反之禁止 | import-linter |
| G-5 | 每个子步：编码 → ruff → mypy → import-linter → pytest → commit → tag | 项目纪律 |

---

## 9. 执行顺序（CDC Review PASS → Freeze 后）

```
Step 10.0  架构复核 PASS → 冻结契约，打 m10-start-v1.0        ← 含 DP-1~DP-7 决策落地
   ↓
Step 10.1  xpr/adapters/backtest/historical_market_data.py (S1, MarketDataPort 回放)
   ↓
Step 10.2  xpr/adapters/backtest/simulation_broker.py (S2, OrderPort 模拟撮合)
   ↓
Step 10.3  xpr/adapters/backtest/matching.py (S3, 确定性撮合)
   ↓
Step 10.4  xpr/use_cases/backtest/position_ledger.py (S4) + simulation_account.py (S5, AccountPort)
   ↓
Step 10.5  xpr/use_cases/backtest/backtest_runner.py (S6, 编排 + 历史回放驱动)
   ↓
Step 10.6  xpr/use_cases/backtest/metrics.py (S7, 绩效指标)
   ↓
Step 10.7  组合根接线：bootstrap.start() BACKTEST 分支注册 backtest 栈 (S8)
   ↓
Step 10.8  ADR-019（新增）+ CHANGELOG
   ↓
Step 10.9  全量门禁 (ruff / mypy / import-linter / pytest / coverage / AC1-AC11)
   ↓
Step 10.10 commit + tag m10-step10-complete-v1.0
```

---

## 10. 冻结闸口勾选（提交 `m10-start-v1.0` 前由复核确认）

- [x] §1 INCLUDES/EXCLUDES 已确认，无范围蔓延（尤其 E1/E2/E3/E4 不复用代码改动、E5 零 OKX 依赖、E7 不建 portfolio domain、E8 无优化型能力）
- [x] §0 「Domain Freeze」约束被接受（新类型落 `use_cases/backtest` + `adapters/backtest`）
- [x] §3.1 端口实现映射被接受（SimulationBroker=OrderPort / SimulationAccount=AccountPort / HistoricalMarketDataAdapter=MarketDataPort，依据端口 docstring + ADR-016/018）
- [x] §3.6 风控贯穿（D7）被接受（回测仍经 RiskGate + FundSafetyContext + CircuitBreaker）
- [x] §4 组合根 BACKTEST 分支改动被接受（替代 `return` 注册 backtest 端口，ADR-016 红线不变）
- [x] §6 AC1–AC11 被接受
- [x] §7 ADR-019 草案被接受（已裁决 ✅ 新增）
- [x] 用户架构复核 PASS（Step 10.0 CDC Review PASS，2026-07-28）

---

## 11. 待复核决策点（DP，非预测型，仅冻结边界）

### DP-1：回测是否复用 `TradingEngine` 还是另写引擎
- 推荐：**复用 `TradingEngine.on_signal`**（依赖注入 backtest 端口），不另写回测引擎。依据：ADR-017（引擎职责边界）、ADR-018 D5（只替换执行侧）、OrderPort/AccountPort docstring 早已预留"回测模拟"实现。避免双引擎漂移。
- 裁定：**✅ 采纳**——复用 `TradingEngine.on_signal`，禁止新增 `BacktestEngine`；保持唯一交易闭环（Signal → TradingEngine → OrderPort 实现），避免双引擎维护漂移。

### DP-2：`PositionLedger` 是否实现 `AccountPort`，还是另写 `SimulationAccount`
- 推荐：`PositionLedger`（应用层模拟账本）作为真相源；`SimulationAccount`（适配器）**实现 `AccountPort`** 委托账本（保持"适配器实现端口"分层，import-linter 合规）。
- 裁定：**✅ 采纳**——`PositionLedger`（应用层模拟状态真相源）为真相源，`SimulationAccount`（适配器）**实现 `AccountPort`** 委托账本；禁止 `SimulationAccount` 自维护 Position（否则 AccountPort 吞掉业务状态）。

### DP-3：撮合价格基准
- 推荐：市价单以"当前回放 K 线 `close`"成交（事件时间语义）；限价单以触及价。滑点默认 0（E10 确定性）。
- 裁定：**✅ 采纳**（加冻结限制）——市价单 fill=当前 `Candle.close`+slippage（默认 0）；限价单 Long 当 `candle.low<=limit`、Short 当 `candle.high>=limit` 成交。**禁止** order book replay / depth matching / maker queue / partial fill simulation（属未来 Execution Simulation，非本 Backtest Contract）。

### DP-4：回测入口形态
- 推荐：`BacktestRunner.run()` 为显式编排函数（非常驻服务）；由 CLI 子命令或测试驱动，不进入 `ApplicationBootstrap` 常驻生命周期（避免与 PAPER/LIVE 常驻混淆）。
- 裁定：**✅ 采纳**——`BacktestRunner.run()` 为唯一回测入口，**不进入** `ApplicationBootstrap.start()` 常驻生命周期；Bootstrap 仅负责依赖装配（注册 runner），BacktestRunner 负责执行生命周期（CLI/测试驱动）。

### DP-5：Trade Ledger / Equity Curve 数据源
- 推荐：Trade Ledger 由 `PositionLedger.trades()` 提供；Equity Curve 由 `PositionLedger.equity_curve()` 提供；同时经 `EventStorePort` 落审计（复用 M8 事件流）。Metrics 消费二者。
- 裁定：**✅ 采纳**——Trade Ledger 由 `PositionLedger.trades()`、Equity Curve 由 `PositionLedger.equity_curve()` 提供；Metrics 只读消费二者，禁止 Metrics 自读 Position/Order/Account。保持 `State → Ledger → Metrics` 单向。

### DP-6：`domain/portfolio/` 是否本轮引入
- 推荐：**不引入**（E7）。M10 仅在应用层 `PositionLedger` 维护模拟账本；portfolio 聚合（资金曲线/多标的组合）留待 M11/M14。
- 裁定：**✅ 不引入**——`xpr/domain/portfolio/` 本轮不建；M10 仅在应用层 `PositionLedger` 维护模拟账本。portfolio 聚合留 M11 Portfolio Analysis / M14 Portfolio Domain。

### DP-7：绩效指标范围
- 推荐：仅计算型（§3.5）；**明确排除** Sharpe 优化 / 参数搜索 / 遗传 / ML / 策略市场 / 多策略组合（M11/M12）。
- 裁定：**✅ 采纳排除**——仅计算型（§3.5）；明确禁止 optimizer / parameter_search / grid_search / genetic / ml_predictor / strategy discovery（属 M11/M12）。

---

## 12. 沿用技术债与观察

- **OBS-M10-01（排期偏差）**：`xpr/adapters/backtest/__init__.py` 旧注释写"M12 填充"，但当前指令将回测提前到 M10（策略层 M9 之后才能回测，逻辑更合理）。实现 10.1 时同步将该注释改为"M10 实现"，消除排期冲突。
- **OBS-M10-02（历史数据来源）**：`HistoricalMarketDataAdapter` 的数据加载器（DB/文件）依赖 M4 资源；M10 先支持最小内存/文件注入，真实 DB 接入留待 M10 后续或 M14 数据管线。
- **TECH-DEBT-006/007**：沿用（M15/M14+ 处理），M10 不改。
- **OBS-002**：RuntimeMode 枚举扩展压力；保持 ADR-005，M10 不引入新枚举。

---

## 13. 冻结记录（Freeze Record — Step 10.0）

- **冻结日期**：2026-07-28
- **复核结论**：CDC Review **PASS** ✅（用户架构复核）
- **基底 tag**：`m9-step9-complete-v1.0`（0155804）
- **本步 tag**：`m10-start-v1.0`

### DP 裁决汇总（全部采纳/不引入）

| DP | 议题 | 裁决 |
| --- | --- | --- |
| DP-1 | 复用 `TradingEngine` 还是另写引擎 | ✅ 复用 `TradingEngine.on_signal`，禁止 `BacktestEngine`；唯一交易闭环 |
| DP-2 | `PositionLedger` vs `SimulationAccount` | ✅ `PositionLedger`（应用层真相源）+ `SimulationAccount`（实现 `AccountPort` 委托账本）；禁自维护 Position |
| DP-3 | 撮合价格规则 | ✅ 采纳 + **冻结限制**：市价=close+slippage(0)；限价触及成交；**禁止** order book replay / depth matching / maker queue / partial fill |
| DP-4 | 回测入口形态 | ✅ `BacktestRunner.run()` 唯一入口；不进 `ApplicationBootstrap` 常驻生命周期 |
| DP-5 | Trade Ledger / Equity Curve 数据源 | ✅ 均来自 `PositionLedger`；Metrics 只读消费；`State → Ledger → Metrics` 单向 |
| DP-6 | `domain/portfolio` 是否引入 | ✅ **不引入**；M10 仅应用层 `PositionLedger`；portfolio 留 M11/M14 |
| DP-7 | 绩效指标范围 | ✅ 仅计算型；**禁止** optimizer / parameter_search / grid_search / genetic / ml_predictor / strategy discovery（M11/M12） |

### 文字修正（本次 Freeze 落实）

- **修正 1（§3.2 stream 顺序）**：`stream_candles` 必须按 **event timestamp 全局升序**产出全部 K 线（双周期混合单流）；**Adapter 不解释周期关系**，`StrategyRunner` 自行按 `Candle.interval` 维护滚动窗口。
- **修正 2（§3.4 PositionTracker 表述）**：Backtest 下 `PositionTracker` 行为保持 **M8 原契约**；实际账户状态唯一来源 `SimulationAccount → PositionLedger`；`PositionTracker` 仅消费 `AccountPort`，**不**与账本双写。
- **修正 3（§4 职责分离）**：`ApplicationBootstrap` **仅负责依赖装配**；回测执行生命周期由 `BacktestRunner.run()` 拥有，Bootstrap 不得变成业务调度器。

### 新增 ADR

- **ADR-019**：*Backtest Execution Boundary*（回测执行边界）—— 固化「复用 M8/M9 闭环、仅替换执行侧端口实现、回测确定性、风控贯穿、绩效仅计算型」的长期架构决策。详见 `docs/adr/ADR-019-backtest-execution-boundary.md`。

---

## 14. Step 10.2 Contract Freeze（SimulationBroker 边界）

- **冻结日期**：2026-07-29
- **复核结论**：CDC Review **PASS** ✅（DP-8 / DP-9 / DP-10 全部 ACCEPT）
- **基底 tag**：`m10-step10.1-historical-market-data-v1.0`（8652340）
- **本步 tag**：`m10-step10.2-contract-v1.0`
- **伴随 ADR**：**ADR-020**（Simulation Broker Boundary，见 `docs/adr/ADR-020-simulation-broker-boundary.md`）

### 14.1 Scope Freeze（仅 Step 10.2）

| | 项 | 内容 |
| --- | --- | --- |
| IN | `xpr/adapters/backtest/simulation_broker.py` | `SimulationBroker(OrderPort)`：确定性撮合 + 手续费，写 fill 经 `PositionLedgerPort` |
| IN | `xpr/ports/ledger_port.py`（**NEW**） | `PositionLedgerPort` 抽象端口（仅 domain 类型） |
| IN | `xpr/adapters/backtest/_protocols.py`（**NEW**） | `MatchingEngineProtocol` 本地协议（DP-9） |
| IN | `tests/unit/adapters/backtest/test_simulation_broker.py` | 10.2 单测（含 `PositionLedgerPort` / `MatchingEngineProtocol` fakes） |
| EX | 改 `TradingEngine` / `StrategyRunner` / `Signal` / `OrderRequest` / `Order` / `OrderStatus` / `domain` | E1/E2/E3/E4 红线 |
| EX | 引入 OKX / aiohttp / websocket / `BacktestEngine` / `portfolio/` / optimizer | E4/E5/E7/E8 |

### 14.2 DP 裁决（全部 ACCEPT）

#### DP-8 — 当前价格注入（Current Price Injection）

- **问题**：M8/M9 全链路只产出 **MARKET 单**——`OrderIntent.from_signal` 未传 `price`，`engine._materialize` 同样 `price=None` → `OrderRequest.price=None` → `OrderType.MARKET`。故 `OrderRequest` **不含成交价**，`SimulationBroker` 无法自行取行情（否则产生 Adapter→MarketData 隐藏耦合，违反 E5/E18 分层）。
- **裁决：✅ ACCEPT**。新增：

```python
def update_market(self, price: Price, timestamp: Timestamp) -> None:
    # 由 BacktestRunner 每根 K 线调用，注入当前回放价与事件时间戳
    self._current_price = price
    self._current_ts = timestamp
```

- `place_order` 在无注入价时返回 `Failure(AdapterError("market price unavailable"))`。
- `fill.timestamp` 统一取注入的 candle `close_time`；**禁止 `datetime.now()` / `time.time()`**（E10）。
- 数据流：`HistoricalMarketDataAdapter → BacktestRunner → SimulationBroker.update_market()`。

#### DP-9 — MatchingEngineProtocol（前依赖 Protocol 化）

- **问题**：执行序 10.2 → 10.3(MatchingEngine) → 10.4(PositionLedger)。10.2 不应临时 import / 循环依赖 / 提前实现 10.3。
- **裁决：✅ ACCEPT**。新增 `xpr/adapters/backtest/_protocols.py`：

```python
class MatchingEngineProtocol(Protocol):
    def match(self, request: OrderRequest, current_price: Price,
              slippage: Decimal) -> list[Fill]: ...
```

- 10.3 `MatchingEngine` 以 duck typing 满足该协议；broker 零前依赖即可编译/测试。
- 不改变依赖方向（adapters 仅依赖 ports+domain+stdlib）。

#### DP-10 — PositionLedgerPort 分层修正（最关键）

- **问题**：原 §3.3 让 `SimulationBroker`(adapters 层) 直接持有 `PositionLedger`(use_cases 层) —— **违反 import-linter「Adapters 禁 use_cases」（4 KEPT）**，且破坏六边形依赖方向（adapters → use_cases 反向）。
- **裁决：✅ ACCEPT**。新增 `xpr/ports/ledger_port.py`：

```python
class PositionLedgerPort(ABC):
    @abstractmethod
    def apply_fill(self, fill: Fill) -> Position: ...
    @abstractmethod
    def get_position(self, symbol: Symbol) -> Position | None: ...
    @abstractmethod
    def get_all_positions(self) -> list[Position]: ...
    @abstractmethod
    def get_balance(self) -> Balance: ...
    @abstractmethod
    def get_account_summary(self) -> AccountSummary: ...
```

- `SimulationBroker`(S2) 与 `SimulationAccount`(S4/S5) 依赖 `PositionLedgerPort`（ports）；`PositionLedger`(use_cases, 10.4) **实现**该端口 → 分层合规（adapters → ports，use_cases → ports）。
- **允许进 Port**：`apply_fill` / `get_position` / `get_all_positions` / `get_balance` / `get_account_summary`。
- **禁止进 Port**：`trades()` / `equity_curve()` / `metrics()`（属 `State → Ledger → Metrics` 应用层分析能力，留 `PositionLedger` 应用层方法，供 `BacktestRunner`/`Metrics` 直消费）。
- 端口仅依赖 domain 类型（`Fill` / `Position` / `Balance` / `AccountSummary`），ports 层纯净。

### 14.3 冻结后最终架构（Step 10.2）

```
                 Signal
                    │
                    ▼
            TradingEngine
                    │
                    ▼
              OrderPort
          ┌─────────┴─────────┐
          ▼                   ▼
      OKX Adapter       SimulationBroker (S2, implements OrderPort)
                              │
                    MatchingEngineProtocol (DP-9, local)
                              │
                              ▼
                        MatchingEngine (S3, 10.3 实现)
                              │
                              ▼
                      PositionLedgerPort (DP-10, ports/ledger_port.py)
                              │
                              ▼
                      PositionLedger (S4, use_cases, 10.4 实现)
```

- Broker 只负责 `Order → Match → Fill`；不持有账户/持仓/权益状态（契合 ADR-019 Decision 4）。
- 当前价格由 `BacktestRunner` 注入（`update_market`）；不持有 `MarketDataPort` / `Candle`（DP-8）。

### 14.4 冻结记录（Freeze Record — Step 10.2）

| DP | 议题 | 裁决 |
| --- | --- | --- |
| DP-8 | 当前回放价来源 | ✅ `update_market(price, ts)` 由 BacktestRunner 注入；无价→Failure；fill.timestamp=close_time，禁实时钟 |
| DP-9 | 前依赖 Protocol | ✅ `MatchingEngineProtocol` 本地协议；10.3 duck typing 满足；broker 零前依赖 |
| DP-10 | 分层红线修正 | ✅ 新增 `PositionLedgerPort`（ports）；broker/account 依赖端口，`PositionLedger`(use_cases) 实现；禁 `trades/equity_curve/metrics` 入端口 |

- **新增文件**：`docs/adr/ADR-020-simulation-broker-boundary.md`（Step 10.2.1 一并冻结）。
- **零代码变更**：本步为契约冻结，未触及 `xpr/` 任何源码；`git diff xpr/domain/` 为空。
- **下一步**：Step 10.2.2 实现 `SimulationBroker` + `PositionLedgerPort` + `MatchingEngineProtocol`（零改 `TradingEngine`/domain）→ 门禁 → commit + tag `m10-step10.2-simulation-broker-v1.0`。

---

## 15. Step 10.3 Contract Freeze（MatchingEngine 边界）

> **状态**：✅ FROZEN（CDC Review PASS → 已打 `m10-step10.3-contract-v1.0`）
> **前置**：`m10-step10.2-simulation-broker-v1.0`（broker 已依赖 `MatchingEngineProtocol`）
> **范围**：在 ADR-020 DP-9 已冻结的 `MatchingEngineProtocol` 协议**内部**实现具体撮合类；**不引入新架构边界**，故不新增 ADR（仅落实已冻结协议）。

### 15.1 Scope Freeze（仅 Step 10.3）

| | 项 | 说明 |
| --- | --- | --- |
| IN | `xpr/adapters/backtest/matching_engine.py` | `MatchingEngine` 实现 `MatchingEngineProtocol`（duck typing，结构化子类型，无需显式 `implements`） |
| IN | `tests/unit/adapters/backtest/test_matching_engine.py` | 10.3 单测（ME-01~10） |
| EX | 改 `MatchingEngineProtocol` / `SimulationBroker` / `OrderPort` / `domain` | DP-9 / G-1 红线 |
| EX | 引入 OKX / aiohttp / websocket / `xpr.use_cases` / `xpr.ports` | E5 / AC-SB-05 |
| EX | `BacktestEngine` / `portfolio/` / order book / maker queue | E4 / E7 / DP-3 |

> 依赖约束（import-linter）：`matching_engine.py` 仅依赖 `stdlib` + `domain`（order/entities、order/value_objects、shared/types）；零 `xpr.use_cases`、零 `xpr.adapters.okx`、零 `xpr.ports`。

### 15.2 DP 裁决（全部 ACCEPT）

#### DP-11 — 限价单触发源（与协议张力的守约方案）

**冻结接口**：`match(request, current_price: Price, slippage: Decimal) -> list[Fill]` 仅提供标量 `current_price`（= candle.close，由 DP-8 `update_market` 注入），**不暴露 Candle 的 low/high**。

**裁决**：在 M10 标量价接口下，限价触发用 `current_price`（close）作代理——

| 订单类型 | 触发条件 | fill 价 |
| --- | --- | --- |
| LIMIT BUY | `Decimal(current_price) <= Decimal(limit_price)` | `limit_price` |
| LIMIT SELL | `Decimal(current_price) >= Decimal(limit_price)` | `limit_price` |

**理由**：
1. DP-8 / DP-9 均已冻结为标量 close，改 low/high 需修订 ADR-020 + 协议（重新冻结，超出 M10 范围）；
2. M8/M9 全链路只产 MARKET 单（已证实 `OrderRequest.price=None`），限价路径在 M10 **休眠**，此简化对当前回测零影响；
3. 完整 candle high/low 触发标记为**未来 Execution Simulation 增强**（需协议扩展传 Candle 或 high/low），不属于 M10。

#### DP-12 — 市价单滑点方向（默认 `slippage=Decimal("0")`）

| 方向 | fill 价 |
| --- | --- |
| BUY | `Price(Decimal(current_price) + slippage)` |
| SELL | `Price(Decimal(current_price) - slippage)` |

默认 `slippage=0` ⇒ `fill_price = close`，满足 E10 确定性。

#### DP-13 — Fill 构造规则（不负责 fee/timestamp/账户状态）

`MatchingEngine` 仅产出 `Fill` 占位构造（broker 在 `_apply_fills` 覆写 `timestamp/fee/fee_currency`）：

```python
Fill(
    trade_id=TradeId(f"sim-{client_order_id}-0"),
    order_id=ExchangeOrderId(f"sim-{client_order_id}"),   # 与 broker order.exchange_order_id 约定一致
    symbol=request.symbol,
    side=request.side,
    price=fill_price,
    quantity=request.size,
    fee=Decimal("0"),            # 占位，broker 覆写
    fee_currency="USDT",         # 占位，broker 覆写
    timestamp=Timestamp(0),       # 占位，broker 覆写
)
```

- 全量单笔成交（DP-3 禁 partial fill）：`fills` 恰 1 元素，`quantity = request.size`；
- 确定性（E10 / AC-SB-04）：`trade_id`/`order_id` 由 `request.client_order_id` 确定性派生，**禁止 `uuid4` / `datetime.now()` / `time.time()`**；
- 兜底：`request.client_order_id is None` 时 `client_order_id = ClientOrderId("backtest")`（休眠路径，保持确定性）。

#### DP-14 — 非 MARKET/LIMIT 订单类型

M10 仅 MARKET / LIMIT 为活跃类型；POST_ONLY / IOC / FOK 不在 M8/M9 产出路径。裁决：**不抛异常、不建 order book、不模拟 maker queue**——

| 类型 | 回落语义 |
| --- | --- |
| POST_ONLY | LIMIT 语义（无 maker 队列，触及即成交） |
| IOC | MARKET 语义（立即以 close±slip 成交） |
| FOK | MARKET 语义（立即以 close±slip 成交） |

记为 M10 简化（休眠路径），不实现 maker/taker 区分。

### 15.3 撮合语义总表（DP-3 / E10）

| 订单类型 | 触发 | fill 价 | 结果 |
| --- | --- | --- | --- |
| MARKET | 立即 | `close ± slippage` | 1 Fill，FILLED |
| LIMIT BUY | `close <= limit` | `limit` | 触及 1 Fill；否则 `[]`（挂起） |
| LIMIT SELL | `close >= limit` | `limit` | 触及 1 Fill；否则 `[]`（挂起） |
| POST_ONLY | 同 LIMIT | `limit` | 简化回落 |
| FOK / IOC | 同 MARKET | `close ± slippage` | 简化回落 |

**禁止**：order book replay / depth matching / maker queue / partial fill。

### 15.4 冻结后最终架构（Step 10.3）

```
                Signal
                   │
                   ▼
           TradingEngine
                   │
                   ▼
             OrderPort
                   │
         ┌─────────┴──────────┐
         ▼                    ▼
     OKX Adapter        SimulationBroker
                             │
                             ▼
                   MatchingEngineProtocol   ← ADR-020 DP-9 冻结
                             │
                             ▼
                       MatchingEngine        ← Step 10.3 实现（本步）
                             │
                             ▼
                          list[Fill]
                             │
                             ▼
                   SimulationBroker._apply_fills
                             │
                             ▼
                    PositionLedgerPort
```

### 15.5 测试验收 AC（ME-01~10）

| 编号 | 验证 |
| --- | --- |
| ME-01 | MARKET BUY 成交（fill 价=close） |
| ME-02 | MARKET SELL 成交（fill 价=close） |
| ME-03 | BUY 滑点方向（close + slip） |
| ME-04 | SELL 滑点方向（close - slip） |
| ME-05 | LIMIT BUY close-crossing 触及成交 |
| ME-06 | LIMIT SELL close-crossing 触及成交 |
| ME-07 | LIMIT 未触发返回 `[]` |
| ME-08 | 重复输入 Fill 完全一致（确定性） |
| ME-09 | 无随机 ID（无 `uuid4`） |
| ME-10 | 零 OKX / `use_cases` 依赖（grep 门禁） |

### 15.6 冻结记录（Freeze Record — Step 10.3）

| DP | 议题 | 裁决 |
| --- | --- | --- |
| DP-11 | 限价触发源 | ✅ 标量 close-crossing 代理（`close <= limit` BUY / `close >= limit` SELL）；完整 high/low 触发标记为未来增强 |
| DP-12 | 滑点方向 | ✅ BUY `close + slip` / SELL `close - slip`；默认 0 |
| DP-13 | Fill 构造 | ✅ 确定性占位构造 + broker 覆写 fee/timestamp；禁 uuid/时钟 |
| DP-14 | 非 M/L 类型 | ✅ POST_ONLY→LIMIT、IOC/FOK→MARKET 简化回落，不抛、不建 book |

- **零代码变更**：本步为契约冻结，未触及 `xpr/` 任何源码；`git diff xpr/domain/` 为空。
- **OBS-10.3-01**：`Fill` docstring 称「不可变值对象」但实际为可变 `@dataclass`（broker 依赖其可变性）。按 G-1 不改动 domain，仅作观察记录；不影响 10.3。
- **下一步**：Step 10.3.2 实现 `MatchingEngine` + `test_matching_engine.py`（零改 `SimulationBroker`/协议/domain）→ 门禁 → commit + tag `m10-step10.3-matching-engine-v1.0`。

---

## 16. Step 10.4 Contract Freeze（PositionLedger + SimulationAccount 边界）

- **冻结日期**：2026-07-29
- **复核结论**：CDC Review **PASS** ✅（DP-15 / DP-16 / DP-17 / DP-18 全部 ACCEPT）
- **基底 tag**：`m10-step10.3-matching-engine-v1.0`（c71a4dd）
- **本步 tag**：`m10-step10.4-contract-v1.0`
- **伴随 ADR**：无新增（ADR-019 / ADR-020 已覆盖；本步仅落实已冻结边界 + DP-16 mark_to_market 收敛）

### 16.1 Scope Freeze（仅 Step 10.4）

| | 项 | 内容 |
| --- | --- | --- |
| IN | `xpr/use_cases/backtest/position_ledger.py`（**NEW**） | `PositionLedger` 实现 `PositionLedgerPort`：消费 `Fill` → 维护 `Position` / `Balance` / 内部 `_fills` 历史 + `_equity_curve`；应用层方法 `trades()` / `equity_curve()` / `mark_to_market()` / `set_leverage()` |
| IN | `xpr/adapters/backtest/simulation_account.py`（**NEW**） | `SimulationAccount` 实现 `AccountPort`（async），**零状态**，委托 `PositionLedgerPort` |
| IN | `tests/unit/use_cases/backtest/test_position_ledger.py` | 10.4 单测（PL-01~12） |
| IN | `tests/unit/adapters/backtest/test_simulation_account.py` | 10.4 单测（AccountPort 委托） |
| EX | 改 `domain/` / `TradingEngine` / `StrategyRunner` / `OrderPort` / `LedgerPort` / `AccountPort` | E1/E2/E3/E4/G-1 |
| EX | 引入 OKX / aiohttp / websocket / `BacktestEngine` / `portfolio/` | E5/E4/E7 |
| EX | `trades()` / `equity_curve()` / `metrics()` 进入 `PositionLedgerPort` | DP-10 红线（应用层方法允许，端口禁止） |

### 16.2 DP 裁决（全部 ACCEPT）

#### DP-15 — PositionLedger 真相源边界
- **裁决：✅ ACCEPT**。采用单一真相源：
  ```
  PositionLedger
      +-- positions (dict[Symbol, Position])
      +-- balance   (Balance)
      +-- fills history (list[Fill], 内部)
  ```
- 允许应用层查询 `PositionLedger.trades()`（DP-5/DP-10）；**禁止** `PositionLedgerPort.trades()` / `TradeHistoryPort` / `PortfolioState`（避免状态分裂，M10 禁多状态源）。
- 理由：`Fill → PositionLedger → Position/Balance/AccountSummary` 为唯一账本链路；拆分 PositionManager/BalanceManager/TradeHistory 会制造多真相源。

#### DP-16 — 盈亏计算归属（两部分）
- **第一部分 Realized PnL：✅ ACCEPT**。平仓 = 状态突变（Position + Balance + PnL 同时改变），归 `PositionLedger.apply_fill` 计算并写入 `total`（例：LONG 100 @1.0 → close @1.2 → realized=(1.2-1.0)*100=20）。
- **第二部分 mark_to_market：⚠️ ACCEPT（收紧边界）**。允许：
  ```python
  PositionLedger.mark_to_market(price: Price, timestamp: Timestamp) -> None
  ```
  冻结边界：
  - **不产生状态事件**：禁止 `apply_mark_event()` / `PriceEvent` / `EquityEvent`；mark 只更新**派生估值状态**（`Position.unrealized_pnl` 与 `Balance.equity`）。
  - `Fill` 是交易事实，`mark_to_market` 是估值；二者**不能等价**（mark 不进入 `_fills` 历史、不触发 realized PnL）。
  - 由 `BacktestRunner` 每根 K 线与 `broker.update_market` 同步调用（同一 close 价）。

#### DP-17 — SimulationAccount 边界
- **裁决：✅ ACCEPT**。结构：
  ```
  TradingEngine → AccountPort → SimulationAccount → PositionLedgerPort → PositionLedger
  ```
- `SimulationAccount` 实现 `AccountPort` 5 async 方法，内部 `return self._ledger.<sync 方法>`，**零状态**（禁止 `self._balance` / `self._positions`）。
- 注意 `AccountPort`(async) 与 `PositionLedgerPort`(sync) 接口差异：async 方法内直接调用 sync ledger，无 await 反依赖，import-linter 合规。
- `set_leverage`：因 `PositionLedgerPort`（DP-10 冻结 5 方法）未暴露该方法，`SimulationAccount.set_leverage` 为 **accept-no-op**（见 OBS-10.4-05）；回测杠杆由构造期 `PositionLedger(leverage=...)` 固定。

#### DP-18 — 费用资金流
- **裁决：✅ ACCEPT（方案 A）**。责任切分：

  | 组件 | 职责 |
  | --- | --- |
  | `SimulationBroker` | 计算 `fill.fee = notional * fee_rate` |
  | `PositionLedger` | `apply_fill` 内 `Balance.total -= fill.fee`（应用资金变化） |
  | `Metrics` | 统计手续费 |

- 冻结：ledger **不知道** `fee_rate`、**不计算** `notional*fee_rate`；禁止 `FeeCalculator` / `AccountingEvent` / `FeeEvent`（M10 不需要）。

### 16.3 冻结观察（OBS-10.4-01~05）

- **OBS-10.4-01（单位陷阱，接受）**：统一以 `Fill.notional_value = price × quantity` 为 M10 ledger 计算基准；**不调用** `Position.notional_value`（其含 `CONTRACT_VALUE=100` 合约乘数），避免 margin/PnL ×100 错位。记录：M10 不模拟真实 OKX 合约乘数；未来 M11+ 若需则新增 `ContractSpecification`（禁止预测型设计）。
- **OBS-10.4-02（接受）**：保持 `Position.liquidation_price = None`（M10 不模拟 maintenance margin / liquidation engine / ADL / bankruptcy price）。
- **OBS-10.4-03（接受）**：`PositionLedger(leverage=1)` 默认（保守全保证金）；`set_leverage` 仅影响**未来** fill，不回溯历史仓位。
- **OBS-10.4-04（mark_to_market 多标的语义）**：`mark_to_market(price, ts)` 以 2 参数签名标记**所有开仓** `unrealized_pnl`。M10 单标的（XRP-USDT-SWAP）下正确；多标的需 symbol 参数属未来增强。
- **OBS-10.4-05（set_leverage 门禁）**：因 `PositionLedgerPort` 冻结为 5 方法（DP-10），`SimulationAccount` 不可经端口设置杠杆 → `set_leverage` 为 accept-no-op（不报错）。`PositionLedger.set_leverage`（应用层方法）仍可被 `BacktestRunner`（持具体 ledger）调用。

### 16.4 资金流模型（Balance Mutation，冻结）

```
初始: Balance(total=T0, available=T0, frozen=0, equity=T0)
开仓 fill:  margin = notional / leverage
            frozen += margin
            total  -= fee
            available = total - frozen
平仓 fill:  realized = 方向化(closed_qty × (exit − entry))
            total += realized − fee
            frozen -= 释放保证金(按比例)
            available = total − frozen
mark:       Position.unrealized_pnl = 方向化(price − entry) × size
            Balance.equity = total + Σ open.unrealized_pnl
```

### 16.5 冻结记录（Freeze Record — Step 10.4）

| DP | 议题 | 裁决 |
| --- | --- | --- |
| DP-15 | 真相源边界 | ✅ 单一真相源（positions+balance+_fills）；禁 TradeHistoryPort/PortfolioState |
| DP-16 | 盈亏归属 | ✅ realized 归 ledger；⚠️ mark_to_market 仅派生估值，不产生事件 |
| DP-17 | SimulationAccount | ✅ AccountPort facade，零状态；set_leverage 经端口不可达→no-op |
| DP-18 | 费用资金流 | ✅ 方案 A：broker 算 fee，ledger 扣 fee；禁 FeeCalculator/事件 |

- **零代码变更**：本步为契约冻结，未触及 `xpr/` 任何源码；`git diff xpr/domain/` 为空。
- **下一步**：Step 10.4.2 实现 `PositionLedger` + `SimulationAccount` + 单测（零改 `domain`/`Broker`/`MatchingEngine`/`TradingEngine`）→ 门禁 → commit + tag `m10-step10.4-position-ledger-v1.0`。

---

## 17. Step 10.5 Contract Freeze（BacktestRunner 生命周期编排器）

- **冻结日期**：2026-07-29
- **复核结论**：CDC Review **PASS** ✅（DP-19 / DP-20 / DP-21 / DP-22 / DP-23 / DP-24 / DP-25 全部 ACCEPT）
- **基底 tag**：`m10-step10.4-position-ledger-v1.0`（46c7319）
- **本步 tag**：`m10-step10.5-contract-v1.0`
- **伴随 ADR**：无新增（ADR-019 / ADR-020 已覆盖；本步落实「编排器不演化成策略/撮合/风控/账户/存储」边界）

### 17.1 Scope Freeze（仅 Step 10.5）

| | 项 | 内容 |
| --- | --- | --- |
| IN | `xpr/use_cases/backtest/backtest_runner.py`（**NEW**） | `BacktestRunner` — 回测生命周期编排器；`run()` 唯一回测入口 |
| IN | `xpr/use_cases/backtest/_protocols.py`（**NEW**） | `PriceFeedProtocol`（结构协议，DP-25） |
| IN | `tests/unit/use_cases/backtest/test_backtest_runner.py` | 10.5 单测（BR-01~09） |
| MOD | `xpr/use_cases/strategy/runner.py` | **仅** `_process_candle` → `process_candle`（公开；live 行为不变，DP-24） |
| EX | 改 `domain/` / `TradingEngine` / `SimulationBroker` 内部 / `MatchingEngine` / `PositionLedger` 内部 / 既有 `ports/` | E1/E2/E3/E4/G-1 |
| EX | 引入 OKX / aiohttp / websocket / `BacktestEngine` / `portfolio/` | E5/E4/E7 |
| EX | `StrategyRunner` 其他逻辑改动（策略/周期/signal/engine 调用） | DP-24 红线 |

### 17.2 DP 裁决（全部 ACCEPT）

#### DP-19 — Runner Ownership
- **✅ ACCEPT**。BacktestRunner 拥有**回测执行 session**（回放循环 + 协作者 start/stop 生命周期 + 协作编排），**不拥有领域状态**：
  ```
  BacktestRunner
      | owns execution session only
      +-- replay loop
      +-- lifecycle orchestration
      +-- collaborator coordination
  禁止：Position/Balance/Order 状态；Matching/Risk 逻辑
  ```
- 协作者注入（不新建状态源）：`strategy`、`engine`（经 `strategy` 引用，OBS-10.5-02）、`price_feed`、`ledger`。

#### DP-20 — Replay Input Boundary
- **✅ ACCEPT**。`BacktestRunner` 消费 `Iterable[Candle]`（已排序合并流），**不直接依赖 `MarketDataPort`/OKX**：
  ```python
  BacktestRunner(
      candles: Iterable[Candle],
      strategy: StrategyRunner,
      price_feed: PriceFeedProtocol,
      ledger: PositionLedger,
  )
  ```
- `MarketDataPort` 是实时世界边界；BacktestRunner 属于 historical deterministic execution。调用方（10.7 bootstrap / backtest CLI）将 `HistoricalMarketDataAdapter` 合并流物化为 `list[Candle]` 传入。

#### DP-21 — Tick Execution Order
- **✅ ACCEPT**。单根 candle 冻结顺序：
  ```
  for candle in candles:
      1. price_feed.update_market(candle.close_price, candle.close_time)
      2. await strategy.process_candle(candle)
             └ entry 周期 → engine.on_signal → RiskGate → OrderPort
               → MatchingEngine.match(close) → ledger.apply_fill(realized)
         （trend 周期：仅更新趋势窗口，无 3-6，无信号/无成交）
      3. ledger.mark_to_market(candle.close_price, candle.close_time)   # 每根都做
      4. snapshot equity (EquityPoint)                                 # 每根都做
  ```
- 关键冻结：价格一律 `close_price` + `close_time`（finalized，无 intrabar 推测、无未来数据）；步骤 1/3/4 对**每根** candle 执行，步骤 2 的内部交易链仅 `entry` 周期触发（与 `StrategyRunner` 路由一致，零漂移）。

#### DP-22 — BacktestResult Boundary
- **⚠️ MODIFY ACCEPT**。允许携带原始执行输出（非 metrics）：
  ```python
  @dataclass
  class BacktestResult:
      start_time: Timestamp
      end_time: Timestamp
      initial_balance: Balance
      final_balance: Balance
      fills_count: int
      equity_curve: list[EquityPoint]
      fills: list[Fill]
  ```
  - `initial_balance` = 回放前 `ledger.get_balance()`；`final_balance` = 回放后 `ledger.get_balance()`（末态 equity = total + unrealized，与 `equity_curve[-1]` 一致）；`start/end_time` = 首/末 candle `close_time`；`fills_count = len(ledger.trades())`。
  - **禁止**：`sharpe_ratio` / `max_drawdown` / `win_rate` / `profit_factor`（属 Step 10.6 Metrics）。边界：`10.5 Runner → raw execution output`；`10.6 Metrics → analytics`。

#### DP-23 — Deterministic Replay
- **✅ ACCEPT（OBS 保留）**。BacktestRunner 禁止 `uuid4` / `random` / `datetime.now` / `time.time` / 网络调用；时间戳一律取自 `candle.close_time` / `fill.timestamp`。
- **OBS-10.5-01（不阻塞）**：`TradingEngine.on_signal` 用 `uuid4()` 生成 `client_order_id` → `MatchingEngine` 派生 `trade_id`/`order_id`；回测下 **Fill 数值 PnL/balance 完全确定**，但 Fill ID 跨 run 非确定（E10 收紧为 financial-state determinism，非 identifier determinism）。修改需向 `TradingEngine` 注入确定性 ID 源（改 M8，超出 10.5）→ 记技术债，未来增强。

#### DP-24 — StrategyRunner Drive Mode
- **⚠️ MODIFY ACCEPT**。最小改动：
  ```python
  _process_candle(self, candle)  →  async def process_candle(self, candle)
  ```
  - `start()` 的 `_consume` 循环改调 `await self.process_candle(candle)`（live 行为零变化）。
  - `BacktestRunner` **不调用 `runner.start()`**（避免订阅 `MarketDataPort`）；逐 candle 调 `process_candle`。
  - 禁止改策略逻辑 / 周期判断 / signal 生成 / engine 调用。

#### DP-25 — PriceFeedProtocol
- **✅ ACCEPT**。在 `xpr/use_cases/backtest/_protocols.py` 定义结构协议（沿用 10.2 `MatchingEngineProtocol` 先例，不动 `ports/`）：
  ```python
  @runtime_checkable
  class PriceFeedProtocol(Protocol):
      def update_market(self, price: Price, timestamp: Timestamp) -> None: ...
  ```
- `BacktestRunner` 依赖协议；bootstrap 注入 `SimulationBroker`（结构满足）。避免 `use_cases → import adapters.backtest`（4 KEPT 合规）。

### 17.3 冻结观察（OBS-10.5-01~04）
- **OBS-10.5-01**：见 DP-23（Fill ID 非确定，不阻塞 10.5）。
- **OBS-10.5-02（Instance Identity，责任 10.7）**：`TradingEngine.order` 与 `BacktestRunner.price_feed` 必须是**同一 `SimulationBroker` 实例**；`BacktestRunner.ledger` 与 `SimulationBroker.ledger` 必须是**同一 `PositionLedger` 实例**（否则 fill 写入 A、equity 读自 B → 结果错误）。由 10.7 bootstrap 装配保证，10.5 不处理。
- **OBS-10.5-03（StrategyRunner Market 占位）**：BACKTEST 下 `StrategyRunner.market = HistoricalMarketDataAdapter`（满足类型、不被 `start()`）；`BacktestRunner.process_candle()` 不订阅。
- **OBS-10.5-04（Engine reconcile）**：`BacktestRunner.run()` 负责 `engine.start()` → replay → `engine.stop()`（engine 经 `strategy._engine` 引用，单实例）。`engine.start()` 派生一次性 `_reconcile_positions` 后台任务（读 `ledger.get_all_positions()`），单线程下在回放循环前完成，无状态竞态。

### 17.4 冻结记录（Freeze Record — Step 10.5）

| DP | 议题 | 裁决 |
| --- | --- | --- |
| DP-19 | Runner Ownership | ✅ 拥有 session，不拥有状态 |
| DP-20 | Replay Input | ✅ `Iterable[Candle]`，零 `MarketDataPort` |
| DP-21 | Tick Order | ✅ close 价/时间；每根 mark+snapshot；entry 才交易链 |
| DP-22 | Result Boundary | ⚠️ 带 `equity_curve`/`fills` 原始序列，禁 metrics |
| DP-23 | Deterministic | ✅ 禁时钟/uuid/随机/网络（OBS ID 非确定不阻塞） |
| DP-24 | StrategyRunner | ⚠️ `_process_candle`→`process_candle` 公开 |
| DP-25 | PriceFeedProtocol | ✅ use_cases 内结构协议，不动 ports |

- **零代码变更**：本步为契约冻结，未触及 `xpr/` 任何源码；`git diff xpr/domain/` 为空。
- **下一步**：Step 10.5.2 实现 `BacktestRunner` + `PriceFeedProtocol` + 单测（含 DP-24 对 `StrategyRunner` 的最小改名）→ 门禁 → commit + tag `m10-step10.5-backtest-runner-v1.0`。

## 18. Step 10.6 Contract Freeze（Metrics 绩效指标边界）

### 18.1 Scope Freeze（仅 Step 10.6）

本步**仅冻结 Metrics 绩效指标边界契约**，零代码变更（实现见 10.6.2）。冻结：

- `MetricsCalculator.calculate(result: BacktestResult) -> BacktestMetrics`（use_cases 内纯函数）。
- `ClosedTrade` 应用层结果类型（domain 零改，G-1）。
- `PositionLedger.closed_trades()` 新增访问器（owner 暴露已实现盈亏，OBS-10.6-01）。
- `BacktestResult.closed_trades` 加法字段（DP-27 修订：原 `equity_curve`/`fills` 之上扩展 `closed_trades`）。
- 数值约定（DP-32）：total return / max drawdown / sharpe / win rate / profit factor / avg win / avg loss 公式与边界。

明确**不**在本步引入：domain 修改（G-1）、执行链变更（TradingEngine / SimulationBroker / MatchingEngine 冻结）、`domain/portfolio/` 或 analytics domain（DP-6 沿用）、优化搜索/遗传/ML（DP-7 沿用）。

### 18.2 DP 裁决（全部 ACCEPT）

| DP | 议题 | 裁决 |
| --- | --- | --- |
| DP-26 | Metrics Ownership | ✅ `xpr/use_cases/backtest/metrics.py`；纯应用层计算器 `BacktestResult`→`BacktestMetrics`；禁依赖 `PositionLedger`/`SimulationBroker`/`MatchingEngine`/`Exchange` |
| DP-27 | Metrics Input Boundary | ⚠️ 修订：输入保持单一 `BacktestResult`；接受 `BacktestResult.closed_trades` 扩展（`Fill` 无 pnl，语义上 `ClosedTrade` 是交易结果事实） |
| DP-28 | Equity Curve Ownership | ✅ Metrics 只读 `list[EquityPoint]` 算 total return/drawdown/sharpe；禁 `mark_to_market()`、禁由 price 重导 equity |
| DP-29 | Trade Metrics | ⚠️ 修订：输入 `ClosedTrade`（非 `Fill`）；算 win_rate/avg_win/avg_loss/profit_factor/trade_count；禁重算 realized pnl/fee/position matching（owner=PositionLedger） |
| DP-30 | Determinism | ✅ 同 `BacktestResult`→同 `BacktestMetrics`；优先 `Decimal`（含 `stddev` 用 `Decimal.sqrt()`，禁 float 不稳计算）；禁 `datetime.now()/random()/uuid()/network` |
| DP-31 | ClosedTrade Source | ✅（必须实施）新增 `@dataclass(frozen=True) class ClosedTrade`（symbol/side/entry_price/exit_price/quantity/realized_pnl/fee/opened_at/closed_at）；`PositionLedger` 维护 `self._closed_trades` + `closed_trades()`；平仓流程 `apply_fill→reduce→calc realized→create ClosedTrade→update balance`；位置 `closed_trade.py` 或 `position_ledger.py` 均可，禁入 domain |
| DP-32 | Numerical Convention | ✅ total_return=(final.equity-initial.equity)/initial.equity（initial==0→0）；max_drawdown=max(peak-equity)/peak（peak==0→0）；sharpe=mean(ret)/std(ret)（risk_free=0, annualization=1, std==0→0）；win_rate=wins/closed（realized_pnl>0 计 win）；profit_factor=gross_profit/gross_loss（双零→0，profit>0&loss=0→Infinity）；空结果全体 0 |

### 18.3 冻结观察（OBS-10.6-01~03）

- **OBS-10.6-01（ClosedTrade 捕获点多笔）**：`_reduce_or_flip` 部分平仓（`close < cur`）与反手（`close > cur`）在同一 fill 内可能产生多笔 `ClosedTrade`（仅 `closed=min(close,cur)` 部分平仓产生盈亏）；须在该分支全部捕获 `realized`，避免遗漏。
- **OBS-10.6-02（BacktestResult 加法修订）**：`closed_trades` 是对 10.5 `BacktestResult` 的**加法字段**，不改动 DP-22 已列 `equity_curve`/`fills` 语义；`m10-step10.5-backtest-runner-v1.0` tag 仍有效，仅 10.6 实现内扩展结果字段。
- **OBS-10.6-03（import-linter 4 KEPT）**：`metrics.py` 仅依赖 domain（只读类型：`Balance`/`Fill`/`EquityPoint` 同包/`ClosedTrade` 同包）+ use_cases（BacktestResult），禁 adapters；grep `PositionLedger|SimulationBroker|adapters` 在 metrics.py 须为 0（MC-09）。

### 18.4 冻结记录（Freeze Record — Step 10.6）

- **证据驱动发现**：`Fill`（`domain/order/entities.py:32`）仅含 `price/quantity/fee/side/timestamp`，**不含 realized_pnl**；`PositionLedger._reduce_or_flip`（:196-203）算得 `realized` 后仅并入 `balance.total` 即丢弃，无累加器/逐笔记录。故 DP-29 原始「输入=Fill」不可行——本冻结据此引入 `ClosedTrade` 由 owner（`PositionLedger`）产出（ADR-012 原则，不绕过）。
- **零代码变更**：本步为契约冻结，未触及 `xpr/` 任何源码；`git diff xpr/domain/` 为空。
- **下一步**：Step 10.6.2 实现 `ClosedTrade` + `PositionLedger.closed_trades()` + `BacktestResult.closed_trades` + `MetricsCalculator` + `MC-01~10` 单测 → 门禁（ruff / mypy --strict xpr / import-linter 4 KEPT / pytest / coverage / domain diff 空）→ commit + tag `m10-step10.6-metrics-v1.0`。

## 19. Step 10.7 Contract Freeze（Bootstrap 真实对象装配与生命周期边界）

### 19.1 Scope Freeze（仅 Step 10.7）

本步**仅冻结 Bootstrap 真实对象装配与生命周期边界契约**，零代码变更（实现见 10.7.2）。冻结：

- `xpr/entry/backtest.py`（NEW）：`run_backtest(config: BacktestConfig) -> BacktestResult` + `run_backtest_report(config) -> BacktestMetrics`（薄包装）。
- `xpr/use_cases/backtest/config.py`（NEW）：`BacktestConfig` 纯数据 dataclass。
- `tests/unit/entry/test_backtest_bootstrap.py`（NEW）：BT-01~08。

明确**不**在本步引入：domain 修改（G-1，`RuntimeMode.BACKTEST` 已存在）、执行链变更（TradingEngine / SimulationBroker / MatchingEngine / PositionLedger / StrategyRunner 冻结）、`domain/portfolio/` 或 analytics domain（DP-6 沿用）、`BacktestReport` 聚合类型（ADR-012 禁预测性抽象）、`xpr/cli/backtest.py`（当前无真实需求，不提前抽象）、`ApplicationBootstrap` 改动（OBS-10.7-01）。

### 19.2 DP 裁决（全部 ACCEPT，含 2 项 MODIFY）

| DP | 议题 | 裁决 |
| --- | --- | --- |
| DP-33 | Bootstrap Ownership | ✅ `xpr/entry/backtest.py`（非草案 `xpr/bootstrap/backtest.py`，该路径不存在）；`run_backtest` 仅 create→wire→`await runner.run()`→return；不负责策略/订单/风控/指标/OKX/配置加载 |
| DP-34 | Single Instance Identity | ✅ 同一 `PositionLedger` 实例穿透 `SimulationBroker` / `SimulationAccount` / `BacktestRunner` / `TradingEngine(order=broker)`；`price_feed = broker`（OBS-10.7-04）；`broker.ledger is runner.ledger is account._ledger` 锁死 |
| DP-35 | Dependency Graph | ✅ 新模块属组合根层（同 `bootstrap.py` 权），可 import `adapters`/`use_cases`/`ports`/`domain`；`entry→adapters` 经 import-linter 4 KEPT 验证；禁 `use_cases→entry`、禁 `backtest_runner→HistoricalMarketDataAdapter` |
| DP-36 | BACKTEST/LIVE Isolation | ✅ `RuntimeMode.BACKTEST` 已存在（`domain/shared/environment.py:26,31`），不碰 domain；独立 `entry/backtest.py` 工厂，业务层零 `if mode==BACKTEST`；不修改 `ApplicationBootstrap.start()` 的 BACKTEST 分支（仍仅跳过 OKX） |
| DP-37 | StrategyRunner.market | ✅ 注入 `HistoricalMarketDataAdapter`（实现 `MarketDataPort`）为 `market`；**禁止调用 `strategy.start()`**（会建无用后台消费任务 + 订阅簿记），`run()` 直接逐根 `process_candle` 驱动（DP-24）；adapter 无 `start()/stop()`（OBS-10.7-02） |
| DP-38 | Lifecycle Ownership | ⚠️ **MODIFY**（与冻结 10.5 冲突）：原草案「engine 生命周期归 bootstrap」不可行——`BacktestRunner.run()` 已内含 `await engine.start()`→replay→`await engine.stop()`（`backtest_runner.py:105,122`，OBS-10.5-04）。修订后：对象创建/接线=`entry/backtest.py`；Engine start/stop=`BacktestRunner.run()`（**不可移动**）；Candle replay=`BacktestRunner`；Position state=`PositionLedger`；Metrics=`MetricsCalculator`。bootstrap 不得重复调用 engine 生命周期 |
| DP-39 | Config Boundary | ✅ 新增 `BacktestConfig`（纯数据，禁读 `.env`/`OKX_*`/`SecretProvider`/`ConfigLoader`）；`run_backtest(config)` 入口 |
| OBS-10.7-01 | 不扩全局 DI | ✅ 独立 `entry/backtest.py`，不注入 `ApplicationBootstrap` 的 `DIContainer`；`ApplicationBootstrap` BACKTEST 分支保持 no-op 跳过 OKX |
| OBS-10.7-02 | 不模拟 realtime lifecycle | ✅ `HistoricalMarketDataAdapter` 仅 `subscribe/unsubscribe` 簿记 + `stream_candles`，无 `start()/stop()`，无需模拟实时生命周期 |
| OBS-10.7-03 | Result→Metrics wrapper | ⚠️ **MODIFY**：`run_backtest()` 返回 `BacktestResult`（DP-22 原始输出，ownership 不变）；为满足 AC-BT-05 加薄包装 `run_backtest_report(config) -> BacktestMetrics` = `MetricsCalculator.calculate(run_backtest(config))`；**不创建 `BacktestReport` 类型**、不引入聚合层 |
| OBS-10.7-04 | price_feed=broker | ✅ `SimulationBroker.update_market(price, timestamp)` 签名 == `PriceFeedProtocol.update_market`（`_protocols.py:25`），故生产接线 `price_feed = broker`，单一当前价真相源，避免 FakePriceFeed 双价源 |
| OBS-10.7-05 | 风控轴保留 | ✅ 回测须保留风控轴（D7）：`InMemoryRiskAdapter` + `FundSafetyContext` + `RiskGate(rules=[])` + `PositionTracker` + `InMemoryRepositoryAdapter` + `InMemoryEventStoreAdapter` + `LoggingNotificationAdapter`（同 M8 live/paper，零 OKX） |

### 19.3 冻结装配图（实现须严格对齐）

```
BacktestConfig
      │  (symbol / initial_balance / candles / strategy_config / fee_rate / slippage / leverage)
      ▼
run_backtest(config)  ── [xpr/entry/backtest.py]
      │
      ├─ ledger    = PositionLedger(starting_balance, leverage=...)   ← 真相源
      ├─ matcher   = MatchingEngine()
      ├─ broker    = SimulationBroker(ledger, matcher, fee_rate, slippage)   ← 持 ledger；实现 PriceFeedProtocol
      ├─ account   = SimulationAccount(ledger)                                  ← 持同一 ledger（DP-17 零状态 facade）
      ├─ risk/fund_safety/gate/tracker/repo/store/notifier  = 内存/in-memory 实现（零 OKX）
      ├─ engine    = TradingEngine(order=broker, market=adapter, account=account, ...)  ← order 即 broker
      ├─ adapter   = HistoricalMarketDataAdapter(candles)            ← 实现 MarketDataPort
      ├─ strategy  = StrategyRunner(market=adapter, engine=engine, config=strategy_config)
      ├─ price_feed= broker                                              ← OBS-10.7-04（共享 _current_price）
      └─ runner    = BacktestRunner(candles, strategy, price_feed, ledger)  ← 持同一 ledger
      │
      ▼
await runner.run()   ── 内含 engine.start() → 逐根①+②+③ → engine.stop()（DP-21 / OBS-10.5-04）
      │
      ▼
BacktestResult  ──→  MetricsCalculator.calculate()  ──→  BacktestMetrics   （run_backtest_report 薄包装）
```

### 19.4 冻结观察（OBS，全 ACCEPT）

- **关键证据（ADR-012）**：`xpr/entry/bootstrap.py:207-209` 的 `BACKTEST` 分支**仅提前 return**，不装配回测链——本步为**新建独立组合根**（`entry/backtest.py`），非补全 `ApplicationBootstrap`。
- **DP-38 冲突来源**：10.5 已冻结 `run()` 拥有 engine 生命周期（OBS-10.5-04）。草案假设 bootstrap 管理 engine 生命周期，与冻结事实矛盾，故 MODIFY。实现层 `run_backtest` 只能 wire + `await run()` + return，绝不可再 `engine.start()/stop()`。
- **DP-34 单实例强制**：BT-01 锁死 `broker.ledger is runner.ledger is account._ledger is engine.order._ledger`；否则 fill 写入 A、equity 读 B，回测静默错误但无异常（最危险的一致性 bug）。
- **OBS-10.7-03 禁止 `BacktestReport`**：`BacktestResult` 与 `BacktestMetrics` 已满足结果解释需求，新增聚合层属预测性抽象（ADR-012），禁止。

### 19.5 冻结记录（Freeze Record — Step 10.7）

- **零代码变更**：本步为契约冻结，未触及 `xpr/` 任何源码；`git diff xpr/domain/` 为空。
- **下一步**：Step 10.7.2 实现 `xpr/entry/backtest.py` + `xpr/use_cases/backtest/config.py` + `tests/unit/entry/test_backtest_bootstrap.py`（BT-01~08）→ 门禁（ruff / mypy --strict xpr / import-linter 4 KEPT / pytest / coverage≥90% / domain diff 空）→ commit + tag `m10-step10.7-backtest-bootstrap-v1.0`。

---

## 20. Step 10.8 Contract Freeze（Integration Validation 端到端闭环验证边界）

### 20.1 Scope Freeze（仅 Step 10.8，纯验证，零生产代码）

本步**仅冻结 Integration Validation 测试计划与禁止边界**，零生产代码变更（实现见 10.8.2）。目标：验证
`Historical Candle Dataset → run_backtest() → BacktestResult → MetricsCalculator → BacktestMetrics` 的**端到端闭环一致性**，
并锁定跨 run 确定性、安全边界。

#### IN（交付）

| ID | 项 | 内容 |
| --- | --- | --- |
| T1 | **集成验证测试文件** | 新建 `tests/integration/test_backtest_validation.py`（`@pytest.mark.integration`），含 IV-01~05 五个集成测试。 |
| T2 | **IV-01 Result→Metrics 闭环** | 断言 `run_backtest_report(config) == MetricsCalculator.calculate(await run_backtest(config))`；并独立重算 `win_rate` / `profit_factor` / `total_return` / `max_drawdown` 与返回的 `BacktestMetrics` 字段逐一对齐（DP-26 / OBS-10.7-03 MODIFY）。 |
| T3 | **IV-02 多周期排序** | 构造 15m + 1h 交错时间戳数据集；断言 `HistoricalMarketDataAdapter.stream_candles()` 产出序列按 `(open_time, interval.value)` **非降序**（冻结排序键为二元组，非单 timestamp）；`run_backtest` 必须处理全部 K 线（`fills_count >= 1`，`equity_curve` 含每根采样）。 |
| T4 | **IV-03 ClosedTrade 正确性（黑盒重放预言机）** | 上行→下行 round-trip 数据集驱动回测 → 取 `result.fills` 顺序重放净仓位，对**每笔 opposing fill 推定期望 ClosedTrade**（期望 `quantity = min(fill.qty, pos_before)`、期望 `side = 平仓前仓位方向`）；与 `result.closed_trades`（1:1 同序）逐条比对 `quantity` / `side` / `realized_pnl` 符号与 `(side, exit vs entry)` 一致性 / `fee >= 0` / `opened_at <= closed_at`。**强制要求 `len(result.closed_trades) > 0`（partial-close 必须发生，防空验证）**；flip 属可选（若数据自然产生则断言新反向腿存在，不人为构造）。 |
| T5 | **IV-04 确定性复跑** | 同 `config` 双跑；逐条比对 `equity_curve`（timestamp/equity/balance）、`closed_trades`（金融字段：opened_at/closed_at/side/quantity/entry_price/exit_price/realized_pnl/fee）、`metrics`（Decimal 等式，禁 float approx）。**排除非确定字段**：`trade_id` / `order_id` / `client_order_id` / `uuid`（OBS-10.8-01）。 |
| T6 | **IV-05 安全边界 AST** | AST 扫描回测模块集（`xpr/entry/backtest.py` / `xpr/use_cases/backtest/*` / `xpr/adapters/backtest/*`）：禁止 `xpr.adapters.okx` / `aiohttp` / `websocket` / `SecretProvider` / `ConfigLoader` / `os.getenv` / `datetime.now` / `time.time` / `random` / `uuid4`（除 M8 既有，回测路径不可新增）（DP-36 / DP-39 / AC-BT-03）。 |

#### EX（明确禁止，防范围蔓延）

| ID | 禁止项 |
| --- | --- |
| E8 | **不新增 / 修改 `xpr/` 任何生产代码**；不引入新类型 / 端口 / 组合根。 |
| E9 | **不修改 `domain/`**（G-1）、不改 10.5 `BacktestRunner` / 10.6 `MetricsCalculator` / 10.7 `entry/backtest.py` / `BacktestConfig`——本步仅验证其已冻结闭环。 |
| E10 | **不新增 `BacktestReport` 聚合**（OBS-10.7-03 沿用）；不重复覆盖单元行为（flip 已在 MC-11 / BT 覆盖，10.8 目标为 Integration Closure 非 Strategy Validation）。 |
| E11 | **不预测 / 反向工程策略下单尺寸**（ADR-012）：IV-03 用 fills 黑盒重放预言机交叉校验，不绑定策略参数 / 信号周期 / `strength` / `sizing`。 |

### 20.2 IV 裁决（全部 ACCEPT）

| IV | 议题 | 裁决 |
| --- | --- | --- |
| IV-01 | Result→Metrics 闭环 | ✅ `run_backtest_report(config)` 等价于 `MetricsCalculator.calculate(await run_backtest(config))`；不引入 BacktestReport / MetricsService / ReportAggregator |
| IV-02 | Multi Period Ordering | ✅ 排序断言验证 `keys == sorted(keys)`（key = `(open_time, interval.value)`），非仅单 timestamp 升序（10:00 15m 与 10:00 1h 同 timestamp 但 interval 有序） |
| IV-03 | ClosedTrade Correctness | ✅ fill 黑盒重放预言机；**partial-close 必须发生 + `len(closed_trades) > 0` 强制**；flip 可选（自然产生才断言）；不人为修改策略参数 / 添加测试 hack 制造 flip |
| IV-04 | Deterministic Replay | ✅ 双跑比对；排除 `trade_id/order_id/client_order_id/uuid`；金融字段 Decimal 等式比对，禁 float approx（DP-30 已冻结 Decimal） |
| IV-05 | Safety Boundary | ✅ AST 扫描回测模块集禁 OKX / aiohttp / websocket / SecretProvider / ConfigLoader / os.getenv / datetime.now / time.time / random / uuid4 |

### 20.3 OBS 登记（全部 ACCEPT REGISTERED）

| OBS | 议题 | Severity / Owner / Deferred | 状态 |
| --- | --- | --- | --- |
| OBS-10.7.2-01 | `_derive_max_position_size` 单位语义：`initial_balance.total × leverage` 返回 USDT 名义价，但 `OrderIntent.from_signal` 的 `size` 将其当作 XRP quantity 单位；当前 XRP<1 掩盖放大未暴露 | LOW / Owner: Trading Domain / Deferred: M11 Strategy/Execution Review | ✅ 登记，10.8 **只登记不改**（属 Order sizing domain semantics，非 Integration Validation 问题） |
| OBS-10.7.2-02 | `_assemble_backtest` 内 `MatchingEngine()` 每次新建；未来 M11 多策略/多品种/多账户疑似需 `MatchingEngineFactory` | LOW / 当前 one backtest one engine 无重复需求 | ✅ 登记，不处理（ADR-012：未出现真实重复，不抽象） |
| OBS-10.8-01 | Fill ID 跨 run 非确定（OBS-10.5-01 既有）：`trade_id`/`order_id`/`client_order_id` 非确定，IV-04 比对 `closed_trades`/`equity_curve` 时比较金融字段，不比较 ID | ACCEPT / 纳入 §20 | ✅ 登记 |

### 20.4 冻结测试布局与门禁

- **测试位置**：`tests/integration/test_backtest_validation.py`；`tests/integration/` 已被 `pyproject.toml` 的 `testpaths=["tests"]` 发现，无需新增 pytest 配置（既有 `tests/integration/test_backtest_isolation.py` 已验证该布局）。
- **标记**：全部 IV 测试标 `@pytest.mark.integration`（与 `test_backtest_isolation.py` 约定一致）。
- **数据集约定**：复用 BT 的 `_make_candle` 形态（high=close+1, low=close-1 满足 OHLC 不变量）；round-trip 用缩短 EMA（`trend_ema_period=5, ema_fast=3, ema_slow=6`）确保少量 K 线内触发信号；若数据集未产生 opposing fill，测试显式 `assert` 失败并给出调整提示（不静默通过）。
- **门禁（10.8.2 Implementation 后）**：ruff 0 / mypy --strict `xpr` 0（测试不在 `xpr/` 内，不污染）/ import-linter 4 KEPT（测试目录不被检查）/ pytest 全绿 / 覆盖率≥90%（测试文件 `omit`，已覆盖模块不受影响）/ `git diff xpr/domain/` 空。
- **提交**：commit + tag `m10-step10.8-integration-validation-v1.0`。

### 20.5 冻结记录（Freeze Record — Step 10.8）

- **零代码变更**：本步为契约冻结，未触及 `xpr/` 任何源码；`git diff xpr/domain/` 为空。
- **下一步**：Step 10.8.2 实现 `tests/integration/test_backtest_validation.py`（IV-01~05，对应 T1~T6）→ 门禁（ruff / mypy --strict xpr / import-linter 4 KEPT / pytest / coverage≥90% / domain diff 空）→ commit + tag `m10-step10.8-integration-validation-v1.0`。
