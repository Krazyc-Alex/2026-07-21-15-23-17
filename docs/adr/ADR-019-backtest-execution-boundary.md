# ADR-019: Backtest Execution Boundary

- 状态：Accepted
- 日期：2026-07-28
- 关联：ADR-018（策略层边界与 Signal 生命周期）、ADR-017（Trading Engine 职责边界）、ADR-016（RuntimeMode 组件装配门控）、ADR-013（Risk / FundSafety 边界）、ADR-005（RuntimeMode 枚举）、ADR-012（证据驱动重构）、M9 / Step 9 Strategy Layer Contract、M10 / Step 10 Backtest Contract、Domain Freeze G-1

## 背景（Context）

M9 已收口（tag `m9-step9-complete-v1.0`），策略层 `StrategyRunner` → `Signal` → `TradingEngine.on_signal()` 与 M8 交易核心闭合成端到端链路，并冻结「策略层只产 Signal、执行侧只消费 Signal」（ADR-018）。

M10 的目标是在**不重新设计策略层、不修改交易核心、不修改 domain** 的前提下，让同一套策略在**历史行情**上跑出可验证的绩效，从而兑现「Backtest → Paper → Small Live → Full Live 零策略漂移」的治理承诺。

关键证据（来自既有代码，非预测型）：

- `OrderPort` 接口 docstring 已明示：**"实盘模式由 OKX REST 适配器实现，回测模式由模拟撮合器实现"**。
- `AccountPort` 接口 docstring 已明示：**"实盘模式由 OKX REST 适配器实现，回测模式由模拟账户实现"**。
- `ApplicationBootstrap.start()` 在 `BACKTEST` 下 `return`（不注册 OKX 端口），ADR-016 已预留"未来 backtest 须在此 Gate 内注册独立的 Backtest 端口实现"。
- ADR-018 D5 已将 matcher / simulator / portfolio accounting 明确划归 M10。

即在进入 M10 之前，执行侧三端口（MarketDataPort / OrderPort / AccountPort）的「回测变体」契约已由端口接口与既有 ADR 预留。M10 的架构决策是：**把执行侧端口换成 backtest 实现，而非新建第二条交易/策略路径**。这必须作为长期架构决策固化，防止未来出现「Live / Backtest 双引擎」漂移。

## 决策（Decision）

**M10 复用 M8 `TradingEngine` 闭环与 M9 `StrategyRunner`，仅将执行侧端口实现替换为 backtest 变体；回测须确定性且风控轴贯穿；绩效指标仅计算型。**

### Decision 1 — 复用既有闭环，仅替换执行侧端口实现

M10 不为回测引入新的交易引擎或策略入口。执行侧三端口在 `BACKTEST` 下由以下实现替换（与端口 docstring + ADR-016 预留一致）：

```
Live:
  Signal → TradingEngine.on_signal → OrderPort(OKX) → Execution
Backtest:
  Signal → TradingEngine.on_signal → OrderPort(SimulationBroker) → Simulation Execution
```

| 端口（M8 定义） | PAPER/LIVE | BACKTEST（M10 新增） |
| --- | --- | --- |
| `MarketDataPort` | `OKXMarketDataAdapter`（WS+REST） | `HistoricalMarketDataAdapter`（回放，零网络） |
| `OrderPort` | `OKXRestClient` | `SimulationBroker`（撮合 + 手续费） |
| `AccountPort` | `OKXRestClient` | `SimulationAccount`（委托 `PositionLedger`） |

禁止：新增 `BacktestEngine` / `BacktestStrategyRunner`；禁止 `StrategyRunner` 或 `TradingEngine` 内出现 `RuntimeMode == BACKTEST` 分支判断。策略层与交易核心**字节级零修改**即运行于回测。

### Decision 2 — 回测确定性（Determinism）

回测必须是确定性模拟：同输入 → 同 `BacktestReport`。

- 事件时间 = `Candle.timestamp` / `Order` 成交时间，**无实时时钟**。
- 无随机源：滑点模型默认关闭（默认 0），如引入须显式可配置且默认 0（M10 Contract E10）。
- 撮合规则冻结（ADR-018 D5 / M10 DP-3）：市价单以当前回放 K 线 `close` + slippage 成交；限价单 Long 当 `candle.low <= limit`、Short 当 `candle.high >= limit` 成交。
- **禁止** order book replay / depth matching / maker queue / partial fill simulation（属未来 Execution Simulation，非本 Backtest Contract）。

