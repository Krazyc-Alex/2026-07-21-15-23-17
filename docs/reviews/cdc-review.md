# CDC Review（Cross-Domain Consistency Review）

- **日期**：2026-07-24
- **执行者**：WorkBuddy（交叉一致性验证）
- **依据**：`docs/REVIEW_PROCESS.md` §9（五维检查 CDC-1~CDC-5）、ADR-011（CDC Review 闸口）、ADR-012（证据驱动）、ADR-013（Risk/FundSafety 边界）
- **前置条件**：七上下文模块审查全部通过（shared/order/market/strategy/risk/account/fund_safety，7/7，无 P0/P1）
- **目的**：回答"Domain 是否可以真正冻结？"——仅做一致性验证，不做新设计。

---

## 0. 执行摘要

| 检查项 | 维度               | 结论   | P0/P1 |
| ------ | ------------------ | ------ | ----- |
| CDC-1  | 异常体系一致性     | ✅ PASS | 0     |
| CDC-2  | 事件体系一致性     | ✅ PASS | 0     |
| CDC-3  | Value Object 一致性 | ✅ PASS | 0     |
| CDC-4  | Port 一致性        | ✅ PASS | 0     |
| CDC-5  | 类型安全           | ✅ PASS | 0     |

**结论：CDC-1~CDC-5 全部无 P0/P1 缺陷，所有不一致项均归入 Observation（M1 骨架前向声明 / ADR-012 不预改）。CDC Review 通过，可执行 Domain Freeze（§8.2）。**

配套产物：`docs/diagrams/domain_dependency_graph.md`（C5 依赖方向图）。

---

## CDC-1：异常体系一致性

**核查内容**：是否全部抛领域异常？是否存在孤儿异常（定义但零引用）？是否存在裸 `ValueError`/`Exception`？

**证据**（脚本 `.workbuddy/cdc_check.py` 扫描 `xpr/`）：

- 共 **31** 个异常类（domain 26 + infrastructure 5），**0 孤儿**（每个类引用次数 ≥ 2，含测试/公共 API）。
- 分层根异常：**每个上下文一个 `*Error(Exception)` 根**（`AccountError` / `MarketDataError` / `StrategyError` / `FundSafetyError` / `OrderError` / `RiskError`），无统一 `DomainError` 基类——这是**一致的 per-context 模式**，非缺陷。
- 裸 `ValueError` 仅 **1 处**：`xpr/domain/shared/types.py:72`（Symbol base/quote 空值校验）。
- 无裸 `Exception` / `raise Exception`。

**发现（均 Observation，非 P0/P1）**：

| 编号     | 级别        | 内容                                                                                     | 裁决                                                                 |
| -------- | ----------- | ---------------------------------------------------------------------------------------- | -------------------------------------------------------------------- |
| CDC-1a   | Observation | `shared/types.py:72` 抛裸 `ValueError`，其余上下文均用 `*Error` 根异常；shared 无根异常 | 待 M5 后若抽 `SharedError` 根异常再统一；ADR-012 不预改（无消费方报错） |
| CDC-1b   | Observation | 部分叶子异常（`DuplicateOrderError`/`APIAnomalyError`/`OrderCancelled` 等）为前向声明，M1 尚未 raise | M1 骨架正常形态，已被测试/公共 API 引用（非孤儿），M5/M9 由用例/端口 emit |

**结论**：✅ PASS。异常层次一致，无孤儿、无双轨类型、无泄漏裸异常。

---

## CDC-2：事件体系一致性

**核查内容**：是否全部继承 `DomainEvent`？`kw_only` 是否统一？payload 字段类型是否一致？命名是否统一？

**证据**（脚本 `.workbuddy/cdc_events.py` 扫描 `xpr/`）：

- 共 **8** 个 `DomainEvent` 子类，全部 `@dataclass(frozen=True)`，**均继承 `DomainEvent`（`kw_only=True`，ADR-009）**。
- 命名规范统一：`OrderSubmitted/Filled/Cancelled/Rejected`、`RiskCheckTriggered/CircuitBreakerStateChanged/EmergencyStopTriggered`、`MarketEvent`。
- payload 字段均用域类型（`ClientOrderId`/`Symbol`/`OrderSide`/`Candle` 等），无双轨基本类型。
- 5 个事件为**前向声明**（尚未被 use_case/port emit）：`OrderFilled`/`OrderCancelled`/`OrderRejected`/`CircuitBreakerStateChanged`/`EmergencyStopTriggered`。

**发现**：

| 编号     | 级别        | 内容                                                  | 裁决                                         |
| -------- | ----------- | ----------------------------------------------------- | -------------------------------------------- |
| CDC-2a   | Observation | 5 个事件为 M1 前向声明，M5/M9 用例/端口 emit           | 与异常同向声明一致，非缺陷；CDC 不要求"已 emit" |

**结论**：✅ PASS。`kw_only` 统一，frozen 统一，命名/payload 一致，无孤儿事件类型。

---

## CDC-3：Value Object 一致性

**核查内容**：`validate` / `__post_init__` / `frozen` / 不变量校验是否统一？是否有 VO 缺失校验？

**证据**：

