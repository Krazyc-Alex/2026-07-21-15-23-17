# M9 / Step 9 Implementation Contract
# XPR 量化交易系统 — 策略层（Strategy Layer）

> **规则 `MS-009`**：在 M8（交易核心闭环，已冻结并验证 `m8-step8-complete-v1.0`）之上，建立「策略层」——
> 消费 `MarketDataPort` 行情（15m+1h 双周期），计算指标（EMA/MACD 等纯函数），运行趋势模型，
> 产出**领域 `Signal`**，经 `TradingEngine.on_signal(Signal)` 进入已闭环的风控→下单路径。
> 本文件是编码前冻结契约，全部结论基于已证实代码（非预测型设计）。
>
> **编写日期**：2026-07-27 · **状态：✅ FROZEN（架构复核 PASS，2026-07-27；进入 Step 9.1→9.9 编码）**
>
> **前置里程碑**：`m8-step8-complete-v1.0`（tag 4d09eb1，含 ADR-017 / TECH-DEBT-008 Closed）已通过，
> 全量门禁全绿（ruff 0 / mypy --strict 0(115文件) / import-linter 4 KEPT / pytest 913 / 覆盖率 96.13%）。

---

## 0. 当前已证实状态（写作依据，非预测）

| 项 | 事实 | 来源 |
| --- | --- | --- |
| 交易核心入口 | `TradingEngine.on_signal(signal: Signal) -> None`（in-process，M8 已实现）；`start()`/`stop()` 生命周期；引擎**不订阅行情**（行情属 M9） | `xpr/use_cases/trading/engine.py` |
| 领域 Signal | `Signal`（frozen dataclass：symbol/direction/strength/interval/close_price/timestamp/reason；`is_actionable`/`is_strong`），**无 signal_id / 过期字段** | `xpr/domain/strategy/signal.py` |
| 领域 Candle | `Candle`（OHLCV + `CandleInterval`；`CandleInterval.M15="15m"`/`H1="1H"` 已定义），`__post_init__` 校验不变量 | `xpr/domain/market/candle.py` |
| 行情端口 | `MarketDataPort.subscribe_candles(symbol, interval: CandleInterval)` / `stream_candles() -> AsyncIterator[Candle]` / `fetch_historical_candles(...)` 均已就绪 | `xpr/ports/market_data_port.py` |
| 既有策略基类 | `StrategyBase`（ABC）：`on_signal(signal)->OrderRequest|None` / `on_tick(candle)->OrderRequest|None` / `on_market_event(event)->OrderRequest|None`（**返回 `OrderRequest`，绕过 TradingEngine 风控，与 M8 闭环冲突**） | `xpr/domain/strategy/base.py` |
| 策略状态机 | `StrategyState`（WAIT_SIGNAL/POSITION_OPEN/MANAGING/CLOSING）+ `StrategyStateMachine`（domain，纯逻辑） | `xpr/domain/strategy/state.py` |
| 仓位 Sizing | `SizingRule`（ABC）：`calculate_size(signal, balance, leverage) -> Decimal`（domain，纯逻辑，M9 可直接复用） | `xpr/domain/strategy/sizing.py` |
| 指标代码 | **全仓无 EMA/MACD/SMA/RSI/Indicator 实现**（grep 零匹配） | 探查确认 |
| 职责边界锁 | ADR-017：TradingEngine 不拥有策略/行情/风控规则定义；**不新增 `StrategyPort`** | `docs/adr/ADR-017-*.md` |
| 执行组合根 | `ApplicationBootstrap.start()`（PAPER/LIVE 注册四端口 + RiskPort + TradingEngine；BACKTEST 仍 `return`，ADR-016） | `xpr/entry/bootstrap.py` |
| 资金安全 | `FundSafetyContext`（重复下单/频率检测，M8 单例贯穿）；Paper 默认 paper 绝不 live（ADR-015） | `xpr/domain/fund_safety/` |

> 关键约束（沿用）：**Domain Freeze v1.0** — `xpr/domain/` 冻结后仅接受 CDC 闸口批准的 scoped 扩展；默认新类型落应用层 `xpr/use_cases/strategy/`（与 M8 `xpr/use_cases/trading/` 一致）。

---

