# ADR-002: DDD 七限界上下文划分

- **状态**: Accepted
- **日期**: 2026-07-22
- **决策者**: XPR Team
- **规范依据**: ARCH-020, DIR-010 ~ DIR-040

## 上下文

量化交易系统涵盖行情数据、订单管理、风控、策略、账户、资金安全等多个子域。如果将这些逻辑混在一起，会导致：

1. 修改风控规则时可能影响订单状态机
2. 不同子域的概念冲突（如 "Position" 在账户和风控中含义不同）
3. 团队无法并行开发不同模块

## 决策

将 Domain 划分为 7 个限界上下文（Bounded Context）：

| 上下文 | 职责 | 关键实体/值对象 |
|--------|------|----------------|
| `shared` | 跨上下文共享原语 | Result, DomainEvent, RuntimeMode, 常量, NewType |
| `order` | 订单生命周期管理 | Order, OrderRequest, OrderStateMachine, Fill |
| `risk` | 风险检查与熔断 | RiskRule, RiskCheckResult, CircuitBreaker |
| `strategy` | 策略信号生成 | StrategyBase, Signal, StrategyState |
| `market` | 行情数据模型 | Candle, Tick, OrderBook, MarketEvent |
| `account` | 账户与持仓 | Position, Balance, AccountSummary |
| `fund_safety` | 资金安全审计 | SafetyCheckRule, FundSafetyContext |

**跨上下文通信规则**：
- 同步调用：通过 shared 的类型（NewType、Result）传递
- 异步通知：通过 DomainEvent 事件发布
- 禁止：上下文 A 直接 import 上下文 B 的内部类（仅可 import shared）

## 结果

**正面**：
- 每个上下文可独立演进，如 `fund_safety` 可独立增加安全检查规则
- 概念边界清晰：`Position` 在 account 上下文表示持仓实体，在 risk 上下文仅作为风险检查的输入快照
- M1 阶段 7 上下文全部实现，import-linter 验证无跨上下文违规

**负面**：
- 某些概念需要在多个上下文中重复定义（如 Symbol 在 shared 中定义一次，但各上下文需要 import）
- 上下文边界需要团队共识，新成员需要学习成本
