# M11 / Step 11 — Strategy / Execution Boundary Review

> **规则 `MS-011`**：承接 M10 登记的 **OBS-10.7.2-01**（回测 bootstrap 单位语义），以 ADR-012 证据驱动方式审查
> **Strategy → Execution 边界**的单位契约。本文件是编码前冻结契约，全部结论基于已证实代码与既有 ADR（非预测型设计）。
>
> **编写日期**：2026-07-30 · **状态：✅ FROZEN（CDC Review PASS → 已打 `m11-step11.1.2-contract-v1.0`）**
>
> **前置里程碑**：`m10-step10-complete-v1.0`（tag 01d2dc1，M10 回测系统关闭）已通过，
> 全量门禁全绿（ruff 0 / mypy --strict 0(133文件) / import-linter 4 KEPT / pytest 1046+3skip / 覆盖率 96.74%）。
>
> **范围声明**：本冻结**仅新增文档**，零生产代码变更；不修改 `xpr/domain/`、`xpr/use_cases/trading/`、`OrderIntent`、`TradingEngine`、OKX 适配器。

---

## 0. 当前已证实状态（写作依据，非预测）

| 项 | 事实 | 来源 |
| --- | --- | --- |
| 回测下单上限推导 | `_derive_max_position_size(config)` 返回 `int(config.initial_balance.total) * config.leverage` = **USDT 名义价**，作为 `max_position_size` 喂入装配 | `xpr/entry/backtest.py:48-55`、`:95` |
| 下单尺寸换算 | `OrderIntent.from_signal`：`size_units = max(1, int(round(max_position_size * float(signal.strength))))` → `size=Quantity(Decimal(size_units))`；`price: Price | None = None`（默认定价单） | `xpr/use_cases/trading/order_intent.py:74,76,95,102` |
| 引擎调用点 | `TradingEngine.on_signal` → `OrderIntent.from_signal(signal, leverage=, margin_mode=, max_position_size=self._config.max_position_size, client_order_id=)` — **未传 `price`**（市价单，无价格换算） | `xpr/use_cases/trading/engine.py:163-169` |
| 执行边界价格可用 | `Signal.close_price: Price`（信号产生时收盘价）在执行边界可用，但未被贯通到尺寸换算 | `xpr/domain/strategy/signal.py:67,76` |
| LIVE 配置契约 | `RiskConfig.max_position_size` docstring = **"最大持仓量（张）"**，类型 `int = Field(ge=1)` | `xpr/infrastructure/config/schema.py:248,254` |
| 数量类型无单位保护 | `Quantity = NewType("Quantity", Decimal)`，docstring "数量（合约张数）"；运行时零单位校验，USDT 数字与张数同为标量 | `xpr/domain/shared/types.py:48-49` |
| 风控当前未消费上限 | 回测装配 `RiskGate(rules=[])`（无规则）；故 `max_position_size` 当前仅被 `OrderIntent.from_signal` 直接消费，风控层未做数量/名义价维度比较 | `xpr/entry/backtest.py`（assemble）、`xpr/use_cases/trading/risk_gate.py` |

---

## 1. Strategy / Execution Boundary Map

```
Capital (USDT)
  │  Balance.total: Decimal                  [domain/account/balance.py]
  ▼
┌─ Bootstrap Derivation (BACKTEST ONLY) ─────────────────────────────┐
│  _derive_max_position_size = int(balance.total) * leverage          │
│  ⇒ 返回值单位 = USDT 名义价（❌ 与下游"张数"契约冲突）            │
└────────────────────────────────────────────────────────────────────┘
  │  TradingEngineConfig.max_position_size: int   [use_cases/trading/config.py]
  │  （LIVE: RiskConfig.max_position_size = "最大持仓量（张）" = 合约张数 ✅）
  ▼
OrderIntent.from_signal(max_position_size, strength)
  │  size_units = max(1, round(max_position_size * strength))  ← 当"张数"消费
  │  size: Quantity                                [order_intent.py:95,102]
  ▼
TradingEngine.on_signal → RiskGate.evaluate → OrderRequest.size: Quantity
  │  [engine.py:163-169] 调用 from_signal 不传 price（市价单 price=None）
  ▼
Execution Adapter: order.sz = Quantity（合约张数）
```

**边界判定**：单位转换需求卡在 Strategy 输出（`signal.strength` 标量）进入 Execution（`OrderIntent` / 适配器）的交界。
价格在执行边界可用（`Signal.close_price`）但未被贯通；回测推导在装配期就忽略价格。该边界**横跨 Strategy → Execution**。

---

## 2. Unit Contract Table（冻结）

