# Domain 模块审查报告：fund_safety（第 7 轮）

- **日期**：2026-07-24
- **审查者**：WorkBuddy（交叉验证 + 架构视角）
- **对象**：`xpr/domain/fund_safety/`（safety_context.py / safety_checks.py / exceptions.py / __init__.py）
- **治理依据**：`docs/REVIEW_PROCESS.md`（Cost×Risk / 四级结论 / 两轮上限 / Domain Freeze / CDC Review）、`ADR-012`（证据驱动重构）
- **自评**：9.2 / 10 · **无 P0/P1** · **通过 Domain Review，进入 CDC Review 候选**

---

## 一、模块概览

fund_safety 是七上下文中最小、最新的一个（P1-3 优化项）。M1 阶段仅为骨架：定义"交易后异常检测"的接口与可变上下文，具体检查规则在 M9/M14 落地。规模：4 文件，约 180 行。

| 文件             | 角色                       | 关键类型                                        |
| ---------------- | -------------------------- | ----------------------------------------------- |
| `safety_context.py` | 安全状态上下文（可变实体） | `FundSafetyContext`                             |
| `safety_checks.py`  | 检查规则接口 + 结果 VO      | `SafetyCheckRule(ABC)` / `SafetyCheckResult`(frozen) |
| `exceptions.py`     | 异常层次                   | `FundSafetyError` + 3 子类                      |
| `__init__.py`       | 包说明（仅 docstring，与全部兄弟上下文一致） | —                          |

交叉引用面：fund_safety 仅依赖 `shared`（Symbol）；`safety_checks.py` 依赖同上下文 `FundSafetyContext`。**无 domain→domain 依赖**（import-linter 4 KEPT 已验证）。

---

## 二、逐文件分析

### 2.1 safety_context.py

`FundSafetyContext` 是可变 dataclass，承载三类安全状态：

- `active_orders: set[str]` — 重复下单检测（`register_order` / `unregister_order` 返回 bool 守卫）
- `position_snapshot: dict[Symbol, object]` — 仓位快照（`update_position_snapshot(position: object)`）
- `api_call_count` / `last_api_call_timestamp` / `max_api_calls_per_minute` — API 频率检测（`record_api_call` 返回 bool）

设计合理点：

- 可变实体 + 显式 `reset()`，与 `account/Position` 的"交易所实时喂入可变实体"分类一致。
- `register_order` 重复检测用返回 bool（非抛异常），是状态守卫的标准做法。
- `record_api_call` 的 60s 滑动窗口重置逻辑正确（test 已覆盖边界：重置/超限）。

值得注意（见 FS-2）：`position_snapshot` 与 `update_position_snapshot` 用 `object` 类型，弱化静态类型。但 fund_safety 按 DDD 共享内核规则**不得 import** `account.Position`，`object` 是当前多形态快照的可接受表达，且与 `RiskRule.check(**kwargs: object)` 先例一致。

### 2.2 safety_checks.py

- `SafetyCheckResult(frozen)` — 不可变 VO，`pass_result` / `fail_result` 工厂，与 `RiskCheckResult` 同构（但不含 `check_type` / `threshold` / `actual`，因安全检查无阈值语义）。✓
- `SafetyCheckRule(ABC)` — `check_id` 属性 + `async check(context)`。**与兄弟 `RiskRule` 不一致**：`RiskRule.check` 是同步 `def`，`SafetyCheckRule.check` 是 `async`。M1 注释称"纯逻辑"，纯逻辑无 IO 则 `async` 无收益且强制所有调用方 `await`（见 FS-1）。

docstring 已显式区分 `RiskRule`（交易前）与 `SafetyCheckRule`（交易后），边界清晰。✓

### 2.3 exceptions.py

- `FundSafetyError` → `DuplicateOrderError` / `PositionOverflowError` / `APIAnomalyError`，层次完整，AI-031/AI-060 合规 ✓。
- 与 `account` 同款异常模式（`_message` / `_detail` + 只读属性，`super().__init__(message)` 保证 `str()` 正确）。
- `PositionOverflowError(symbol, expected, actual: str)` 用 str 承载金额，与 R-5/A-5 先例一致（见 FS-6，无动作）。
- `APIAnomalyError(anomaly_type: str)` 用裸 str，无枚举（见 FS-4，Observation）。
- `DuplicateOrderError` / `APIAnomalyError` 在 M1 中**仅声明、未被 raise**（`register_order` / `record_api_call` 返回 bool 而非抛异常）。这是"上下文守卫返回 bool、规则层抛类型化异常"的有意分工，但关系未文档化（见 FS-3，Observation）。