## 1. Scope Freeze

### INCLUDES（本契约交付）

| ID | 项 | 内容 |
| --- | --- | --- |
| S1 | **策略层应用包** | 新建 `xpr/use_cases/strategy/`：`StrategyRunner` + 策略接口 + 指标计算 + 趋势模型 + 配置值对象；仅依赖 domain/ports/stdlib（import-linter 合规）。 |
| S2 | **`StrategyRunner` 编排器** | 应用层编排：在 PAPER/LIVE 下 `subscribe_candles` 订阅 15m+1h → 消费 `stream_candles` → 喂入策略 → 对 actionable `Signal` 调 `trading_engine.on_signal(signal)`。**行情订阅归本层，引擎不订阅**（呼应 M8 `engine.start()` 注释）。 |
| S3 | **指标计算（纯函数）** | EMA / MACD 等作为**纯函数** `(Sequence[Candle]) -> IndicatorValue/Decimal`，无 IO。归属位置见 §11 DP-3（推荐应用层以保 G-1）。 |
| S4 | **趋势模型（Trend Model）** | 15m（入场周期）+ 1h（趋势上下文）双周期融合，输出 `SignalDirection` + `strength`。 |
| S5 | **信号生成** | 趋势模型产 `Signal`（复用 domain `Signal`，不改动或仅 CDC 批准的最小扩展）→ `StrategyRunner` 调 `engine.on_signal`。NEUTRAL 信号被抑制（不调 `on_signal`）。 |
| S6 | **策略配置值对象** | 应用层 `StrategyConfig`（阈值/双周期/杠杆上限），由组合根从 `SystemConfig` 映射注入（同 M8 `TradingEngineConfig` 模式）。 |
| S7 | **执行无关性（Backtest 兼容）** | 策略层仅依赖 `MarketDataPort`，**绝不 import `OrderPort`/`OrderRequest`**；同一份代码在 PAPER/LIVE（实盘行情）与未来 M10 回测（历史行情源，同端口）下可复用。M9 不实现回测撮合（属 M10）。 |
| S8 | **复用既有 domain 资产** | 只读复用 `SizingRule`（仓位计算）、`StrategyState`（如需持仓管理态）、`Signal`；不改动其定义（G-1）。 |
| S9 | **测试 + 文档** | 以合成 `Candle` 序列驱动策略层，断言产出的 `Signal` 方向与强度、以及 `engine.on_signal` 被调用次数；更新 CHANGELOG；按 §7 决定是否新增 ADR-018。 |

### EXCLUDES（明确禁止，防范围蔓延）

| ID | 禁止项 |
| --- | --- |
| E1 | **不新增 `StrategyPort`**（ADR-017 锁定；策略层经 `StrategyRunner` 应用层编排接入，非端口）。 |
| E2 | **策略层不触碰下单执行**：不 import `OrderPort`/`OrderRequest`、不直接产生订单；策略只产 `Signal`（执行路径唯一经 M8 闭环）。 |
| E3 | 不修改 `xpr/domain/`（默认）；指标/趋势模型落应用层。若契约复核决定指标须进 domain，须走 CDC 闸口（§11 DP-3），不属默认范围。 |
| E4 | 不新增 `RuntimeMode` 枚举（保持 ADR-005）。 |
| E5 | 不实现 Backtest Feed / 回测撮合（M9 仅产 Signal；历史行情源与 Simulation Execution 属 M10）。 |
| E6 | **不引入预测型 `StrategyContext` 伞型抽象**（G-2）：策略仅接收其真实所需（双周期 K 线窗口 + `StrategyConfig`），不预建万能上下文。 |
| E7 | **EMA / MACD 等禁止塞入 `Signal` 类**：指标是 Signal 的**上游计算**，不是 Signal 的字段（用户硬性约束）。 |
| E8 | 不引入 Vault / 改 `SecretProvider`（沿用 M6 抽象 seam）。 |

### 已证实资产（直接复用，不重造）

