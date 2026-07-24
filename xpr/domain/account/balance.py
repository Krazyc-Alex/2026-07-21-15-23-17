"""账户余额实体 — 可用余额、冻结余额、保证金余额。

依据 ARCH-024（账户上下文）、PRD-030~036（账户管理需求）。

Balance 是可变实体，随交易和行情实时更新。
对外通过快照保证一致性。
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from xpr.domain.account.position import Position
from xpr.domain.shared.types import Timestamp


@dataclass
class Balance:
    """账户余额。

    反映 OKX 账户资金状态。所有金额以 USDT 计价。

    Attributes:
        currency: 币种（如 "USDT"）。
        total: 总余额（= 可用 + 冻结）。
        available: 可用余额（可用于开仓）。
        frozen: 冻结余额（挂单占用保证金）。
        equity: 账户权益（= 总余额 + 未实现盈亏）。
        timestamp: 最后更新时间（Unix 毫秒）。
    """

    currency: str
    total: Decimal
    available: Decimal
    frozen: Decimal
    equity: Decimal = Decimal("0")
    timestamp: Timestamp = Timestamp(0)

    @property
    def has_available_balance(self) -> bool:
        """是否有可用余额（available > 0）。

        仅表达"可用余额是否大于 0"，不承载阈值语义。
        真实的保证金充足性检查由 ``can_cover_margin`` 承担。
        """
        return self.available > 0

    def can_cover_margin(self, required_margin: Decimal) -> bool:
        """检查可用余额是否足以覆盖所需保证金。

        Args:
            required_margin: 所需保证金金额。

        Returns:
            True 如果可用余额 >= 所需保证金。
        """
        return self.available >= required_margin

    @property
    def utilization_rate(self) -> Decimal:
        """资金利用率。

        利用率 = 冻结 / 总余额。越高表示可用资金越少。
        """
        if self.total == 0:
            return Decimal("0")
        return self.frozen / self.total


@dataclass
class AccountSummary:
    """账户汇总信息。

    聚合余额和仓位信息，用于风控检查和 Dashboard 展示。

    Attributes:
        balance: 账户余额。
        positions: 当前持仓列表。
        total_unrealized_pnl: 总未实现盈亏。
        total_margin_used: 已用保证金总额。
        timestamp: 最后更新时间。
    """

    balance: Balance
    positions: list[Position]
    total_unrealized_pnl: Decimal = Decimal("0")
    total_margin_used: Decimal = Decimal("0")
    timestamp: Timestamp = Timestamp(0)

    @property
    def total_equity(self) -> Decimal:
        """账户总权益 = 余额权益。"""
        return self.balance.equity

    @property
    def has_open_positions(self) -> bool:
        """是否有持仓。"""
        return any(p.is_open for p in self.positions)