### 2.4 __init__.py

仅 docstring，与 `risk` / `account` / `shared` 全部兄弟上下文一致——非缺陷。

---

## 三、交叉验证（重点回应用户三项担忧 + 供 CDC 复用）

用户特别担忧 fund_safety 易出现：① 重复 Risk 模型 ② 状态机冲突 ③ 风控边界漂移。逐条核验：

| 用户担忧       | 核验结论                                                                                                                                              |
| -------------- | ----------------------------------------------------------------------------------------------------------------------------------------------------- |
| ① 重复 Risk 模型 | **未发现**。`RiskRule`（交易前，`risk/rules.py`）与 `SafetyCheckRule`（交易后，`fund_safety/safety_checks.py`）是两个独立 ABC，docstring 已显式区分职责；结果 VO 同构但字段按语义裁剪。无类/方法重复。 |
| ② 状态机冲突   | **未发现**。全仓唯一状态机是 `risk/circuit_breaker.py`（`CircuitBreakerState`: NORMAL/TRIPPED/RECOVERING/EMERGENCY_STOP）。fund_safety **无任何状态机**。用户假设的 Emergency Stop / Kill Switch 实际归属 risk（含 `EmergencyStopTriggered` 事件）。无双状态机冲突。 |
| ③ 风控边界漂移 | **未发现漂移**。fund_safety 仅做"交易后异常检测"（重复下单/API 异常/仓位失控快照）；RiskLimit/Drawdown Guard/Position Exposure/Emergency Stop 均在 risk。边界在代码与文档两处一致。 |

CDC 五维（供下一步复用）：

- **C1 Entity Boundary**：`FundSafetyContext` 可变实体，职责单一 ✓
- **C2 VO Consistency**：`SafetyCheckResult` frozen，与 `RiskCheckResult` 同构 ✓
- **C3 Exception Hierarchy**：`FundSafetyError` 完整，str 金额与 R-5/A-5 一致 ✓
- **C4 Port Contract**：fund_safety 当前无端口（M1 骨架）；安全检查规则由用例层（M5/M9）编排，接口已定 ✓
- **C5 Dependency Direction**：fund_safety → shared 单向，无 domain→domain，import-linter KEPT ✓

---

## 四、发现清单（Cost × Risk × 四级结论）

| 编号  | 级别 | Risk                | Cost | 问题                                                                   | 建议结论                                                                                       |
| ----- | ---- | ------------------- | ---- | ---------------------------------------------------------------------- | ---------------------------------------------------------------------------------------------- |
| FS-1  | O    | Future Evolution    | S    | `SafetyCheckRule.check` 为 async，而兄弟 `RiskRule.check` 为 sync；纯逻辑场景 async 无收益且强制 await | **O（Observation）**：保持 async——M9/M14 安全检查可能含 Adapter IO（API/Position 一致性校验），现改 sync 未来又改 async 属 breaking change；无消费方，API 灵活性 ≠ 预测型抽象（ADR-012） |
| FS-2  | P3   | Future Evolution    | S    | `position_snapshot` / `update_position_snapshot` 用 `object`，弱化类型安全 | **P3 Deferred**：M9/M14 引入 `shared` 层 `PositionSnapshot`/`RiskPositionView` Protocol（不依赖 `account.Position`，保 Shared Kernel 边界），再改 VO；当前 `object` 为有意维持项 |
| FS-3  | O    | Maintainability     | S    | `register_order` / `record_api_call` 返回 bool 守卫，而 `DuplicateOrderError` / `APIAnomalyError` 仅声明未 raise | **O（Observation）**：补充"两层模型"文档——Context 层 `register_order` 返回 bool（状态保护，从不抛安全异常）；Rule 层 `SafetyCheckRule.check` 负责违规检测（返回 fail 或 raise）。本轮回执不新增异常（孤儿异常非 P0/P1，CDC-1 已核验） |
| FS-4  | O    | Consistency         | S    | `APIAnomalyError.anomaly_type` 裸 str（无枚举），risk 有 `RiskCheckType` 枚举 | **O（Observation）**：保持 str——API 异常集（TIMEOUT/RATE_LIMIT/SIGNATURE/UNKNOWN…）扩展频繁，枚举化会反复改；与 `RiskCheckType`（固定业务规则集）不同类，不提前枚举化（ADR-012） |
| FS-5  | ADR  | Architecture        | S    | 用户假设 fund_safety 含 RiskLimit/Drawdown/EmergencyStop/KillSwitch，实际在 risk | **ADR Candidate → ADR-013**：固化 Risk/FundSafety 边界（RiskLimit/Drawdown/Position Exposure/Circuit Breaker/Emergency Stop 归 risk；Duplicate Order/API Abnormal/Post-trade Safety 归 fund_safety），防未来越界 |
| FS-6  | —    | Consistency         | S    | `PositionOverflowError` expected/actual 用 str                         | **Won't Fix**：与 R-5/A-5 统一"Domain Error Detail 用 string 表示"，不重复优化（正向）          |

