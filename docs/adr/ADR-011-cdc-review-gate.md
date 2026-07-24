# ADR-011：Domain Freeze 前新增 Cross-Domain Consistency Review（CDC Review）闸口

- 状态：Accepted
- 日期：2026-07-24
- 决策人：GPT（架构裁决）/ WorkBuddy（落地）
- 关联：ADR-010（审查治理）、REVIEW_PROCESS.md §8 / §9

## 背景

逐模块审查（shared → order → market → strategy → risk → account → fund_safety）已固化为 Domain Freeze 前的质量闸门。但"每个模块都审过"不等于"领域模型作为整体一致"——孤儿异常、双轨类型、事件 payload 风格分裂等问题可能跨模块存在，单模块审查难以发现。

用户提出：在 Domain Freeze 前，增加一个统一的 **Cross-Domain Consistency Review（CDC Review）** 作为最终闸口，把"交叉验证"从隐性动作升级为显式里程碑闸口。

## 决策

在 Domain Freeze（REVIEW_PROCESS.md §8）的冻结动作（§8.2）之前，必须执行一轮 **CDC Review**，覆盖五项检查：

1. **异常体系一致性**：全部抛领域异常、无孤儿异常、无裸 `ValueError`；
2. **事件体系一致性**：全部继承 `DomainEvent`、统一 `kw_only`、payload 类型与命名一致；
3. **Value Object 一致性**：`validate` / `__post_init__` / `frozen` / 不变量校验统一；
4. **Port 一致性**：参数命名、Enum/String 边界、Repository 风格统一（无双轨类型）；
5. **类型安全**：无 `Any` / `cast` / `# type: ignore` 泄露，`object` 参数须为显式维持项。

CDC Review **不做新设计**，只回答"Domain 是否可以真正冻结"。通过后才执行 §8.2 冻结动作（CHANGELOG + git tag `domain-frozen-v1.0` + 可选 `docs/DOMAIN_FREEZE.md`）。

## 理由

- 与已建立的审查治理一致：实现 → 审查 → 裁决 → 落地 → 验证 → 归档，CDC 是整体层面的终检。
- 将"整体一致性"从依赖个人交叉核验，变为可审计、可重复的里程碑闸口，避免 M5 后适配器消费冻结 Domain 时暴露跨模块不一致。
- 成本极低：复用既有审查基础设施（grep / mypy / import-linter），不引入新工具。

## 后果

- 正向：Domain Freeze 的置信度从"模块级通过"提升到"整体一致性通过"。
- 负向：冻结前多一轮审查动作（成本 S~M，一次性）。
- 约束：CDC 发现的缺陷同样按四级结论（P0/P1 立即修、P2 Backlog、P3 技术债、Won't Fix）归档，不阻塞冻结除非为 P0/P1。

## 替代方案（否决）

- 不做 CDC，仅依赖逐模块审查：否决，因跨模块一致性问题（孤儿异常、双轨类型）单模块审查已证明会遗漏（如 InvalidSignalError、CandleInterval 双轨）。
- 把 CDC 检查项并入每轮模块审查：否决，因模块审查聚焦局部，整体视角需独立一轮。
