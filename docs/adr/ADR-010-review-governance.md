# ADR-010：模块级审查治理流程（Engineering Governance）

- 状态：Accepted
- 日期：2026-07-24
- 关联：docs/REVIEW_PROCESS.md（操作手册）

## 背景（Context）

项目进入 M5（OKX Adapter）前的 domain 质量治理阶段，已形成"实现 → 架构审查 → 裁决 → 落地"的闭环。
前几轮审查（shared / order / market）暴露两类治理缺口：

1. 发现问题容易陷入"全部修"的无限重构循环，缺乏"该不该现在修"的决策框架。
2. 单看严重性不足以支撑裁决——同一 P1 在 M1 改是 15 分钟，在 M5 后是 1~2 天。

用户（架构师角色）在 market 轮裁决后提出两项升级：增加 **Cost（修改成本）** 与 **Risk（风险类型）** 维度，
并补充一条团队约束：同一模块原则上最多两轮功能性修正。

## 决策（Decision）

将模块级审查固化为工程治理流程，写入 `docs/REVIEW_PROCESS.md`，并遵循：

1. **结论四级分类**：P0/P1 立即修复 · P2 进 Backlog · P3 记 ADR/技术债 · Won't Fix 记录原因。
2. **Cost 维度**：S(<15min) / M(半天) / L(1~2天) / XL(架构级)。
3. **Risk 维度**：Correctness / Performance / Architecture / Maintainability / Future Evolution。
4. **轮次约束**：同一模块最多两轮功能性修正，之后仅接受 P0/P1 或影响后续 Milestone 的问题。

## 后果（Consequences）

- 正面：裁决从"拍脑袋"变为可量化（严重性 × 成本 × 风险）；Won't Fix 留痕避免反复讨论；
  ADR 持续积累"为什么这样写"；项目节奏稳定向前，不被审查能力带偏。
- 负面：每条 finding 需多填 Cost/Risk 两列，报告撰写成本略增（一次性的流程纪律）。
- 中性：该流程不替代 CI 门禁（ruff/mypy/pytest/import-linter），而是其上游的质量关卡。
