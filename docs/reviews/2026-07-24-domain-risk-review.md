# domain/risk 模块深度审查报告

- 日期：2026-07-24
- 审查范围：`xpr/domain/risk/`（5 个源文件）+ `tests/unit/domain/risk/`（5 个测试文件）
- 交叉核验对象：`xpr/ports/risk_port.py`、`xpr/domain/fund_safety/safety_checks.py`（兄弟上下文边界）、`xpr/domain/shared/{types,events}.py`、`xpr/domain/risk/events.py`
- 审查轮次：domain 模块审查第 5 轮（shared → order → market → strategy → **risk** → account → fund_safety）
- 基线版本：v0.4.0 + 82adf63（market 落地）+ strategy 报告（待裁决）
- **治理应用**：每条 finding 标注 **Cost**（S/M/L/XL）与 **Risk**（Correctness/Performance/Architecture/Maintainability/Future Evolution），结论按四级分类归档（依据 `docs/REVIEW_PROCESS.md` / ADR-010）。

---

## 一、模块概览

| 文件 | 行数 | 内容 | 被引用方 |
|---|---|---|---|
| `rules.py` | 145 | `RiskCheckType`(12) + `RiskCheckResult` 值对象 + `RiskRule` 抽象基类 | 仅模块内 + 测试；`RiskCheckResult` 被 events.from_result 用 |
| `circuit_breaker.py` | 143 | `CircuitBreakerState`(4) + `CircuitBreaker` 可变实体 | events、risk_port、测试 |
| `events.py` | 85 | `RiskCheckTriggered` / `CircuitBreakerStateChanged` / `EmergencyStopTriggered` | 仅测试（M11 use_cases/notification 消费） |
| `exceptions.py` | 99 | `RiskError` 层次（3 子类） | 仅测试（**故意留 M11 use_cases 抛**，见观察 O-1） |
| `__init__.py` | 1 | 聚合导出 | — |

模块定位：纯领域逻辑（ARCH-021），风控规则链 + 熔断器状态机 + 领域事件 + 异常层次，无 IO。依赖仅 shared（types/events）+ 模块内。整体质量高，**无 P0**。核心问题集中在 `RiskRule.check` 的弱类型签名（与 order/strategy 强类型参数风格不一致）。

---

## 二、逐文件审查

### 2.1 rules.py

**优点**：`RiskCheckType` 12 成员与 PRD-037~048 一一对应；`RiskCheckResult` frozen 值对象 + `pass_result/fail_result` 工厂方法（避免直接构造），`check_id/reason/threshold/actual` 字段齐全；`RiskRule` ABC 职责清晰（规则无状态、数据经参数注入）。

**问题 R-1（P1 · Architecture + Future Evolution · Cost M）：`RiskRule.check(self, **kwargs: object)` 弱类型签名。**
`rules.py:136` 以 `**kwargs: object` 接收检查参数。这是 domain 中类型最弱的签名——对比 `order`（OrderRequest 强类型参数）、`strategy`（`on_signal(signal)` / `on_tick(candle)` 强类型）均显式传参。`kwargs["balance"]` 在 concrete rule（M11）中只能得到 `object`，要么 cast 要么 `# type: ignore`，直接违反项目红线 **AI-030（domain 无 Any/cast）**。且 `**kwargs` 丢失了"规则需要哪些字段"的可检查契约，IDE/类型系统无法在编译期发现漏传。
**建议**：引入 `RiskContext`（frozen 值对象，含 balance / position / market 快照等检查所需字段），签名改为 `check(self, context: RiskContext) -> RiskCheckResult`。当前 M1 无消费方，**最低成本窗口**——M11 再改签名将牵动所有具体规则（Cost 升为 L）。此改动与 strategy S-2（类型安全）同源，建议一并采纳以维持 domain 强类型一致性。
**替代方案（若不采纳 R-1）**：保留 `**kwargs` 但在 docstring 显式约定必填键与类型——属 P3，仅记录，不解决 AI-030 隐患。

### 2.2 events.py

**优点**：三个事件均继承 `DomainEvent`（自动 event_id/occurred_at，P0-004）；`RiskCheckTriggered.from_result` 提供值对象→事件转换；`CircuitBreakerStateChanged` 以 `CircuitBreakerState` **枚举**存储状态（类型安全）。

**问题 R-2（P2 · Maintainability / Consistency · Cost S）：`RiskCheckTriggered.check_type: str` 与枚举风格不一致。**
`events.py:31` `check_type: str = ""` 存的是 `result.check_type.value`（字符串），而同文件 `CircuitBreakerStateChanged.from_state/to_state` 存的是 `CircuitBreakerState` **枚举**。同一事件文件两种风格，且与 market M-9（端口统一用 `CandleInterval` 枚举而非字符串）的裁决方向相悖。消费方（M11 notification/use_cases）拿到 `str` 需再 `RiskCheckType(v)` 还原，徒增转换。
**建议**：`check_type: RiskCheckType = RiskCheckType.BALANCE_CHECK`（ADR-009 `kw_only` 已解除默认值约束，但此处保留默认枚举更稳），`from_result` 直接传 `result.check_type`。Cost S。

