# ADR-020: Simulation Broker Boundary

- 状态：Accepted
- 日期：2026-07-29
- 关联：ADR-019（回测执行边界）、ADR-018（策略层边界与 Signal 生命周期）、ADR-017（Trading Engine 职责边界）、ADR-016（RuntimeMode 组件装配门控）、ADR-005（RuntimeMode 枚举）、ADR-012（证据驱动重构）、M10 / Step 10 Backtest Contract（§14 Step 10.2 Contract Freeze）

## 背景（Context）

Step 10.2 进入 `SimulationBroker`（实现 `OrderPort` 的 backtest 变体）设计。契约审查（CDC Review）发现三处必须在编码前裁决的边界点，否则会违反既有分层红线或产生隐藏耦合：

1. **分层红线冲突（原 §3.3）**：原设计让 `SimulationBroker`（adapters 层）直接持有 `PositionLedger`（use_cases 层），违反 import-linter「Adapters 禁 use_cases」（4 KEPT），并破坏六边形依赖方向（adapters → use_cases 反向）。
2. **价格来源缺失**：M8/M9 全链路只产出 MARKET 单（`OrderRequest.price=None`），`SimulationBroker` 无法自行取得成交价；若让它持有 `MarketDataPort` / `Candle` 会产生 Adapter→MarketData 隐藏耦合（违反 E5/E18 分层）。
3. **前依赖**：执行序 10.2 → 10.3(MatchingEngine) → 10.4(PositionLedger)，broker 不应临时 import / 循环依赖 / 提前实现 10.3。

这三点的裁决即本 ADR 决策的固化，确保 `SimulationBroker` 在「复用 M8/M9 闭环、仅替换执行侧端口」的大前提下，保持适配层纯净、确定性、可独立编译/测试。

## 决策（Decision）

**`SimulationBroker` 仅实现 `OrderPort`、不持有任何应用层状态；撮合协作者经本地 `MatchingEngineProtocol` 注入，持仓/账户状态经 `PositionLedgerPort` 隔离；当前回放价由 `BacktestRunner` 经 `update_market()` 注入。**

### Decision 1 — SimulationBroker 只实现 OrderPort，不持有应用状态

`SimulationBroker`（adapters 层）的唯一职责是 `Order → Match → Fill`：消费 `OrderRequest`、调用注入的撮合器产出 `Fill`、扣手续费、将 `Fill` 经 `PositionLedgerPort.apply_fill` 写入账本，返回 `Result[Order, AdapterError]`。

禁止 broker 持有：账户余额、持仓快照、权益曲线等应用层状态。Broker 不实现、不代理 `AccountPort`；`PositionLedger` 与 `SimulationAccount` 才是状态真相源/端口实现（契合 ADR-019 Decision 4）。这从根上避免「Adapter 持有 Application State」的架构漂移。

### Decision 2 — 当前回放价由 BacktestRunner 注入（update_market）

由于 `OrderRequest.price=None`（MARKET 单），broker 自身无法取得成交价。冻结注入式接口：

```python
def update_market(self, price: Price, timestamp: Timestamp) -> None: ...
```

- 由 `BacktestRunner`（历史回放驱动者）在每根 K 线调用，注入当前回放 `close` 与事件时间戳。
- `fill.timestamp` 统一取注入的 `candle.close_time`；**禁止 `datetime.now()` / `time.time()`**（E10 确定性）。
- `place_order` 在无注入价时返回 `Failure(AdapterError("market price unavailable"))`。
- 数据流：`HistoricalMarketDataAdapter → BacktestRunner → SimulationBroker.update_market()`，broker 不直接依赖 `MarketDataPort`。

### Decision 3 — MatchingEngine 经本地 Protocol 注入（前依赖解耦）

执行序 10.2 早于 10.3(MatchingEngine)。为避免临时 import / 循环依赖 / 提前实现，冻结本地协议：

```python
class MatchingEngineProtocol(Protocol):  # xpr/adapters/backtest/_protocols.py
    def match(self, request: OrderRequest, current_price: Price,
              slippage: Decimal) -> list[Fill]: ...
```

- 10.3 `MatchingEngine` 以 duck typing 满足该协议；broker 依赖协议而非具体类，零前依赖即可编译与单测。
- 协议定义于 adapters 层内部，不改变依赖方向（adapters 仅依赖 ports+domain+stdlib）。

### Decision 4 — PositionLedger 经 Port 隔离（分层红线修正）

