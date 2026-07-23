"""账户端口 — 账户信息查询的抽象接口。

依据 ARCH-045（账户端口定义）、ARCH-053（端口只依赖领域层）。
端口由适配器层实现（OKX REST 适配器 / 回测模拟账户）。
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from xpr.domain.account.balance import AccountSummary, Balance
from xpr.domain.account.position import Position
from xpr.domain.shared.types import Symbol


class AccountPort(ABC):
    """账户端口抽象基类。

    定义账户信息查询接口，由适配器层实现。
    实盘模式由 OKX REST 适配器实现，回测模式由模拟账户实现。

    依据 ARCH-045：账户端口是系统唯一的账户抽象边界。
    """

    @abstractmethod
    async def get_balance(self) -> Balance:
        """查询账户余额。

        Returns:
            账户余额实体。
        """

    @abstractmethod
    async def get_position(self, symbol: Symbol) -> Position | None:
        """查询单个仓位。

        Args:
            symbol: 交易对。

        Returns:
            仓位实体，无持仓时返回 None。
        """

    @abstractmethod
    async def get_all_positions(self) -> list[Position]:
        """查询所有持仓。

        Returns:
            持仓列表。
        """

    @abstractmethod
    async def get_account_summary(self) -> AccountSummary:
        """查询账户汇总信息。

        包含余额、持仓、未实现盈亏等。

        Returns:
            账户汇总信息。
        """

    @abstractmethod
    async def set_leverage(self, symbol: Symbol, leverage: int) -> None:
        """设置杠杆倍数。

        Args:
            symbol: 交易对。
            leverage: 杠杆倍数（1-100）。
        """