### 2.3 circuit_breaker.py

**优点**：`CircuitBreakerState` 三属性（`allows_trading/allows_closing/is_emergency`）语义正确；`CircuitBreaker` 为可变 dataclass（实体，正确）；`trip/emergency_stop/reset/confirm_recovered` 状态流转逻辑正确；`EMERGENCY_STOP` 为最高级且 `trip()` 在其下不响应（:88）——紧急优先正确。

**问题 R-3（P3 · Maintainability · Cost S）：`trip()` docstring 与实现不符。**
docstring（:81-82）"从 NORMAL 或 RECOVERING 状态切换到 TRIPPED"，但实现（:88-93）在 `!= EMERGENCY_STOP` 时**无论当前态**都设 TRIPPED——即从已 TRIPPED 再调 `trip()` 会重置 `trip_timestamp` 并 `trip_count += 1`（重新计时）。状态转换图（:5-10）也未列出 `TRIPPED → TRIPPED`。文档不完整。
**建议**：docstring 补"已 TRIPPED 时重新计时"语义，或显式 `if self.state not in (NORMAL, RECOVERING): return`。Cost S。

**问题 R-4（P3 · Maintainability · Cost S）：`RECOVERING` "允许有限操作"表述模糊。**
docstring（:26）"恢复中，观察期，允许有限操作"，但 `allows_trading` 仅 `NORMAL` 为 True（`RECOVERING` 返回 False），`allows_closing` 含 `RECOVERING`。即 RECOVERING 只允许平仓、不允许开仓。"有限操作"易误解为"允许有限开仓"。
**建议**：docstring 改为"只允许平仓，不允许开新仓"。Cost S。

**观察（非问题）**：`trip_count` 在 `trip()` 与 `emergency_stop()` 均 `+1`。`emergency_stop` 属最高级熔断，"累计触发次数"计入合理；若需区分可拆 `emergency_count`，但当前语义可接受，记此观察不改动。

### 2.4 exceptions.py

层次清晰：`RiskError(message, *, detail)` + 3 子类（`RiskCheckFailedError` / `CircuitBreakerTrippedError` / `EmergencyStopError`），`message/detail` 模式与 order/market/strategy 一致（ADR-007）。**见观察 O-1**。

### 2.5 交叉核验

- `RiskPort`（ports/risk_port.py）提供参数读写 + 熔断器状态/重置/紧急停止，依赖 `risk.circuit_breaker + shared`——无实现方（M1），R-1/R-2 改动零爆炸半径。
- `fund_safety/safety_checks.py:60` 明确区分 `RiskRule`（交易前检查：余额/保证金/回撤）与 fund_safety（资金安全，如提现/API 密钥），**两个上下文边界清晰**，未出现 risk→fund_safety 或反向的硬依赖（符合 ADR-007）。
- `RiskCheckResult` 被 `events.from_result` 消费（单向），无 mapper/repository（风控结果以事件流出，不持久化 ORM）——一致。
- `RiskCheckTriggered` 等 3 事件当前仅测试引用，M11 use_cases/notification 将消费；R-2 改为枚举不影响事件继承结构。

### 2.6 关键观察 O-1（避免误判）

`RiskCheckFailedError` / `CircuitBreakerTrippedError` / `EmergencyStopError` 在**源码零引用**（仅定义+测试）。这看似与 `InvalidSignalError`（strategy S-1 孤儿）同构，但**性质不同**：
- `Signal.validate()` 是 domain 内校验，本应抛 `InvalidSignalError` 却抛了 `ValueError` → 真孤儿，需修（S-1）。
- `RiskRule.check()` 设计上**返回 `RiskCheckResult` 值对象、不抛异常**；3 个异常是给 **M11 use_cases/编排层**在"规则未通过"时抛的（如 `RiskService` 汇总失败后 raise `RiskCheckFailedError`）。属**按设计预留**，非缺陷。

→ 因此 risk 异常层**不列为 finding**，仅记录以区分于 S-1，防止后续审查误判为"孤儿异常需修"。

### 2.7 测试审查

- 5 文件覆盖全部源文件，用例质量良好（含 12 类型枚举、工厂方法、熔断器全状态流转、事件继承 event_id、异常层次/属性、frozen）。
- **T-1（P3）**：`test_is_frozen` 手写 `try/except AttributeError`（全局一致）→ 维持。
- **T-2（P2）**：R-2 采纳后 `RiskCheckTriggered` 构造/序列化测试需同步（检查 `check_type` 为枚举）；R-1 采纳后 `test_concrete_implementation_works` 的 `AlwaysPassRule.check(**kwargs)` 需改 `check(context: RiskContext)`（测试随接口变）。

---

## 三、问题汇总与建议裁决（含 Cost × Risk）