- `Candle`：`__post_init__` 校验 6 项 OHLC/时间/量不变量（M-2，抛 `InvalidCandleError`）✓
- `Signal`：`validate()` 抛 `InvalidSignalError`（S-1）✓
- `OrderRequest` / `Order` VO：构造期校验（抛 `InvalidOrderRequestError`）✓
- `RiskCheckResult` / `SafetyCheckResult`：`frozen` 不可变 VO，工厂方法 ✓
- `Price`/`Quantity`/`Symbol`：NewType，Decimal/str 构造边界 ✓

**发现**：

| 编号     | 级别        | 内容                                          | 裁决                                          |
| -------- | ----------- | --------------------------------------------- | --------------------------------------------- |
| CDC-3a   | Observation | `Symbol` 不变量用裸 `ValueError`（同 CDC-1a） | 与 CDC-1a 合并处理；shared 缺根异常时暂不抽象 |

**结论**：✅ PASS。VO 不变量校验模式统一（validate / __post_init / frozen），M1 范围内无缺失关键校验。

---

## CDC-4：Port 一致性

**核查内容**：参数命名是否统一？Enum / String 边界是否一致（无双轨类型）？Repository 风格是否统一？

**证据**（grep `xpr/ports`）：

- ports 层 **0** 处 `Any` / `cast` / `# type: ignore`。
- Port 参数统一使用域类型（`Symbol` / `ClientOrderId` / `CandleInterval` / `OrderRequest` 等）。
- Enum/String 边界：market port 已统一 `CandleInterval`（M-9 对齐），无 `Interval`/`CandleInterval` 双轨泄漏到 Port 边界。
- Repository 风格：M4 已建立 candle/order/position/signal 四类仓储，确定性 UUID5 幂等 upsert 统一。

**发现**：无 P0/P1，无 Observation 级不一致。

**结论**：✅ PASS。

---

## CDC-5：类型安全

**核查内容**：是否存在 `Any` / `cast` / `# type: ignore` / `object` 参数？`object` 参数是否为显式维持项？

**证据**（grep `xpr/domain`）：

- domain 层 **0** 处 `Any` / `cast` / `# type: ignore`（红线 AI-030 合规）。
- `object` 参数仅 3 处，均为**显式维持项**：
  - `DomainEvent.context: dict[str, object]`（基类通用上下文，设计如此）
  - `FundSafetyContext.position_snapshot: dict[Symbol, object]`（FS-2，P3 Deferred，待 M9/M14 引入 shared 快照 Protocol）
  - `RiskRule.check(**kwargs: object)`（R-1 相关，弱类型但无 Concrete Rule 证据，ADR-012 不预改）
- 依赖方向：domain **不 import** `xpr.adapters` / `xpr.infrastructure`（grep 0 命中）；import-linter **4 契约 KEPT** 验证 domain→ports→adapters 分层。

**发现**：

| 编号     | 级别        | 内容                                          | 裁决                                          |
| -------- | ----------- | --------------------------------------------- | --------------------------------------------- |
| CDC-5a   | Observation | `FundSafetyContext.position_snapshot` 用 `object` | FS-2（P3 Deferred）：M9/M14 引入 shared 快照 Protocol |
| CDC-5b   | Observation | `RiskRule.check(**kwargs: object)`            | R-1 维持：无 ≥2 Concrete Rule 证据，ADR-012     |

**结论**：✅ PASS。无类型泄漏，object 参数均为有意维持项。

---

## C1–C5（用户框架）边界与依赖方向补充核验

用户提出的 CDC 顺序（C1 Boundary / C2 Shared Kernel / C3 Exception / C4 Port / C5 Dependency）与 §9 五维互补，额外确认：

- **C1 Boundary（risk ≠ fund_safety）**：✅ 固化于 **ADR-013**。唯一状态机 `CircuitBreakerState`（含 `EMERGENCY_STOP`）在 risk；fund_safety 零状态机、零"停止交易"语义。
- **C2 Shared Kernel**：✅ `Symbol`/`Price`/`Quantity`/`Timestamp`/`Event` 均为**单一定义**（shared 层），无重复类型。
- **C5 Dependency Direction**：✅ domain 不依赖 adapter/infrastructure；intra-domain 依赖为 `strategy → {shared, account, market, order}`（下游聚合），`fund_safety → shared`、`risk → shared` 单向，**无任何 `fund_safety ↔ risk` 耦合**（见 `domain_dependency_graph.md`）。

---

## 最终裁决与冻结动作

> **CDC Review 通过（无 P0/P1）。所有发现均为 Observation，符合"冻结前只修正已证实问题"原则（ADR-012）。**

建议执行 `REVIEW_PROCESS.md` §8.2 冻结动作：

1. `CHANGELOG.md` 追加 `## [Domain Frozen v1.0]`；
2. 打 git tag `domain-frozen-v1.0`；
3. `REVIEW_PROCESS.md` §7 进度链标注 `✅ Domain Frozen v1.0`；
4. （可选）`docs/DOMAIN_FREEZE.md` 汇总各上下文裁决。

冻结后纪律（§8.3）：M5 启动后不再主动修改 Domain，仅接受 P0/P1 或阻塞后续 Milestone 的问题。