| 资产 | 位置 | 状态 |
| --- | --- | --- |
| `TradingEngine.on_signal` | `xpr/use_cases/trading/engine.py` | ✅ M8 闭环入口 |
| `Signal` / `Candle` / `CandleInterval` | `xpr/domain/...` | ✅ 冻结，只读消费 |
| `MarketDataPort`（订阅/流/历史） | `xpr/ports/market_data_port.py` | ✅ 双周期就绪 |
| `SizingRule` / `StrategyState(Machine)` | `xpr/domain/strategy/` | ✅ 纯逻辑，可复用 |
| `FundSafetyContext` / `RiskGate` | `xpr/domain/fund_safety/` + `xpr/use_cases/trading/` | ✅ 经 `on_signal` 自动生效 |

---

## 2. 策略层拓扑与生命周期

```
                    [ MarketDataPort 实盘源 (PAPER/LIVE) ]
                    [ 或 M10 历史行情源 (BACKTEST, 同端口) ]
                              │
                              │ subscribe_candles(symbol, M15) + (symbol, H1)
                              │ stream_candles() → AsyncIterator[Candle]
                              ▼
   ┌────────────────────────── StrategyRunner (xpr/use_cases/strategy/) ──────────────────────────┐
   │  S2 维护 15m / 1h 两个滚动 K 线窗口                                                       │
   │        │                                                                                    │
   │        ▼                                                                                    │
   │  S3 Indicator Calc (纯函数): EMA(close, n) / MACD(...) → 指标值                            │
   │        │                                                                                    │
   │        ▼                                                                                    │
   │  S4 Trend Model: 1h 定趋势方向, 15m 定入场 → SignalDirection + strength                   │
   │        │                                                                                    │
   │        ▼                                                                                    │
   │  S5 Signal Generator: 构造 domain Signal(symbol, dir, strength, interval, close, ts, reason) │
   │        │  (NEUTRAL → 抑制，不向下传递)                                                      │
   │        ▼                                                                                    │
   │  engine.on_signal(signal)   ←── 进入 M8 已闭环: RiskGate → OrderIntent → OrderPort        │
   └────────────────────────────────────────────────────────────────────────────────────────────┘
                              │
                              ▼
                  TradingEngine (M8, 不动)

   BACKTEST 模式：ADR-016 守卫下 TradingEngine 不注册（M8）；M9 StrategyRunner 仍可产 Signal，
   但消费方为 M10 回测撮合引擎（未来契约），M9 不实现。M9 自身对执行无感知（E2/E5）。
```

生命周期（`StrategyRunner`，应用层）：

- `async def start(self) -> None`：向 `MarketDataPort` 订阅 15m + 1h；启动消费循环（`stream_candles` → 窗口更新 → 策略 → `engine.on_signal`）。**行情订阅是唯一 IO 起点**。
- `async def stop(self) -> None`：退订、停止消费循环、flush。
- 依赖注入：`StrategyRunner(market: MarketDataPort, engine: TradingEngine, config: StrategyConfig)`，由组合根（PAPER/LIVE）构造。BACKTEST 下不构造（与引擎一致，ADR-016）。
- 执行无关性：Runner 不持有 `OrderPort`/`AccountPort`/`RiskPort`（这些由 M8 引擎内部使用）；Runner 只产 Signal。

---

## 3. 内核冻结细节

### 3.1 指标计算（S3）—— 纯函数，归属待定（DP-3）

```python
# 推荐（应用层，保 G-1）：xpr/use_cases/strategy/indicators.py
def ema(closes: Sequence[Price], period: int) -> list[Decimal]: ...
def macd(closes: Sequence[Price], fast: int, slow: int, signal: int) -> MACDValue: ...
# MACDValue 为应用层 dataclass (macd_line / signal_line / histogram)，非 domain
```

- 指标**仅消费 `Candle.close_price`（或 volume）**，纯函数、确定性、无 IO、可单测。
- 指标值**绝不写入 `Signal`**（E7）：`Signal` 只描述"方向+强度+来源"，指标是生成 Signal 的**上游输入**。

### 3.2 趋势模型（S4）—— 双周期融合

- **1h = 趋势上下文**：如 `ema(close, 200)` 定多/空偏向，或 MACD(1h) 柱正负 → 决定允许 Long 还是 Short。
- **15m = 入场触发**：如 15m EMA 快线穿越慢线 + 价格在 1h 趋势同向 → 触发对应方向 Signal。
- 输出 `SignalDirection.LONG` / `SHORT` / `NEUTRAL` + `strength`（由指标偏离度归一化到 0–1）。
- 标的固定 `XRP-USDT-SWAP`、净持仓（`PositionSide.NET`，ADR-006），Long/Short 双向。

