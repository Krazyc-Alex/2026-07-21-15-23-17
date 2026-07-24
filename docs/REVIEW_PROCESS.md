# 模块级审查治理规范（Engineering Governance for Module Reviews）

本规范将"模块级 Architecture Review"从一次性活动固化为可复用的工程治理流程。
适用于 M5（OKX Adapter）之前 domain 各上下文的逐模块审查，以及后续 Milestone 中的定期复审。

---

## 1. 闭环流程（三角色分离）

```
需求 / Specs
     │
     ▼
WorkBuddy 实现（代码 + 单测）
     │
     ▼
WorkBuddy 自查（ruff / mypy --strict / pytest+cov / import-linter / 红线）
     │
     ▼
模块级 Architecture Review（交叉验证：ports / adapters / mapper / repository / 兄弟上下文）
     │
     ▼
GPT 二次裁决（长期架构 / DDD 边界 / 演进成本 / 一致性）
     │
     ▼
WorkBuddy 落地修改
     │
     ▼
重新验证（同自查门禁）
     │
     ▼
Commit（粒度清晰，附验证结论）
     │
     ▼
ADR + Review Archive（记录"为什么"与"裁决"）
```

**核心原则**：实现、审查、裁决由不同角色承担，减少同一模型自我确认带来的偏差。
任何一轮审查报告必须最终形成**四类结论**并归档，禁止停留在"发现一堆问题"状态。

---

## 2. 结论四级分类

每条 finding 必须归入以下一类，且 Won't Fix / P3 必须记录原因：

| 分类 | 含义 | 后续动作 |
|------|------|----------|
| **P0 / P1 立即修复** | 影响正确性、架构边界、未来成本（M5 后成本翻倍者优先） | 本轮落地 |
| **P2 进入 Backlog** | 近期（后续 Milestone）安排 | 建 Backlog 条目，定稿前处理 |
| **P3 仅记录 ADR / 技术债** | 不阻塞开发，但值得留痕 | 写 ADR 或技术债清单 |
| **Won't Fix** | 明确维持现状 | 记录原因，避免未来反复讨论 |

---

## 3. 成本维度 Cost

裁决时不仅看"问题严不严重"，还要看"值不值得现在修"。每条 finding 标注 Cost：

| 等级 | 含义 | 典型工时 |
|------|------|----------|
| **S** | 极小 | < 15 分钟 |
| **M** | 中等 | 约半天 |
| **L** | 较大 | 1~2 天 |
| **XL** | 架构级 | 涉及多模块 / 冻结端口 / 影响后续 Milestone |

> 例：M9（端口周期类型统一）Cost 在 M1 为 S，M5 后为 L——故"现在改"。

---

## 4. 风险维度 Risk

每条 finding 标注**主风险类型**，一眼可知"这到底是什么风险"：

| 类型 | 说明 |
|------|------|
| **Correctness** | 正确性 / 数据错误 / 语义反转 |
| **Performance** | 性能 / 热路径 / 重复计算 |
| **Architecture** | 架构边界 / 端口冻结 / 上下文耦合 |
| **Maintainability** | 可维护性 / 文档准确性 / 类型安全 |
| **Future Evolution** | 未来演进成本（M5/M7/M11 后改动代价翻倍） |

---

## 5. 轮次约束（防无限重构）

> **同一模块原则上最多进行两轮功能性修正；之后仅接受 P0/P1 缺陷或影响后续 Milestone 的问题，其余进入 Backlog 或 ADR。**

目的：保证项目持续向前推进，不因审查能力增强而长期停留在架构打磨阶段。
- 第 1 轮：全面审查 + 落地 P0/P1 + 记录 P2/P3/Won't Fix。
- 第 2 轮（如需）：仅针对第 1 轮落地后暴露的 P0/P1 或新里程碑阻塞项。
- 第 3 轮起：仅接受 P0/P1 缺陷或影响后续 Milestone 的问题。

---

## 6. 审查报告格式要求

每个 finding 至少包含：`编号 / 级别(P0~P3) / 问题 / 证据(文件:行) / 影响 / Cost / Risk / 建议 / 状态(待裁决)`。

报告必备章节：

1. 模块概览（文件清单 + 被引用方）
2. 逐文件审查（含优点）
3. 交叉核验（ports / adapters / mapper / repository / 兄弟上下文）
4. 问题汇总表（含 **Cost × Risk** 两列）
5. 模块评分（自评，分维度）
6. 待用户裁决事项
7. 用户裁决与落地附录（四类结论归档 + 落地明细 + Backlog/技术债/Won't Fix 原因）

---

## 7. 当前进度

```
shared(第1轮) → order(第2轮) → market(第3轮) → strategy(第4轮) → risk → account → fund_safety → ✅ Domain Frozen v1.0 → M5 OKX Adapter
```

domain 全部稳定后，再进入 M5（首次真正连接外部世界；届时 Port / Domain API / Event / Repository 基本冻结，改 Domain 成本显著上升）。