| 编号 | 级别 | 问题 | 建议 | Risk | Cost | 预估改动 |
|---|---|---|---|---|---|---|
| R-1 | P1 | `RiskRule.check(**kwargs: object)` 弱类型，M11 被迫 cast 违 AI-030 | 引入 `RiskContext` 强类型参数 | Architecture / Future Evolution | M | 源 1 + 新增 RiskContext + 测试 1 |
| R-2 | P2 | `RiskCheckTriggered.check_type: str` 与兄弟事件枚举风格不一致 | 改 `RiskCheckType` 枚举 | Maintainability | S | 源 1 + 测试 1 |
| R-3 | P3 | `trip()` docstring 漏"已 TRIPPED 重新计时" | 补全 docstring/显式守卫 | Maintainability | S | 源 1 |
| R-4 | P3 | `RECOVERING` "允许有限操作" 模糊 | 改"仅允许平仓" | Maintainability | S | 源 1 |
| R-5 | P3 | `RiskCheckResult.threshold/actual: str` 失类型 | 可选改 Decimal（记录） | Future Evolution | S | 0 或 2 |

**无 P0。** R-1 为 domain 强类型一致性收口（与 strategy S-2 同源），M1 零消费方属最低成本窗口；R-2 为一致性小修。R-3/R-4/R-5 纯文档/可选，不阻塞。

---

## 四、模块评分（自评）

- 类型安全（RiskRule 签名）：7/10（R-1 **kwargs）
- 事件一致性：8.5/10（R-2 str）
- 状态机正确性：8.5/10（逻辑正确，doc 微差）
- 异常层次：9/10（清晰，按设计预留，O-1 已厘清）
- 交叉一致性（port/事件/fund_safety 边界）：9/10
- 测试质量：9/10

**综合：8.4/10**（与 market 持平，主要失分在 R-1 弱类型签名；无阻断性缺陷，建议在进入 M5 前落地 R-1/R-2）。

---

## 五、待用户裁决事项

1. **R-1**：引入 `RiskContext` 强类型参数替代 `**kwargs: object`？（建议：采纳，对齐 order/strategy 强类型 + AI-030；M1 最低成本窗口。若不采纳，则 R-1 降 P3 仅记录）
2. **R-2**：`RiskCheckTriggered.check_type` 改 `RiskCheckType` 枚举？（建议：采纳，Cost S）
3. **R-3 / R-4 / R-5**：纯文档/可选，是否一并纳入本轮？（建议：R-3/R-4 顺带改；R-5 仅记录）
4. **strategy 轮连带**：上轮 S-1~S-5 仍待裁决，建议本轮一并给出（详见下条消息）。

---

## 六、用户裁决与落地（2026-07-24）

用户裁决严格遵循四级结论 + Cost/Risk 维度（见 `docs/REVIEW_PROCESS.md`）。逐项结论：

| 编号 | 级别 | Risk | Cost | 裁决 | 落地动作 |
| --- | --- | --- | --- | --- | --- |
| R-1 | P3 | Future Evolution | M | ❌ 本轮不采纳（技术债） | 不引入 `RiskContext`；现有 `check(**kwargs: object)` 维持。理由：Concrete Rule 尚未出现，提前抽 `RiskContext` 必然退化为巨型 DTO，违背"数据驱动、等 M11 真实重复出现再抽"原则 |
| R-2 | P2 | Maintainability | S | ✅ 顺手修 | `RiskCheckTriggered.check_type` 由 `str` 改为 `RiskCheckType` 枚举（复用 `rules.RiskCheckType`），`from_result` 直接传枚举；与兄弟事件枚举风格一致 |
| R-3 | P2 | Maintainability | S | ✅ 顺手修 | `trip()` docstring 补充"已 TRIPPED 再次触发会重新计数并刷新 trip_timestamp（重置冷却计时，非幂等）" |
| R-4 | P2 | Maintainability | S | ✅ 顺手修 | `RECOVERING` docstring 由"允许有限操作"改为"禁止开新仓，仅允许平仓与确认恢复" |
| R-5 | Won't Fix | Future Evolution | S | 维持现状 | `RiskCheckResult.threshold/actual` 维持 `str`；阈值语义多样（百分比/USDT/持仓数/ATR/风险分），`str` 保留表达能力，未来可改 Generic Protocol/Value Object |

### 落地验证（commit 待提交）
- ruff 0 / mypy --strict 90 文件 0 / import-linter 4 契约 KEPT / pytest 724 passed / 覆盖率 TOTAL 99%
- 红线 AI-030（domain 无 Any）通过：`RiskRule.check(**kwargs: object)` 的 `object` 为参数类型，非 `Any`，且属 R-1 决策的显式维持项

### 关于 R-1 的治理判断
R-1 是本次唯一被否决的设计增强项。否决理由与 Domain Freeze 目标一致：**冻结阶段不引入未知设计**。当前无 Concrete Rule，无法论证 `RiskContext` 的字段集合；待 M11 真实实现首批规则、出现统计显著的字段重合时再抽，是更可靠的演进路径。已记入技术债，非拒绝。

### O-1 重申（非 finding）
`RiskCheckFailedError` / `CircuitBreakerTrippedError` / `EmergencyStopError` 源码零引用属**按设计**：`RiskRule.check()` 返回 `RiskCheckResult` 值对象不抛异常，三异常预留给 M11 use_cases 抛。区别于 `InvalidSignalError` 真孤儿，不列为缺陷。