### 3.3 信号生成（S5）

```python
signal = Signal(
    symbol=SYMBOL,
    direction=trend_dir,           # LONG / SHORT / NEUTRAL
    strength=normalized_strength,  # 0-1
    interval=Interval("15m"),      # 入场周期
    close_price=last_close,
    timestamp=now_ms,
    reason="ema_cross_15m+h1_uptrend",
)
if signal.is_actionable:           # NEUTRAL 或 strength==0 → 抑制
    await self._engine.on_signal(signal)
```

- 复用既有 `Signal.validate()`（strength 0–1 校验）；不改动 domain `Signal`（默认，见 DP-2）。
- `StrategyRunner` 仅对 `is_actionable` 的 Signal 调 `on_signal`，NEUTRAL 静默丢弃（E2 不产订单）。

### 3.4 既有 `StrategyBase` 调和（DP-1，关键决策点）

- 现状 `StrategyBase.on_signal(signal)->OrderRequest` 直接返回 `OrderRequest`，**绕过 M8 RiskGate**，与已闭环的安全路径冲突。
- M9 推荐：**不在 M9 使用 `StrategyBase` 的下单路径**；引入应用层 `Strategy` 协议（`generate(ctx) -> Signal | None`），`StrategyRunner` 消费之。既有 domain `StrategyBase` 保持冻结（G-1 不改动），其 `OrderRequest` 返回路径标记为 legacy，不在 M9 路由。若未来确需统一，走 CDC 闸口重构 `StrategyBase` 返回 `Signal`（DP-1.1，非 M9 默认）。

---

## 4. 组合根接线（S2/S7）

`xpr/entry/bootstrap.py` 的 `start()` 在 PAPER/LIVE 分支内，于注册 `TradingEngine` 之后扩展（**不改动 BACKTEST 守卫**）：

```python
# M8 已注册 TradingEngine
engine = self._container.get(TradingEngine)

# M9 新增：构造并注册 StrategyRunner（应用层编排，非端口）
strategy_config = StrategyConfig(
    symbol=Symbol(self._config.trading.symbol),
    entry_interval=CandleInterval.M15,
    trend_interval=CandleInterval.H1,
    thresholds=self._config.strategy.thresholds,
)
strategy_runner = StrategyRunner(
    market=adapters.market, engine=engine, config=strategy_config,
)
self._container.register(StrategyRunner, strategy_runner)
# 启动顺序：先 engine.start() 再 strategy_runner.start()（行情订阅开始产 Signal）
```

- **BACKTEST** 分支：保持 `return`（ADR-016）；M9 不注册 `StrategyRunner`（消费方 M10 未来契约）。
- `StrategyRunner` 经 `MarketDataPort` 订阅行情，**不经过** `OrderPort`/`AccountPort`/`RiskPort`（E2，执行无关）。

---

## 5. Paper Safety / Fund Safety（最高优先级，延续 ADR-015/013/017）

| 检查 | 要求 |
| --- | --- |
| 信号→下单路径 | 策略产 `Signal` 后**必经** `TradingEngine` 的 `RiskGate` + `FundSafetyContext` + `CircuitBreaker`（M8 已实现）；策略层自身不得有任何下单旁路 |
| Paper 默认 | `XPR_RUNTIME_MODE` 未设 → paper；策略在 paper 下经 `simulated=1` 适配器下单，不触真实资金 |
| 重复信号 | 同 `(symbol, interval)` 信号由 `FundSafetyContext`（引擎内 `client_order_id` 幂等）去重，不产重复订单 |
| 指标/趋势无 IO | 指标计算纯函数，失败（如窗口不足）仅抑制信号，不崩溃、不静默吞（结构化日志） |

---

## 6. Acceptance Criteria

