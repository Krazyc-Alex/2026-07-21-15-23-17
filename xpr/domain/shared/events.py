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
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import UTC, datetime
from uuid import UUID, uuid4


@dataclass(frozen=True)
class DomainEvent:
    """所有领域事件的基类。

    领域事件是已发生的事实，不可变。event_id 和 occurred_at 自动生成，
    子类无需手动设置。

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