新增 `xpr/ports/ledger_port.py`：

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

- `SimulationBroker`（S2）与 `SimulationAccount`（S4/S5）依赖 `PositionLedgerPort`（ports）；`PositionLedger`（use_cases, 10.4）**实现**该端口 → 依赖方向恢复为 `adapters → ports ← use_cases`，import-linter 4 KEPT 保持。
- 允许进 Port：`apply_fill` / `get_position` / `get_all_positions` / `get_balance` / `get_account_summary`。
- 禁止进 Port：`trades()` / `equity_curve()` / `metrics()`（属 `State → Ledger → Metrics` 应用层分析能力，留 `PositionLedger` 应用层方法，供 `BacktestRunner`/`Metrics` 直消费）。
- 端口仅依赖 domain 类型（`Fill` / `Position` / `Balance` / `AccountSummary`），ports 层纯净。

### Decision 5 — 撮合与 Fill 语义沿用 ADR-019 / DP-3

市价单 `fill_price = close ± slippage`（默认 slippage=0，方向符号：BUY 加 / SELL 减），立即全量成交 `status=FILLED`；限价单 Long 当 `candle.low <= limit`、Short 当 `candle.high >= limit` 以 limit 价成交，未触及则当根 K 线 `SUBMITTED` 挂起、`update_market` 后续每根检测。**禁止** order book replay / depth matching / maker queue / partial fill（属未来 Execution Simulation，非 M10）。

## 后果（Consequences）

**正向**：

- 适配层保持纯净：`SimulationBroker` 仅依赖 `ports` + `domain` + `stdlib`，零 `use_cases` 依赖，import-linter 4 KEPT 不被破坏。
- 确定性不受损：全程事件时间 = K 线时间戳，无随机源、无实时时钟。
- 可独立编译/测试：broker 依赖 `MatchingEngineProtocol` 与 `PositionLedgerPort` 两个抽象，10.2 单测以 fake 即可全绿，无需等待 10.3/10.4 实现。
- 职责单一：broker 不越界管理账户/持仓/权益，与 ADR-019 Decision 4 一致。

**约束 / 负向**：

- 新增两个抽象类型（`PositionLedgerPort` 端口、`MatchingEngineProtocol` 协议）；属必要分层修正，非预测型抽象（依据已证实的分层红线冲突）。
- 当前回放价须由 `BacktestRunner` 显式注入；10.5 编排层须正确驱动 `update_market`，否则 broker 返回 `Failure`——这是预期的安全失败，非缺陷。
- `trades()` / `equity_curve()` 不在端口内，须由 `BacktestRunner`/`Metrics` 直消费 `PositionLedger` 应用层方法（Decision 4 已固化边界）。

**与既有 ADR 关系**：

- ADR-019（回测执行边界）：本 ADR 是 ADR-019 在 Step 10.2 的具体落地（端口分层、价格注入、确定性撮合）。
- ADR-018（策略层边界）：broker 不感知 `RuntimeMode`，策略层零漂移保持。
- ADR-017（TradingEngine 边界）：引擎零修改，broker 仅作为 `OrderPort` 注入实现被消费。
- ADR-016（组合根门控）：`BACKTEST` 下注册 `SimulationBroker`（经端口），红线（不构造 OKX 客户端）不变。
- ADR-005（RuntimeMode）：不新增运行模式枚举。
- ADR-012（证据驱动）：全部结论基于已证实的分层红线冲突与 M8/M9 全 MARKET 单事实，无预测型设计。

## 参考（References）

- `docs/M10_BACKTEST_CONTRACT.md`（§14 Step 10.2 Contract Freeze，DP-8/DP-9/DP-10 裁决，tag `m10-step10.2-contract-v1.0`）
- `docs/adr/ADR-019-backtest-execution-boundary.md`（回测执行边界，Decision 4 状态真相源）
- `xpr/ports/order_port.py`（`OrderPort` 接口；`SimulationBroker` 实现目标）
- `xpr/use_cases/trading/order_intent.py`（`OrderIntent.from_signal` 不传 price → MARKET 单，DP-8 依据）
- `xpr/use_cases/trading/engine.py`（`_materialize` 同样 `price=None`，DP-8 依据）
- `xpr/ports/errors.py`（`AdapterError`，无价失败返回类型）
- import-linter 4 KEPT 契约（adapters 禁 use_cases，DP-10 依据）
