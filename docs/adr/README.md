# Architecture Decision Records (ADR)

本目录记录 XPR 量化交易系统的架构决策。每条 ADR 记录一个重要决策的上下文、选择和后果。

## ADR 列表

| 编号 | 标题 | 状态 | 日期 |
|------|------|------|------|
| [ADR-001](ADR-001-hexagonal-architecture.md) | 六边形架构（Ports & Adapters） | Accepted | 2026-07-22 |
| [ADR-002](ADR-002-ddd-seven-contexts.md) | DDD 七限界上下文划分 | Accepted | 2026-07-22 |
| [ADR-003](ADR-003-result-typealias.md) | Result 类型使用 TypeAlias | Accepted | 2026-07-22 |
| [ADR-004](ADR-004-di-generic-registration.md) | DI 容器 Generic 类型注册 | Accepted | 2026-07-22 |
| [ADR-005](ADR-005-runtime-mode-enum.md) | RuntimeMode 枚举设计 | Accepted | 2026-07-22 |
| [ADR-006](ADR-006-net-position-mode.md) | 单向持仓模式（net mode） | Accepted | 2026-07-22 |
| [ADR-007](ADR-007-shared-boundary.md) | shared 模块的边界规则 | Accepted | 2026-07-24 |
| [ADR-008](ADR-008-time-representation.md) | 时间表示的规范 | Accepted | 2026-07-24 |
| [ADR-009](ADR-009-domainevent-kw-only.md) | DomainEvent 演进为 kw_only=True | Accepted | 2026-07-24 |
| [ADR-010](ADR-010-review-governance.md) | 模块级审查治理流程（Cost/Risk/轮次约束） | Accepted | 2026-07-24 |
| [ADR-011](ADR-011-cdc-review-gate.md) | Domain Freeze 前新增 CDC Review 最终闸口 | Accepted | 2026-07-21-15-23-17 |
| [ADR-012](ADR-012-evidence-driven-refactoring.md) | Evidence-driven Refactoring（证据驱动重构） | Accepted | 2026-07-24 |
| [ADR-013](ADR-013-risk-fundsafety-boundary.md) | Risk / FundSafety 上下文边界 | Accepted | 2026-07-24 |
| [ADR-014](ADR-014-okx-adapter-bundle.md) | OKX 适配器 Bundle 暴露生命周期句柄 | Accepted | 2026-07-27 |
| [ADR-015](ADR-015-runtime-mode-resolution-paper-default.md) | Runtime Mode Resolution and Fail-Safe Paper Default | Accepted | 2026-07-27 |
| [ADR-016](ADR-016-runtime-mode-composition-gate.md) | Runtime Mode Component Composition Gate | Accepted | 2026-07-27 |
| [ADR-017](ADR-017-trading-engine-responsibility-boundary.md) | Trading Engine 职责边界 | Accepted | 2026-07-29 |
| [ADR-018](ADR-018-strategy-layer-boundary-and-signal-lifecycle.md) | 策略层边界与 Signal 生命周期 | Accepted | 2026-07-29 |
| [ADR-019](ADR-019-backtest-execution-boundary.md) | 回测执行边界 | Accepted | 2026-07-29 |
| [ADR-020](ADR-020-simulation-broker-boundary.md) | Simulation Broker Boundary | Accepted | 2026-07-29 |
| [ADR-021](ADR-021-position-quantity-unit-contract.md) | Position Quantity Unit Contract | Accepted | 2026-07-30 |
| [ADR-022](ADR-022-execution-readiness-boundary.md) | Execution Readiness Boundary | Accepted | 2026-08-07 |
| [ADR-023](ADR-023-private-execution-event-boundary.md) | Private Execution Event Boundary | Accepted | 2026-08-08 |
| [ADR-024](ADR-024-fill-derivation-from-orders.md) | Fill Derivation from the Orders Channel | Accepted | 2026-12-02 |

## 规则

- 一条 AIR 对应一个不可逆的架构决策
- 状态流：Proposed -> Accepted -> Superseded（不接受 Rejected，被否决的提案不记录）
- 被 Supersede 的 ADR 保留原文，在头部标注替代者编号
- 新 ADR 编号递增，不复用