---

## 8. Domain Freeze 闸口（v1.0）

逐模块审查的最终目标不是"无限优化"，而是 **在进入 M5 前完成领域层冻结（Domain Frozen v1.0）**。冻结后，Domain 从"可塑"变为"稳定契约"，M5/M7/M11 适配器与用例在其上构建。

### 8.1 冻结门槛

当以下全部满足，标记 Domain Frozen v1.0：

1. `shared / order / market / strategy / risk / account / fund_safety` 七个上下文均完成 ≥1 轮审查；
2. 各轮 P0/P1 已落地并重新通过自查门禁（ruff 0 / mypy --strict 0 / import-linter 4 契约 KEPT / pytest + cov ≥ 阈值 / 红线 clean）；
3. 剩余项均已归入 P2 Backlog / P3 技术债 / Won't Fix（且原因已记录，可追溯）；
4. 冻结范围内的 **Port 接口、Domain 公共 API、领域事件、Repository 契约** 已交叉核验一致（无孤儿异常、无双轨类型、无 type:ignore 泄露）。

### 8.2 冻结动作（落地时执行）

- 在 `CHANGELOG.md` 追加 `## [Domain Frozen v1.0]` 段落，列出冻结范围与未决项清单；
- 打 git tag `domain-frozen-v1.0`（或等价里程碑标签）；
- 在 `docs/REVIEW_PROCESS.md` 第 7 节进度链标注 `✅ Domain Frozen v1.0`；
- 新建 `docs/DOMAIN_FREEZE.md`（可选）汇总各上下文裁决结论与未决 Backlog。

### 8.3 冻结后变更纪律

> **M5 启动后，不再主动修改 Domain；仅接受 P0/P1 缺陷，或确实阻塞后续 Milestone（M7/M11/M14 等）的问题。**
> 其余改进一律进入 Backlog / ADR，待下一个 Domain 演进窗口（如 v1.1、v2.0）处理。

理由：M5 起 Port / Domain API / Event / Repository 被适配器与用例消费，改 Domain 的扩散成本较 M1 阶段上升一个量级（参考 M9 的 Cost 演变）。冻结纪律是"持续向前"与"架构稳定"之间的最优平衡点。

### 8.4 与轮次约束的关系

- 轮次约束（§5）限制**单个模块**的反复修正；
- 冻结闸口（§8）限制**整个 Domain** 在 M5 后的主动改动；
- 二者共同防止"无限优化 Domain"——前者治模块级抖动，后者治里程碑级范围蔓延。

---

## 9. Cross-Domain Consistency Review（CDC Review，冻结前最终闸口）

Domain Freeze 不应只是"七个上下文都审过"，而应是"整个领域模型作为一个整体经过最终一致性验证"。在逐模块审查全部完成后、执行 §8.2 冻结动作之前，必须执行一轮 **CDC Review**——它不做新的设计，只回答一个问题：

> **Domain 是否可以真正冻结？**

### 9.1 检查项（五项）

| 编号 | 检查维度 | 核查内容 |
| --- | --- | --- |
| CDC-1 | **异常体系一致性** | 是否全部抛领域异常？是否存在孤儿异常（定义但零引用）？是否存在裸 `ValueError`/`Exception`？ |
| CDC-2 | **事件体系一致性** | 是否全部继承 `DomainEvent`？`kw_only` 是否已统一？payload 字段类型是否一致？事件命名规范是否统一？ |
| CDC-3 | **Value Object 一致性** | `validate` / `__post_init__` / `frozen` / 不变量校验是否统一？是否有 VO 缺失校验？ |
| CDC-4 | **Port 一致性** | 参数命名是否统一？Enum / String 边界是否一致（无双轨类型）？Repository 风格是否统一？ |
| CDC-5 | **类型安全** | 是否存在 `Any` / `cast` / `# type: ignore` / `object` 参数？`object` 参数是否为显式维持项（如 R-1）？ |

### 9.2 通过标准

- CDC-1~CDC-5 全部**无 P0/P1 缺陷**；
- 发现的任何不一致均已归入 P2 Backlog / P3 技术债 / Won't Fix（原因可追溯）；
- 输出一份 `docs/reviews/cdc-review.md`，作为 Domain Frozen v1.0 的附录证据。

### 9.3 与 §8 的关系

```
逐模块审查（shared→order→market→strategy→risk→account→fund_safety）
     │  每轮产出四类结论 + Cost/Risk 归档
     ▼
CDC Review（§9，整体一致性验证，五项检查）
     │  通过
     ▼
Domain Freeze（§8.2：CHANGELOG + git tag domain-frozen-v1.0 + DOMAIN_FREEZE.md）
     │
     ▼
M5 OKX Adapter（冻结后纪律生效，Domain 不再主动改动）
```

CDC Review 是冻结闸口（§8）的**前置校验**：只有 CDC 通过，才执行 §8.2 的冻结动作。
