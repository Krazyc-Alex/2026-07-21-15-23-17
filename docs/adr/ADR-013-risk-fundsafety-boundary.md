# ADR-013：Risk / FundSafety 上下文边界（Domain Boundary）

- **状态**：Accepted
- **日期**：2026-07-24
- **决策者**：GPT（架构师裁决）/ WorkBuddy（落地）
- **关联**：ADR-002（DDD 七上下文）、ADR-007（shared 边界）、ADR-012（证据驱动重构）、REVIEW_PROCESS.md §8（Domain Freeze）、fund_safety 第 7 轮 Review（FS-5）

## 1. 背景（Context）

XPR 的 DDD 七限界上下文中，`risk`（交易前风控）与 `fund_safety`（交易后资金安全检测）是两个职责相近、但时序不同的上下文。在 fund_safety 第 7 轮 Domain Review 中，审查者重点核验了三类边界漂移风险：

1. **重复 Risk 模型**：`RiskRule`（交易前，`risk/rules.py`）与 `SafetyCheckRule`（交易后，`fund_safety/safety_checks.py`）是两个独立 ABC，docstring 已显式区分职责，结果 VO 同构但字段按语义裁剪——**未发现重复**。
2. **状态机冲突**：全仓唯一状态机 `CircuitBreakerState`（NORMAL/TRIPPED/RECOVERING/EMERGENCY_STOP）位于 **risk**；fund_safety **无任何状态机**——**未发现双状态机**。
3. **风控边界漂移**：RiskLimit / Drawdown Guard / Position Exposure / Emergency Stop / Kill Switch 均在 **risk**；fund_safety 仅做"交易后异常检测"（重复下单 / API 异常 / 仓位失控快照）——**未发现漂移**。

但"代码与文档两处一致"是软约束，依赖当事人记忆。在 AI/Codex 自动扩展（尤其 M9 规则引擎、M14 实盘风控）时，极易出现：

```
risk          fund_safety
  │             │
  CircuitBreaker   KillSwitch
  EmergencyStop    SafetyStop
```

即**两个停止交易系统**——这是交易系统架构中高风险错误（可能在不同层各自熔断/停止，导致行为不可预测）。

为把"当前恰巧没漂移"升级为"未来也不会漂移"的硬约束，制定本 ADR。

## 2. 决策（Decision）

### 2.1 职责边界（权威划分）

| 能力                          | 归属上下文      | 说明                                                         |
| ----------------------------- | --------------- | ------------------------------------------------------------ |
| 交易前风险规则（`RiskRule`）   | **risk**        | 持仓前校验：max position / max drawdown / leverage limit    |
| RiskLimit / Drawdown Guard    | **risk**        | 限额与回撤守护，由 `RiskEngine` 在委托前评估                 |
| Position Exposure             | **risk**        | 当前敞口计算与限制                                           |
| Circuit Breaker（熔断）        | **risk**        | 唯一状态机 `CircuitBreakerState`，含 EMERGENCY_STOP          |
| Emergency Stop（紧急停止）     | **risk**        | 全局交易停止，唯一归属，避免双停止系统                       |
| Kill Switch                   | **risk**        | 视为 Emergency Stop 的同义/上层触发器，归 risk               |
| 重复下单检测（`register_order`）| **fund_safety** | 交易后上下文守卫，返回 bool，不抛异常                       |
| API 异常检测（`APIAnomalyError`）| **fund_safety** | 交易后观测：timeout / rate_limit / signature / unknown       |
| 交易后安全校验（`SafetyCheckRule`）| **fund_safety** | 交易后异常发现，可抛 `DuplicateOrderError` 等               |
| Post-trade Safety Validation  | **fund_safety** | 已成交后的安全观察与快照校验                                 |

### 2.2 边界纪律（硬性约束）

1. **单一停止源**：Emergency Stop / Kill Switch / Circuit Breaker 只存在于 `risk`。fund_safety **不得**定义任何"停止交易"语义的类型或方法（如 `KillSwitch`、`SafetyStop`）。若未来需要"交易后紧急停止"，必须由 fund_safety 发出领域事件，由 risk 的统一状态机接管，而非各自实现。
2. **时序分层**：risk = 交易前决策（pre-trade）；fund_safety = 交易后检测（post-trade）。两者不重叠职责；fund_safety 的"检测"结果若需"拦截/停止"，通过事件流向 risk，不反向调用。
3. **无依赖耦合**：fund_safety 依赖 `shared`（Symbol）；**不依赖** `risk`、`account`、`order`（仅通过领域事件间接协作）。保持 Shared Kernel 边界（ADR-007）。
4. **快照类型不越界**：fund_safety 的 `position_snapshot` 当前为 `dict[Symbol, object]`（FS-2，P3 Deferred）；未来若需强类型，应在 `shared` 层引入 `PositionSnapshot` / `RiskPositionView` Protocol，不 import `account.Position`。

### 2.3 与 ADR-012 的关系

本边界是**已证实的架构事实**（七上下文审查已交叉验证无漂移），非预测型设计，符合 ADR-012 的"允许立即固化"标准。它把"当前无漂移"升级为"未来也不允许漂移"的硬约束，使后续 AI/Codex 在 M9/M14 扩展时有可引用的边界标尺。

## 3. 后果（Consequences）

### 正向

- 将"恰巧没漂移"升级为"不允许漂移"的架构决策，消除交易系统中最危险的"双停止系统"风险。
- 为 M9（规则引擎）、M14（实盘风控）提供明确的上下文归属标尺，减少扩展时的边界争论。
- 与 ADR-002（七上下文）、ADR-007（shared 边界）、ADR-012（证据驱动）形成一致的"边界治理"体系。

### 风险与缓解

- **风险**：未来若出现"交易后需要立即拦截"的强需求（而非仅观测），事件流的延迟可能成为问题。
- **缓解**：此时应在 risk 中新增"post-trade emergency"事件订阅，由统一状态机处理，而非在 fund_safety 新建停止逻辑——本 ADR 已预留该路径（§2.2.1）。

## 4. 采用示例

- **M9 规则引擎扩展**：新增"持仓后异常"规则 → 放 fund_safety（`SafetyCheckRule` 子类），**不**在 risk 重复定义"交易后"规则。
- **M14 实盘风控**：交易所断连需全局停单 → 由 risk 的 Emergency Stop 接管，**不**在 fund_safety 增加 `KillSwitch`。
- **FS-5 闭环**：fund_safety 第 7 轮 Review 的"担忧③边界漂移"在本 ADR 中从 Observation 升级为架构约束。

## 5. 违反信号（供 CDC / 复审检测）

CDC Review 或后续复审中，若出现以下任一，即视为违反本 ADR：

- `fund_safety` 新增 `class KillSwitch` / `class SafetyStop` / 任何"停止交易"语义类型；
- `fund_safety` 直接 import `risk` 或反向调用 risk 的熔断方法；
- `risk` 与 `fund_safety` 同时定义"交易后重复下单检测"或"API 异常检测"两条规则（重复模型）。