| ID | 验收标准 | 验证方式 |
| --- | --- | --- |
| AC1 | 策略层**仅产 `Signal`**：`grep` 确认 `xpr/use_cases/strategy/` 无 `OrderPort` / `OrderRequest` / `place_order` 直接引用（E2） | grep 门禁 |
| AC2 | `StrategyRunner` 在 PAPER/LIVE 下订阅 **15m 与 1h 双周期**；对 actionable `Signal` 调 `engine.on_signal`（mock 断言调用次数/方向） | 集成测试（合成 Candle 流） |
| AC3 | 趋势过滤：1h 空头趋势下，15m 只产生/放行 SHORT 信号（或 NEUTRAL），不产生 LONG（反之亦然） | 单元/集成测试 |
| AC4 | NEUTRAL / strength==0 信号被抑制（`engine.on_signal` 不被调用） | 单元测试 |
| AC5 | **执行无关性**：`xpr/use_cases/strategy/` 不 import `xpr/ports/order_port` / `xpr/use_cases/trading/engine` 之外的执行组件（仅 `engine.on_signal` 方法调用）；同一策略代码不依赖运行模式 | import-linter + grep |
| AC6 | **Domain Freeze**：默认 `git diff xpr/domain/` 为空（指标落应用层）；若 DP-3 决定指标进 domain，须附 CDC 批准记录 | 代码评审 + CI diff 门禁 |
| AC7 | 双周期数据**仅经 `MarketDataPort`** 流入（无策略内直连 websocket / 直连 OKX） | 集成测试（mock `MarketDataPort`） |
| AC8 | 全量门禁：ruff 0 / mypy --strict 0 / import-linter 4 KEPT / pytest 全绿 / 覆盖率 ≥90% | CI |
| AC9 | **Signal 生命周期最小**：M9 不向 domain `Signal` 新增 `signal_id`/过期字段（见 DP-2）；溯源由 M8 `OrderIntent.signal_ref` 承担 | 代码评审 |
| AC10 | import-linter：`use_cases/strategy` 仅依赖 domain + ports（+stdlib），无 `adapters`/`infrastructure`/`entry` 反向依赖 | import-linter 4 KEPT |
| AC11 | 复用既有 `SizingRule`/`StrategyState`（如需要）为只读消费，未改动其定义 | 代码评审 |

---

## 7. ADR 决策

- **建议新增 ADR-018**：*Strategy Layer Boundary & Signal Lifecycle*（策略层边界与信号生命周期）。
  - 决策：① 策略层（应用层 `StrategyRunner` + 策略接口）**只产 `Signal`**，绝不直接下单（执行唯一经 M8 `TradingEngine.on_signal`）；② 策略层**执行无关**，仅依赖 `MarketDataPort`，PAPER/LIVE 与未来 M10 回测同源复用；③ **不新增 `StrategyPort`**（ADR-017 锁）；④ 指标为纯函数，默认落应用层（保 G-1），EMA/MACD **禁止进入 `Signal`**；⑤ `Signal` 生命周期在 M9 保持最小（无 id/过期，溯源由 `OrderIntent.signal_ref` 承担）。
  - 与既有 ADR 关系：ADR-005（RuntimeMode）/ ADR-015（Paper 失败安全）/ ADR-016（组合根门控）/ ADR-017（TradingEngine 职责边界）共同构成「策略 → 信号 → 执行」完整职责链。
- 不新增运行模式枚举（ADR-005 足够）。

---

## 8. 治理纪律（沿用 M5–M8）

| # | 纪律 | 依据 |
| --- | --- | --- |
| G-1 | **Domain 层只读（默认）**：M9 新类型落 `xpr/use_cases/strategy/`；domain 改动须走 CDC 闸口 | `domain-frozen-v1.0` |
| G-2 | 不引入预测型抽象；仅做已证实需要的闭环（无 `StrategyContext` 伞型） | `ADR-012` |
| G-3 | 遵循 AI 红线（无 demo / 无 TODO / 分层 / 不硬编码密钥 / 不静默吞异常） | `00_AI_DEVELOPMENT_SPEC.md` |
| G-4 | `use_cases` 可 import `ports`/`domain`，反之禁止 | import-linter |
| G-5 | 每个子步：编码 → ruff → mypy → import-linter → pytest → commit → tag | 项目纪律 |

---

## 9. 执行顺序（复核 PASS 冻结后）

