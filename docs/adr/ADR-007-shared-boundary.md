# ADR-007: shared 模块的边界规则

- **状态**: Accepted
- **日期**: 2026-07-24
- **决策者**: XPR Team（评审裁决）
- **规范依据**: ARCH-011（领域层零外部依赖）、AI-028（domain 无 infra 依赖）

## 上下文

`xpr/domain/shared/` 是共享内核，当前已承载：`types`、`result`、`events`、`constants`、
`environment`。随着项目推进，下列对象极易被随手塞进 `shared`：

- `money`（金额/币种运算）
- `clock`（当前时间提供器）
- `id_generator`（UUID/确定性 ID 生成）
- 业务特定的 `errors` / `exceptions`

这是 DDD 项目的经典反模式：**`shared` 最终退化成 `utils`**——任何"不知道放哪"的代码都堆进来，
导致共享内核膨胀、耦合蔓延、职责模糊，反而破坏六边形架构的清晰边界。

## 决策

`shared` 模块**只允许放置同时满足以下全部条件的对象**：

1. **真正跨多个限界上下文共享**（≥2 个上下文使用，而非单一上下文内部概念）；
2. **不依赖任何具体业务语义**（不绑定 order/market/risk 等领域逻辑）；
3. **不依赖基础设施**（无 IO、无第三方 SDK、无配置读取）。

### 允许放入 shared（当前已符合）

| 对象 | 理由 |
|---|---|
| `types.py` 的 NewType（Symbol/Price/Quantity/Timestamp/ClientOrderId/...） | 全领域通用的值类型 |
| `result.py` 的 `Success`/`Failure`/`Result` | 跨层错误处理原语 |
| `events.py` 的 `DomainEvent` 基类 | 事件驱动基础设施 |
| `constants.py` 的**协议级**常量（TICK_SIZE/CONTRACT_VALUE/INTERVAL_*） | OKX 协议规格，非业务参数 |
| `environment.py` 的 `RuntimeMode` | 运行模式枚举，DI 注入依据 |

### 禁止/需谨慎放入 shared

| 候选 | 处置 |
|---|---|
| `money` / `clock` / `id_generator` | 若仅单一上下文使用 → 放该上下文内；若确需全局 → 单独建 `xpr/domain/shared/kit/` 子包并显式文档化，禁止平铺 |
| 业务特定 `errors` | 放各自上下文的 `exceptions.py`，不要提升到 shared |
| 风控/仓位等业务可调参数 | **禁止**放入 shared（见 ADR 风控单一来源约定：仅在 `config/schema.py`） |
| 通用工具函数（format/parse） | 禁止；归入 `infrastructure` 或对应适配器，shared 不做工具箱 |

### 守护机制

- 新文件加入 `shared/` 前，必须在 PR 中说明"满足上述 3 条"并引用本 ADR。
- `import-linter` 的 `domain` 契约已禁止 shared 反向依赖业务上下文（AI-028）。
- 周期性（每 Milestone）审查 `shared/` 是否出现"本应属于某上下文"的对象。

## 结果

**正面**：
- 防止共享内核无界膨胀，保持六边形架构边界清晰。
- 明确"放哪"的判断标准，降低后续 Contributor 的决策成本。

**负面**：
- 需要持续纪律维护（轻量，靠 PR 审查 + 周期性自查）。
