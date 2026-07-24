# ADR-009：DomainEvent 演进为 kw_only=True

- 状态：已采纳（2026-07-24）
- 决策人：架构审查裁决（GPT 二次裁决）
- 关联：domain/market 审查 M-7；P0-004（事件自动 ID/时间）

## 背景

领域事件统一继承 `DomainEvent`（frozen dataclass，含 event_id/occurred_at/aggregate_id/context 四个默认值字段）。

M7 行情推送需要实现 `CandleClosedEvent(candle: Candle)`，使事件携带 payload。但 dataclass 的硬性约束是：**无默认值字段必须出现在有默认值字段之前**。由于基类四个字段均有默认值，`CandleClosedEvent` 若加无默认值的 `candle` 字段会触发：

```
TypeError: non-default argument 'candle' follows default argument
```

审查报告提出三种方案：
- 方案 a：`candle: Candle | None = None`（payload 被迫带人造默认值，消费方需判空）；
- 方案 b：`DomainEvent` 加 `kw_only=True`，解除约束；
- 方案 c：事件只带 symbol+interval+close_time，策略回查行情缓存（增加查询成本与一致性风险）。

## 决策

采用 **方案 b**：给 `DomainEvent` 加 `kw_only=True`。

理由：
1. 一次性 Shared Kernel 演进，影响全部事件子类，但收益永久——所有未来事件都能自由添加必填 payload 字段。
2. 父类字段变为 keyword-only 后不再计入子类的位置顺序，子类可立即添加无默认值字段而无需改动父类之外的任何代码。
3. 现有全部事件构造调用均为关键字参数（`OrderSubmitted(client_order_id=...)` 等），`kw_only=True` 零破坏。
4. 避免了方案 a 的"默认值哨兵污染领域语义"与方案 c 的"查询耦合 + 缓存一致性风险"。

## 影响范围

- `xpr/domain/shared/events.py`：`@dataclass(frozen=True, kw_only=True)`。
- 子类（order/events.py ×4、risk/events.py ×3、market/events.py ×1）无需改动；其新增无默认值字段现在合法。
- 仅影响构造调用方式：今后所有事件字段必须关键字传入（与现有风格一致，无行为变更）。

## 反模式（此后禁止）

- 在事件类中用 `field(default=...)` 为人造 payload 提供哨兵默认值（如 `candle: Candle = None` 后再判空），以规避默认值顺序约束——应改用 `kw_only` 基类直接声明必填字段。

## 审查裁决索引

- M-7（domain/market 审查）："✅ 方案 B（Shared Kernel 演进）"
