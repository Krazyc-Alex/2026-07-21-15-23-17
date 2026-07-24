# ADR-012：Evidence-driven Refactoring（证据驱动重构）

- **状态**：Accepted
- **日期**：2026-07-24
- **决策者**：GPT（架构师裁决）/ WorkBuddy（落地）
- **关联**：ADR-007（shared 边界）、ADR-009（DomainEvent kw_only）、ADR-010（审查治理）、ADR-011（CDC Review）、REVIEW_PROCESS.md §9

## 1. 背景（Context）

我们在 M4 之后建立了一套 Domain Freeze 前的工程治理体系：

- 模块级 Architecture Review（交叉验证）
- ADR 决策记录
- Cost × Risk 双维度
- 两轮功能性修正上限
- Domain Freeze 闸口
- CDC Review 最终一致性闸口

但 R-1（`RiskContext`）的裁决暴露了一个尚未明确写下来的空白：

> **什么时候允许进入 Domain 的抽象，是"已证实的需求"，什么时候只是"对未来的预测"？**

`RiskRule.check(**kwargs)` 当前是弱类型，但项目里**没有任何一个 Concrete Rule**。若现在抽 `RiskContext`，必然退化成 `balance=None, position=None, market=None...` 的巨型 DTO——这正是"基于预测的设计"。裁决将其降为 P3 技术债是正确的，但这依赖于个人克制，而非明文标准。

本 ADR 把这条标准固化，使其可引用、可复核、可对抗"无限优化"的冲动。

## 2. 决策（Decision）

### 2.1 允许立即修改（满足任意一项即可）

| 触发条件 | 类别 | 示例 |
|---------|------|------|
| 已发现 Bug | Correctness | 计算错误、状态机非法转换 |
| 类型错误 | Correctness | mypy 报错、`Any`、`# type: ignore` |
| 一致性错误 | Architecture | 孤儿异常、裸 `ValueError`、枚举/字符串边界不统一 |
| 文档错误 | Maintainability | docstring 承诺不存在的行为、文档与代码不符 |
| **已存在重复实现（≥2）** | Maintainability | 三层都做 Interval↔CandleInterval 转换 |
| 会阻塞后续 Milestone | Future Evolution | M5 适配器依赖的接口缺口 |

### 2.2 不允许修改（仅因以下理由，一律禁止）

- "以后可能会用到"
- "未来应该更优雅"
- "理论上更合理"
- "提前设计" / "预测未来"

### 2.3 抽象升级门槛（Abstraction Upgrade Gate）

```
Concrete A
Concrete B
Concrete C
        │
        ▼
发现重复模式（≥2 真实实现共同推动）
        │
        ▼
CDC Review 确认重复成立
        │
        ▼
ADR 批准（记录抽象形态与适用边界）
        │
        ▼
抽象进入 Domain
```

而不是：

```
猜测未来
      │
      ▼
先设计 Context / Base / DTO
```

任何进入 Domain 的抽象，必须能回答：

> **"哪两个（或更多）真实实现，共同推动了这个抽象？"**

若答不出，则留在 P3 技术债，待证据出现。

## 3. 后果（Consequences）

### 正向

- R-1（`RiskContext`）、S-5（Interval Helper）、A-2（`Currency` NewType）等"预测型"提案有了统一的否决/降级标尺，不必每轮重新辩论。
- 与 Domain Freeze 纪律天然契合：冻结前只修正**已证实**的问题，不引入基于预测的新设计。
- 与 CDC Review（ADR-011）互补：CDC 验证"整体一致性"，本 ADR 验证"单个抽象的入场资格"。

### 风险与缓解

- **风险**：可能让一个"确实将来需要"的抽象晚一个周期才进入。
- **缓解**：这正是对抗"无限优化 Domain"的代价，是可接受的。一旦 M11 出现真实 Concrete Rule 重复，按 2.3 门槛可在一次 CDC/ADR 内快速补齐，成本远低于提前预测导致的巨型 DTO 返工。
- **边界**：本 ADR 不禁止"修复已证实的弱类型"（如 R-1 若将来有两个 Concrete Rule 都传相同字段，则升级为允许）。它禁止的是"无证据时的提前抽象"。

## 4. 与现有治理的关系

| 机制 | 角色 | 与本 ADR 的关系 |
|------|------|----------------|
| ADR | 决策记录 | 本 ADR 是"抽象入场"的引用标尺 |
| Cost × Risk | 决策维度 | 本 ADR 的 2.1/2.2 是 Risk=Future Evolution 时的具体判定表 |
| 两轮修正上限 | 模块约束 | 防止模块级反复重构 |
| Domain Freeze | 里程碑闸口 | 冻结期内本 ADR 是"为何不引入新抽象"的首选依据 |
| CDC Review | 最终闸口 | 2.3 门槛的"确认重复"步骤由 CDC 执行 |

## 5. 采用示例

- **R-1 `RiskContext`** → 当前 0 个 Concrete Rule，无重复证据 → **P3 技术债**（Won't Fix 当前形态，待 M11）。
- **S-5 Interval Helper** → 当前仅 1 个转换点，无重复 → **P3**（等 Market/Strategy/Execution 三层都转换后再抽）。
- **A-2 `Currency` NewType** → 当前仅 USDT 单币种，无多资产证据 → **P3**（多资产出现时再抽）。
- **M-2 Candle Invariant** → 已证实：坏数据会污染指标（Correctness，影响回测-实盘一致性）→ **P1 立即修**（注意：这是"已证实的 Bug 风险"，非预测）。
