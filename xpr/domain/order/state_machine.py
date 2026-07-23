"""订单状态机 — 管理订单状态转换。

依据 ARCH-020（订单上下文状态机）、PRD-011~018（交易功能需求）。

状态转换图：
    PENDING → SUBMITTED → PARTIALLY_FILLED → FILLED
                      ↘                    ↘
                       CANCELLED            CANCELLED
                      ↘
                       REJECTED
                      ↘
                       EXPIRED

合法转换：
    PENDING → SUBMITTED
    SUBMITTED → PARTIALLY_FILLED | FILLED | CANCELLED | REJECTED | EXPIRED
    PARTIALLY_FILLED → PARTIALLY_FILLED | FILLED | CANCELLED
    终态（FILLED/CANCELLED/REJECTED/EXPIRED）不可转换
"""

from __future__ import annotations

from xpr.domain.order.exceptions import OrderStateTransitionError
from xpr.domain.order.value_objects import OrderStatus


class OrderStateMachine:
    """订单状态机。

    管理订单状态的合法转换。所有状态变更必须经过此状态机验证。

    使用方式：
        machine = OrderStateMachine()
        machine.transition(order, OrderStatus.SUBMITTED)

    状态机是无状态的（不持有订单引用），可安全共享。
    """

    # 合法转换映射：{当前状态: {允许的目标状态集合}}
    _TRANSITIONS: dict[OrderStatus, frozenset[OrderStatus]] = {
        OrderStatus.PENDING: frozenset(
            {
                OrderStatus.SUBMITTED,
                OrderStatus.REJECTED,
            }
        ),
        OrderStatus.SUBMITTED: frozenset(
            {
                OrderStatus.PARTIALLY_FILLED,
                OrderStatus.FILLED,
                OrderStatus.CANCELLED,
                OrderStatus.REJECTED,
                OrderStatus.EXPIRED,
            }
        ),
        OrderStatus.PARTIALLY_FILLED: frozenset(
            {
                OrderStatus.PARTIALLY_FILLED,
                OrderStatus.FILLED,
                OrderStatus.CANCELLED,
            }
        ),
        OrderStatus.FILLED: frozenset(),
        OrderStatus.CANCELLED: frozenset(),
        OrderStatus.REJECTED: frozenset(),
        OrderStatus.EXPIRED: frozenset(),
    }

    def can_transition(self, from_status: OrderStatus, to_status: OrderStatus) -> bool:
        """检查状态转换是否合法。

        Args:
            from_status: 当前状态。
            to_status: 目标状态。

        Returns:
            True 如果转换合法。
        """
        allowed = self._TRANSITIONS.get(from_status, frozenset())
        return to_status in allowed

    def transition(self, order: object, to_status: OrderStatus) -> None:
        """执行状态转换。

        验证转换合法性后更新订单状态。

        Args:
            order: 订单实体（需有 status 属性）。
            to_status: 目标状态。

        Raises:
            OrderStateTransitionError: 非法状态转换。
        """
        from_status = order.status  # type: ignore[attr-defined]
        if not self.can_transition(from_status, to_status):
            raise OrderStateTransitionError(from_status.value, to_status.value)
        order.status = to_status  # type: ignore[attr-defined]

    def get_allowed_transitions(self, status: OrderStatus) -> frozenset[OrderStatus]:
        """获取当前状态的合法目标状态集合。

        Args:
            status: 当前状态。

        Returns:
            允许转换的目标状态集合。
        """
        return self._TRANSITIONS.get(status, frozenset())

    @property
    def terminal_states(self) -> frozenset[OrderStatus]:
        """终态集合。"""
        return frozenset(
            {
                OrderStatus.FILLED,
                OrderStatus.CANCELLED,
                OrderStatus.REJECTED,
                OrderStatus.EXPIRED,
            }
        )