```
Step 9.0  架构复核 PASS → 冻结契约，打 m9-start-v1.0        ← 含 DP-1~DP-7 决策落地
   ↓
Step 9.1  xpr/use_cases/strategy/ 包骨架 + StrategyConfig (S1/S6)
   ↓
Step 9.2  指标纯函数（EMA/MACD，S3，归属按 DP-3）
   ↓
Step 9.3  趋势模型（15m+1h 融合 → Direction+strength，S4）
   ↓
Step 9.4  信号生成器（产 domain Signal，NEUTRAL 抑制，S5）
   ↓
Step 9.5  StrategyRunner 编排（订阅双周期 → 喂策略 → engine.on_signal，S2/S7）
   ↓
Step 9.6  bootstrap.start() 注册 StrategyRunner（PAPER/LIVE；BACKTEST 不注册）
   ↓
Step 9.7  ADR-018（新增）+ CHANGELOG
   ↓
Step 9.8  全量门禁 (ruff / mypy / import-linter / pytest / coverage / AC1-AC11)
   ↓
Step 9.9  commit + tag m9-step9-complete-v1.0
```

---

## 10. 冻结闸口勾选（提交 `m9-start-v1.0` 前由复核确认）

- [x] §1 INCLUDES/EXCLUDES 已确认，无范围蔓延（尤其 E1/E2 策略不碰执行、E6 无 StrategyContext、E7 指标不进 Signal）
- [x] §0 「Domain Freeze」约束被接受（默认新类型落 `use_cases/strategy/`；domain 改动须 CDC）
- [x] §11 DP-1：`StrategyBase` 调和方案被接受（推荐：M9 不路由 `StrategyBase` 的 `OrderRequest` 路径，引入应用层 `Strategy` 协议）
- [x] §11 DP-2：Signal 生命周期决策被接受（推荐：M9 不加 id/过期字段）
- [x] §11 DP-3：指标归属位置被接受（推荐：应用层纯函数，保 G-1）
- [x] §11 DP-4/5/6：双周期模型 / Long-Short 生成 / Backtest 复用边界被接受
- [x] §4 组合根接线接受（BACKTEST 仍不注册 StrategyRunner，ADR-016 不变）
- [x] §6 AC1–AC11 被接受
- [x] §7 ADR-018 草案被接受（或用户决定不新增）
- [x] 用户架构复核 PASS

---

## 11. 待复核决策点（DP，非预测型，仅冻结边界）

> 以下为 M8→M9 交接提出的开放问题；**已于 2026-07-27 架构复核 PASS 逐项裁决（DP-1~DP-7 全 PASS，ADR-018 批准）**，结论固化如下。M9 编码严格按裁决实现，不提前越界。

### DP-1：`StrategyBase` 与 M8 闭环的调和
- 现状：`StrategyBase.on_signal(signal)->OrderRequest`（domain）直接产出订单，绕过 M8 `RiskGate`/资金安全。
- 推荐：**M9 不路由此路径**；引入应用层 `Strategy` 协议（`generate(ctx) -> Signal | None`），`StrategyRunner` 消费。既有 `StrategyBase` 保持冻结（G-1 不改动），标 legacy。
- 备选：CDC 重构 `StrategyBase` 使其返回 `Signal`（DP-1.1，domain 改动，需闸口）。
- 裁定：✅ PASS（采纳推荐）—— M9 不路由 `StrategyBase.on_signal→OrderRequest` 路径，引入应用层 `Strategy` 协议；既有 `StrategyBase` 保持冻结（不删不改、标 legacy），统一需单独 CDC+ADR。

### DP-2：Signal 生命周期
- 用户问题：Signal 是否需要唯一 ID？是否过期？是否允许重复消费？是否需 `SignalEvent`？
- 推荐：**M9 保持 `Signal` 最小**（不加 `signal_id`/过期字段）。溯源由 M8 `OrderIntent.signal_ref` 承担；去重由 `FundSafetyContext` 幂等键承担；`SignalEvent` 不新增（M8 `SignalReceived` 已覆盖）。避免预测型字段。
- 裁定：✅ PASS（采纳推荐）—— M9 不加 `signal_id`/过期/`correlation_id`/`SignalEvent`/`lifecycle_state`；溯源由 M8 `OrderIntent.signal_ref` 承担，避免 Signal Aggregate/Repository 等预测型设计。

