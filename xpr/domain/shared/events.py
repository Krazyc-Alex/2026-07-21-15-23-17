"""领域事件基类 — 所有领域事件的统一抽象。

DomainEvent 使用 UUID 自动生成 event_id 和 UTC 时间戳 occurred_at，
子类无需手动设置（P0-004 修正）。
依据 ARCH-013（领域事件驱动）、AI-050（关键路径日志）。

事件特征：
    - 不可变（frozen=True）
    - 天然唯一（UUID 自动生成）
    - 时间戳自动填充（UTC）
    - 可携带附加上下文

子类模式：
    @dataclass(frozen=True)
    class OrderSubmitted(DomainEvent):
        client_order_id: ClientOrderId = ClientOrderId("")
        symbol: Symbol = Symbol("")
        side: OrderSide = OrderSide.BUY

kw_only 演进（ADR-009）：
    基类使用 kw_only=True，使其字段成为 keyword-only，不参与子类字段的
    位置顺序检查。因此子类可以自由添加**无默认值**的必填字段
    （例如 M7 的 CandleClosedEvent.candle: Candle），不会触发
    "non-default argument follows default argument" 错误。
    这是 Shared Kernel 的一次性演进，替代了让每个 payload 字段被迫携带
    人造默认值（如 Symbol("")）的旧模式。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID, uuid4


@dataclass(frozen=True, kw_only=True)
class DomainEvent:
    """所有领域事件的基类。

    领域事件是已发生的事实，不可变。event_id 和 occurred_at 自动生成，
    子类无需手动设置。

    使用 kw_only=True：所有字段为 keyword-only，解除子类"必填字段必须
    在默认值字段之前"的约束，支持子类添加无默认值的 payload 字段
    （ADR-009，方案 B）。

    Attributes:
        event_id: 事件唯一标识（UUID，自动生成）。
        occurred_at: 事件发生时间（UTC，自动生成）。
        aggregate_id: 聚合根 ID（子类可覆盖默认值）。
        context: 附加上下文（可选，用于追踪/调试）。
    """

    event_id: UUID = field(default_factory=uuid4)
    occurred_at: datetime = field(default_factory=lambda: datetime.now(UTC))
    aggregate_id: str = ""
    context: dict[str, object] = field(default_factory=dict)