| 节点 | 字段 | 代码实际单位 | 契约单位（目标） | 一致？ |
| --- | --- | --- | --- | --- |
| `Balance.total` | 账户权益 | USDT | USDT | ✅ |
| `RiskConfig.max_position_size` | LIVE 配置值 | 合约张数（张） | 合约张数 | ✅ |
| `_derive_max_position_size` 返回值 | 回测推导值 | **USDT 名义价** | 合约张数 | ❌ **错配** |
| `OrderIntent.from_signal` 参数 `max_position_size` | 输入 | 按张数消费 | 合约张数 | ✅（自洽） |
| `OrderIntent.size` | 下单量 | `Quantity`(张) | `Quantity`(张) | ✅ |
| `OrderRequest.size` / `order.sz` | 下单量 | `Quantity`(张) | 合约张数 | ✅ |
| `RiskEvaluationContext.max_position_size` | 风控上下文 | `Decimal`(配置值) | 合约张数 | ✅（但当前 `rules=[]` 未执行） |

**统一冻结**：

```
资金价值:  USDT
交易数量:  Contract Quantity（合约张数）
二者必须显式转换，转换只能发生在 Capital Calculation Boundary。
禁止：  USDT ──(隐式)──> max_position_size ──> Quantity
```

---

## 3. OBS-10.7.2-01 Final Resolution

### 裁决：HOLDS ✅（重定级）

| 项 | 内容 |
| --- | --- |
| 原观察 | `_derive_max_position_size` 返回 USDT 名义价，被 `OrderIntent.from_signal` 当作 quantity 单位 |
| 重定级 | **Backtest Bootstrap Unit Boundary Violation** |
| Severity | **MEDIUM（非阻断）** |
| Scope（命中） | `xpr/entry/backtest.py:_derive_max_position_size` + 其调用点 `:95` |
| Scope（不命中） | `OrderIntent` / `TradingEngine` / LIVE `RiskConfig` / Domain `Quantity` |
| 根因 | 回测 bootstrap 违反既有 Contract：`max_position_size` 语义为合约张数（LIVE `RiskConfig` 与 `Quantity` docstring 一致），回测却用 USDT 名义价填充该槽 |
| 为何静默 | `max_position_size: int` 与 `Quantity`(Decimal) 均无单位类型保护；USDT 数字与张数同为标量 |
| 当前影响 | `from_signal` 仅当 `price ≈ 1.0` 时数值巧合正确；`price < 1`（当前 XRP）→ 保守低估（不变量 `notional ≤ balance*leverage` 仍满足）；`price > 1` → 超买（不变量被破坏）；且 `RiskGate(rules=[])` 当前未拦截 |

**结论**：非执行层设计错误，而是 **Backtest Bootstrap Adapter 违反已有 Contract**。LIVE 全链路自洽，仅回测装配点越界。

---

## 4. ADR-021 — Position Quantity Unit Contract

> **编号说明**：原草案称 "ADR-014"，但 `docs/adr/ADR-014-okx-adapter-bundle.md` 已占用（OKX 适配器 Bundle）。
> 依据 `docs/adr/README.md` 规则「新 ADR 编号递增，不复用」，本 ADR 定编 **ADR-021**。
> 规范副本见 `docs/adr/ADR-021-position-quantity-unit-contract.md`。

- 状态：Accepted
- 日期：2026-07-30
- 关联：ADR-012（证据驱动重构）、ADR-017（TradingEngine 职责边界）、ADR-018（策略层边界与 Signal 生命周期）、ADR-019（回测执行边界）、OBS-10.7.2-01

### 背景（Context）

M11.1.1 证据审查（ADR-012）证实 OBS-10.7.2-01 HOLDS：XPR 内部交易数量字段（含 `max_position_size`、`OrderIntent.size`、`OrderRequest.size`、`order.sz`）统一表示**合约张数（Contract Quantity）**，但回测 bootstrap 的 `_derive_max_position_size` 返回 **USDT 名义价**并喂入该槽，造成单位维度错配。LIVE 路径因 `RiskConfig.max_position_size` 本就是"张数"而自洽；回测路径违反既有契约。

若不固化语义，未来 LIVE 一旦接入真实风控规则（消费 `max_position_size`）会继承同一维度陷阱，且 LIVE 与 BACKTEST 对同一字段存在不同"真相"，破坏回测-实盘一致性（用户核心偏好）。

### 决策（Decision）

**XPR 内部交易数量字段统一表示 Contract Quantity（合约张数），不表示 Notional Value（名义价）。资金价值以 USDT 表示。二者之间的换算只能发生在 Capital Calculation Boundary，禁止发生在 `OrderIntent` / `TradingEngine` / Execution Adapter。**

#### Decision 1 — `max_position_size` 语义冻结为 Contract Quantity

`max_position_size`（无论 LIVE `RiskConfig` 还是回测 `BacktestConfig`）统一表示**最大允许基础数量 = 合约张数**。禁止任何调用方将 USDT 名义价直接当作 `max_position_size` 传入。

#### Decision 2 — 转换边界唯一

`USDT → Contract Quantity` 的换算：
- **LIVE**：由 Risk Policy / 配置层在 Capital Calculation Boundary 完成（即 `RiskConfig.max_position_size` 直接以"张数"配置，不在代码内做 `balance/price` 推导）；
- **BACKTEST**：由调用方在构造 `BacktestConfig` 时以显式 `max_position_size`（张数）入参提供，**禁止 bootstrap 内部用价格隐式推导**（明确拒绝"首根 K 线价格换算"方案——回测装配不应创造新的估值模型）；
- 禁止在 `OrderIntent.from_signal` / `TradingEngine` / 执行适配器内做 `USDT ↔ 张数` 换算。