### DP-3：Indicator 归属位置
- 用户问题：EMA/MACD 放哪？
- 推荐：**应用层** `xpr/use_cases/strategy/indicators.py`（纯函数，保 G-1，与 M8 新类型落应用层一致）。若未来证明属共享 domain 逻辑，经 CDC 提升至 `xpr/domain/strategy/indicators/`。
- 裁定：✅ PASS（采纳推荐）—— 指标落应用层 `xpr/use_cases/strategy/indicators.py`（`ema(Sequence[Price])->list[Decimal]`、`macd(...)->MACDValue`，纯函数），保 G-1；禁止指标作 `Signal` 字段，仅影响 `direction`/`strength`/`reason`。

### DP-4：15m + 1h 双周期数据模型
- 推荐：`StrategyRunner` 维护两个独立滚动窗口（15m 入场、1h 趋势）；趋势模型取 1h 方向门控 15m 入场。两周期均已存在于 `CandleInterval`（`M15`/`H1`）。
- 裁定：✅ PASS（采纳推荐）—— `StrategyRunner` 维护 `window_15m`/`window_1h` 两滚动窗口；1h 定趋势方向、15m 定入场触发；不引入 `MarketContext`/`StrategyContext`。

### DP-5：Long / Short 生成规则
- 推荐：1h 定趋势偏向 → 允许方向；15m EMA 快/慢线交叉（同向）触发对应 `SignalDirection`；强度由指标偏离度归一化（0–1）。`NEUTRAL` 双向不满足条件时产生，抑制下发。
- 裁定：✅ PASS（采纳推荐，冻结为 V1 策略非最终盈利模型）—— Long: H1 向上 AND M15 EMA(fast)>EMA(slow)→LONG；Short: H1 向下 AND M15 EMA(fast)<EMA(slow)→SHORT；否则 NEUTRAL（抑制不调 on_signal）；strength 由指标偏离度归一化 0–1。

### DP-6：Backtest 策略复用边界
- 用户要求：未来 M10 历史行情源 → Strategy → Signal → Simulation Execution，**不复用 LIVE Execution**。
- 推荐：M9 策略层**执行无关**（仅依赖 `MarketDataPort`），天然兼容 M10 回测（同一端口的历史实现）；M9 不实现回测撮合（E5）。M10 负责 Simulation Execution 消费 Signal。
- 裁定：✅ PASS（采纳推荐）—— M9 仅 MarketData→Strategy→Signal；不负责 Signal→Order Simulation/PnL/Equity（属 M10 Backtest Engine）；策略层执行无关，天然兼容未来 HistoricalMarketDataAdapter→StrategyRunner→Signal→SimulationExecutionEngine。

### DP-7：是否需要 `StrategyContext`
- 用户警告：严格避免预测型抽象。
- 推荐：**M9 不引入 `StrategyContext` 伞型对象**；策略仅接收（双周期 K 线窗口 + `StrategyConfig`）。若跨策略状态确有必要，按需窄化引入，不预建。
- 裁定：✅ PASS（拒绝引入）—— M9 不引入 `StrategyContext` 万能对象；`Strategy.generate(candles_15m, candles_1h, config)` 为输入边界；未来真实重复需求再单独 ADR。

---

## 12. 沿用技术债（来自 M7/M8 复核，本次不修）

- **TECH-DEBT-006**：`run()` 用 `asyncio.new_event_loop()`；M15 CLI 扩展时统一迁移 `asyncio.run()`。
- **TECH-DEBT-007**：`_DEFAULT_CONFIG_DIR = Path(__file__).parents[3]` 依赖仓库结构；M14+ 部署阶段改用包资源/环境变量。
- **TECH-DEBT-008**：✅ M8 已闭环（OKX 凭证命名统一）。
- **OBS-002**：RuntimeMode 枚举扩展压力；保持 ADR-005，未来单独 ADR，不在 M9 引入。
- **遗留观察**：既有 domain `StrategyBase.on_signal -> OrderRequest` 与 M8 闭环语义不一致（见 DP-1），M9 以应用层 `Strategy` 协议规避，不在 M9 改动 domain。
