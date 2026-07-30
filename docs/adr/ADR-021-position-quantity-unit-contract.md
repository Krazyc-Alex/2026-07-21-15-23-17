# ADR-021: Position Quantity Unit Contract

- 状态：Accepted
- 日期：2026-07-30
- 关联：ADR-012（证据驱动重构）、ADR-017（TradingEngine 职责边界）、ADR-018（策略层边界与 Signal 生命周期）、ADR-019（回测执行边界）、OBS-10.7.2-01、`docs/M11_STRATEGY_EXECUTION_BOUNDARY.md`

> **编号说明**：草案曾称 "ADR-014"，但 `ADR-014-okx-adapter-bundle.md` 已占用。依据 `docs/adr/README.md` 规则「新 ADR 编号递增，不复用」，定编 ADR-021。

## 背景（Context）

M11.1.1 证据审查（ADR-012）证实 OBS-10.7.2-01 HOLDS：XPR 内部交易数量字段（含 `max_position_size`、`OrderIntent.size`、`OrderRequest.size`、`order.sz`）统一表示**合约张数（Contract Quantity）**，但回测 bootstrap 的 `_derive_max_position_size` 返回 **USDT 名义价**并喂入该槽，造成单位维度错配。LIVE 路径因 `RiskConfig.max_position_size` 本就是"张数"而自洽；回测路径违反既有契约。

若不固化语义，未来 LIVE 一旦接入真实风控规则（消费 `max_position_size`）会继承同一维度陷阱，且 LIVE 与 BACKTEST 对同一字段存在不同"真相"，破坏回测-实盘一致性（用户核心偏好）。

## 决策（Decision）

**XPR 内部交易数量字段统一表示 Contract Quantity（合约张数），不表示 Notional Value（名义价）。资金价值以 USDT 表示。二者之间的换算只能发生在 Capital Calculation Boundary，禁止发生在 `OrderIntent` / `TradingEngine` / Execution Adapter。**

### Decision 1 — `max_position_size` 语义冻结为 Contract Quantity

`max_position_size`（无论 LIVE `RiskConfig` 还是回测 `BacktestConfig`）统一表示**最大允许基础数量 = 合约张数**。禁止任何调用方将 USDT 名义价直接当作 `max_position_size` 传入。

### Decision 2 — 转换边界唯一

`USDT → Contract Quantity` 的换算：
- **LIVE**：由 Risk Policy / 配置层在 Capital Calculation Boundary 完成（`RiskConfig.max_position_size` 直接以"张数"配置，不在代码内做 `balance/price` 推导）；
- **BACKTEST**：由调用方在构造 `BacktestConfig` 时以显式 `max_position_size`（张数）入参提供，**禁止 bootstrap 内部用价格隐式推导**（明确拒绝"首根 K 线价格换算"方案——回测装配不应创造新的估值模型）；
- 禁止在 `OrderIntent.from_signal` / `TradingEngine` / 执行适配器内做 `USDT ↔ 张数` 换算。

### Decision 3 — 不引入新 Domain 类型

当前不引入 `PositionValue` / `Money` 等新类型。依据 ADR-012：尚无足够重复模式证明 Domain 类型抽象必要；`Quantity`（NewType）配合本 ADR 的语义冻结已足以表达契约。若未来出现多单位混用场景，再评估类型扩展（属未来 ADR，非 M11）。

### Decision 4 — 范围边界（M11.2 实现约束）

M11.2 仅修正 **Backtest Bootstrap Contract**：
- `BacktestConfig` 增加显式 `max_position_size: Quantity`（合约张数）输入字段；
- 删除/替换 `xpr/entry/backtest.py:_derive_max_position_size`（不再由 `balance*leverage` 推导）；
- `Strategy / Execution` 边界（OrderIntent / TradingEngine / RiskGate / 适配器）**保持不变**。

## 后果（Consequences）

**正向**：
- 单位契约单一真相：`max_position_size` 在任何模式均为合约张数，回测-实盘一致。
- 回测装配不再隐含估值模型，行为可解释、可断言。
- 不引入新抽象、不碰 domain / `use_cases/trading`，符合 ADR-012 最小侵入。

**约束 / 负向**：
- 调用方（测试/调度）须显式提供回测 `max_position_size`（张数），不再自动从资金推导——预期的责任前移，非缺陷。
- `Quantity` 仍无运行时单位保护；本 ADR 以文档契约 + 审查纪律约束，不靠类型系统强制（与既有 `Quantity` 设计一致）。
- LIVE 固定张数意味着名义价随市价浮动（价格上涨时同 `max_position_size` 对应 USDT 敞口与杠杆风险上升）——设计特性，值得在 M11 后续单列 observation，但不在本 ADR 解决。

**与既有 ADR 关系**：
- ADR-012（证据驱动）：全部结论基于已证实的单位错配事实，无预测型设计。
- ADR-017（TradingEngine 边界）：引擎零修改，`max_position_size` 仅透传。
- ADR-019（回测执行边界）：回测装配（含 `BacktestConfig`）属 ADR-019 延伸边界。

## 参考（References）

- `docs/M11_STRATEGY_EXECUTION_BOUNDARY.md`（§2 Unit Contract Table / §3 OBS 终裁 / §4 本 ADR / §5 M11.2 范围）
- `xpr/entry/backtest.py:48-55,95`（`_derive_max_position_size` 返回 USDT 名义价，OBS-10.7.2-01 根因）
- `xpr/use_cases/trading/order_intent.py:74,76,95,102`（`from_signal` 按张数消费 `max_position_size`）
- `xpr/use_cases/trading/engine.py:163-169`（引擎调用 `from_signal` 不传 price）
- `xpr/infrastructure/config/schema.py:248,254`（`RiskConfig.max_position_size`="最大持仓量（张）"）
- `xpr/domain/shared/types.py:48-49`（`Quantity = NewType("Quantity", Decimal)`，docstring "数量（合约张数）"）
- `xpr/domain/strategy/signal.py:67,76`（`Signal.close_price: Price` 执行边界可用但未贯通换算）