#### Decision 3 — 不引入新 Domain 类型

当前不引入 `PositionValue` / `Money` 等新类型。依据 ADR-012：尚无足够重复模式证明 Domain 类型抽象必要；`Quantity`（NewType）配合本 ADR 的语义冻结已足以表达契约。若未来出现多单位混用场景，再评估类型扩展（属未来 ADR，非 M11）。

#### Decision 4 — 范围边界（M11.2 实现约束）

M11.2 仅修正 **Backtest Bootstrap Contract**：
- `BacktestConfig` 增加显式 `max_position_size: Quantity`（合约张数）输入字段；
- 删除/替换 `xpr/entry/backtest.py:_derive_max_position_size`（不再由 `balance*leverage` 推导）；
- `Strategy / Execution` 边界（OrderIntent / TradingEngine / RiskGate / 适配器）**保持不变**。

### 后果（Consequences）

**正向**：
- 单位契约单一真相：`max_position_size` 在任何模式均为合约张数，回测-实盘一致。
- 回测装配不再隐含估值模型，行为可解释、可断言。
- 不引入新抽象、不碰 domain / `use_cases/trading`，符合 ADR-012 最小侵入。

**约束 / 负向**：
- 调用方（测试/调度）须显式提供回测 `max_position_size`（张数），不再自动从资金推导——这是预期的责任前移，非缺陷。
- `Quantity` 仍无运行时单位保护；本 ADR 以文档契约 + 审查纪律约束，不靠类型系统强制（与既有 `Quantity` 设计一致）。
- LIVE 固定张数意味着名义价随市价浮动（价格上涨时同 `max_position_size` 对应 USDT 敞口与杠杆风险上升）——此为设计特性，值得在 M11 后续单列 observation，但不在本 ADR 解决。

---

## 5. M11.2 Change Scope（Implementation Design 输入）

> 本 § 为 M11.2 Implementation Design Review 的冻结输入；M11.1.2 本身不实现。

### IN（M11.2 允许变更）
- `xpr/use_cases/backtest/config.py`：`BacktestConfig` 增加显式字段 `max_position_size: Quantity`（合约张数）；
- `xpr/entry/backtest.py`：删除 `_derive_max_position_size`，装配直接读 `config.max_position_size`；
- `tests/unit/entry/test_backtest_bootstrap.py`（BT 系列）：补充断言 `max_position_size` 显式传入且被 `OrderIntent` 原样消费（张数语义）；
- 既有回测调用点（若有）随之改为显式传参。

### EX（M11.2 禁止变更）
- `xpr/domain/`、`xpr/use_cases/trading/`、`OrderIntent`、`TradingEngine`、`RiskGate`；
- OKX 适配器、`OrderPort` / `AccountPort` 等端口；
- `Quantity` 类型本身、LIVE `RiskConfig`；
- 任何 `USDT ↔ 张数` 换算进入 `OrderIntent` / `TradingEngine` / 执行适配器。

### 明确拒绝的设计
- ❌ bootstrap 用首根/任意 K 线价格做 `balance*leverage/price` 隐式换算（创造新估值模型，违反 ADR-021 Decision 2）；
- ❌ 引入 `PositionValue` / `Money` 新类型（ADR-021 Decision 3）；
- ❌ 修改 `OrderIntent.from_signal` 以价格换算（保持"张数 × strength"逻辑，ADR-021 Decision 2）。

### 门禁目标（M11.2 后）
ruff 0 / mypy --strict `xpr` 0 / import-linter 4 KEPT / pytest 全绿 / 覆盖率≥90% / `git diff xpr/domain/` 空。
提交预期 tag：`m11-step11.2-bootstrap-unit-contract-v1.0`。

---

## 6. Freeze Record

| 项 | 值 |
| --- | --- |
| 阶段 | M11.1.2 Contract Freeze |
| 状态 | ✅ FROZEN |
| 关联 OBS | OBS-10.7.2-01（HOLDS，重定级 MEDIUM，Scope=Backtest Bootstrap Unit Boundary） |
| 新 ADR | ADR-021（Position Quantity Unit Contract；原 ADR-014 编号冲突，按 README 规则改 021） |
| 新增文档 | `docs/M11_STRATEGY_EXECUTION_BOUNDARY.md`、`docs/adr/ADR-021-position-quantity-unit-contract.md` |
| 文档更新 | `docs/adr/README.md`（增补 ADR-021 行） |
| 生产代码变更 | 无（零 `xpr/` 变更） |
| commit | 见 git log（`docs(m11): freeze Step 11.1.2 Strategy/Execution Boundary contract`） |
| tag | `m11-step11.1.2-contract-v1.0` |
| 下一步 | M11.2 Implementation Design Review（依 §5 范围修正 Backtest Bootstrap Contract） |