### Decision 3 — 风控 / 资金安全轴贯穿回测

回测下 `RiskGate` + `FundSafetyContext` + `CircuitBreaker` **仍生效**（复用 M8 闭环，依赖注入不改动）。

理由：真实风控约束须贯穿回测，否则回测收益会因「无风控假象」而虚高（过拟合陷阱）。这即「只替换 execution side」的精确含义——风控/资金安全轴不变，仅把「下单 → 真实交易所」换成「下单 → 模拟撮合」。

### Decision 4 — 模拟持仓真相源与端口分层

- `PositionLedger`（应用层）是 backtest 下**模拟状态唯一真相源**；`SimulationAccount`（适配器）**实现 `AccountPort`**，委托 `PositionLedger` + 起始 `Balance`，禁止 `SimulationAccount` 自维护 Position（否则 AccountPort 吞掉业务状态）。
- `PositionTracker`（M8）行为保持原契约不变：实际账户状态唯一来源为 `SimulationAccount → PositionLedger`；`PositionTracker` 仅消费 `AccountPort`（周期对账读 `get_all_positions`），不与账本双写。
- Trade Ledger / Equity Curve 均由 `PositionLedger` 提供（`trades()` / `equity_curve()`）；Metrics 只读消费二者，保持 `State → Ledger → Metrics` 单向。

### Decision 5 — 绩效指标仅计算型

M10 仅计算型绩效（M10 Contract §3.5 / DP-7）：`total_return` / `trade_count` / `win_rate` / `max_drawdown` / `profit_factor` / `sharpe_ratio`（基础比率计算）。

明确禁止并划归 M11/M12：Sharpe/参数**优化**、网格搜索、遗传算法、ML 预测器、策略市场、多策略组合再平衡。回测目标是**验证策略执行闭环**，不是**寻找最佳参数**。

## 后果（Consequences）

**正向**：

- Live 与 Backtest 共享同一份 `StrategyRunner` + `TradingEngine` + 风控轴，从根本上消除「回测用一套、实盘用一套」的策略漂移风险。
- `ApplicationBootstrap` 仅负责依赖装配（注册 backtest 端口栈），`BacktestRunner.run()` 拥有回测执行生命周期，职责清晰（M10 Contract 修正 3）。
- 端口 docstring 的「回测模拟」预留被精确兑现，无新增抽象。

**负向 / 约束**：

- backtest 撮合为简化模型（收盘价 + 触及价），不模拟盘口深度；对高冲击成本/低流动性标的的回测精度有限——此限制已被 Decision 2 显式声明，未来若需真实盘口模拟须另立 ADR（Execution Simulation，非 M10）。
- `domain/portfolio/` 不在 M10 引入（DP-6）；多标的/组合级分析留 M11/M14。
- 回测产物（Trade Ledger / Equity Curve）依赖 `PositionLedger` 正确实现；该组件是 M10 新增应用层状态，需独立测试覆盖（AC-M10 系列）。

**与既有 ADR 的关系**：

- ADR-005（RuntimeMode）：M10 不新增运行模式枚举，`BACKTEST` 已存在。
- ADR-016（组合根门控）：`BACKTEST` 分支由「空 return」改为「注册 backtest 端口栈」，红线（不构造 OKX 客户端）不变。
- ADR-017（TradingEngine 边界）：引擎零修改，仅依赖注入换端口实现。
- ADR-018（策略层边界）：策略层零修改、Signal 最小契约不变；D5 将 matcher/simulator 划归 M10，本 ADR 落实之。
- ADR-013（Risk/FundSafety）：风控轴贯穿回测（Decision 3）。
- ADR-012（证据驱动）：本 ADR 全部结论基于既有端口 docstring 与 ADR 预留，无预测型设计。

## 参考（References）

- `docs/M10_BACKTEST_CONTRACT.md`（M10 冻结契约，Step 10.0 CDC Review PASS，tag `m10-start-v1.0`）
- `docs/M9_STRATEGY_LAYER_CONTRACT.md`（ADR-018 依据）
- `xpr/ports/order_port.py`（`OrderPort` docstring：回测模式由模拟撮合器实现）
- `xpr/ports/account_port.py`（`AccountPort` docstring：回测模式由模拟账户实现）
- `xpr/entry/bootstrap.py`（`BACKTEST` 分支，ADR-016 门控）
- `xpr/adapters/backtest/__init__.py`（M10 实现落点，旧 M12 占位注释在 10.1 同步更新）