> **用户终审裁决（2026-07-24，9.2/10，通过）**：fund_safety **不改动代码**，仅新增 ADR-013 固化边界，随即进入 CDC Review。

---

## 五、模块评分（自评）

- 上下文边界清晰度（vs risk）：9.5/10
- 类型安全 / 依赖方向：9/10
- 接口一致性（与 RiskRule 异步差异）：8.5/10（FS-1 维持，有未来 IO 价值）
- 异常层次与 DDD：9.5/10
- 综合：**9.2/10 · 无 P0/P1 · 通过**

fund_safety 是七上下文中最"骨架化"的一个，用户担忧的重复模型/状态机冲突/边界漂移均未出现；问题集中在"与兄弟 `RiskRule` 的接口一致性"和"M9/M14 才明确的类型/枚举"，全部属冻结后演进债务。

---

## 六、用户裁决与落地（2026-07-24 终审，9.2/10 通过）

### 6.1 最终裁决表

| 编号   | 最终等级      | 裁决                                                                                          |
| ------ | ------------- | --------------------------------------------------------------------------------------------- |
| FS-1   | Observation   | 保持 async——M9/M14 安全检查可能含 Adapter IO，现改 sync 属预测型返工；API 灵活性 ≠ 预测型抽象（ADR-012） |
| FS-2   | P3 Deferred   | 未来引入 `shared` 层 `PositionSnapshot`/`RiskPositionView` Protocol，不依赖 `account.Position`  |
| FS-3   | Observation   | 补充 Context 层（bool 守卫，不抛异常）vs Rule 层（违规检测）两层模型文档                       |
| FS-4   | Observation   | 保持 str；API 异常集扩展频繁，枚举化会反复改，与 `RiskCheckType` 不同类                          |
| FS-5   | ADR Candidate | 建立 **ADR-013 Risk/FundSafety 边界**，固化两上下文职责划分                                      |
| FS-6   | Won't Fix     | 沿用 R-5/A-5"Domain Error Detail 用 string 表示"规则                                            |

### 6.2 落地动作

- **代码**：本轮 **零改动**（无 P0/P1，符合"冻结前只修正已证实问题"原则）。
- **ADR-013**：新建 `docs/adr/ADR-013-risk-fundsafety-boundary.md`，将 Risk/FundSafety 边界从"代码与文档两处一致"升级为**架构决策记录**，防止未来 AI/Codex 自动扩展时越界。
- **报告**：本报告写入用户终审裁决（9.2/10）。

### 6.3 Domain Freeze 状态

| Context     | 审查轮次 | 状态     |
| ----------- | -------- | -------- |
| shared      | 第 1 轮  | ✅ 通过   |
| order       | 第 2 轮  | ✅ 通过   |
| market      | 第 3 轮  | ✅ 通过   |
| strategy    | 第 4 轮  | ✅ 通过   |
| risk        | 第 5 轮  | ✅ 通过   |
| account     | 第 6 轮  | ✅ 通过   |
| fund_safety | 第 7 轮  | ✅ 通过   |

> 七上下文审查 **7/7 全部通过**，无 P0/P1 阻塞项。下一步进入 **CDC Review**（§9 五维一致性），通过后执行 Domain Freeze（CHANGELOG + tag `domain-frozen-v1.0`）。

### 6.4 治理纪律（冻结后）

依据 `ADR-012` 与 `REVIEW_PROCESS.md` §8.3：M5 启动后不再主动修改 Domain，仅接受 P0/P1 或确实阻塞后续 Milestone 的问题；其余改进进 Backlog/ADR。
