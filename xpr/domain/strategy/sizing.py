"""仓位 Sizing 规则 — 抽象基类。

依据 ARCH-022（策略上下文）、STRAT-070~080（仓位 sizing）。

Sizing 规则决定每次交易的仓位大小。
M1 仅定义抽象接口，具体实现在 M11 策略实现中完成。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from decimal import Decimal

from xpr.domain.account.balance import Balance
from xpr.domain.strategy.signal import Signal


class SizingRule(ABC):
    """仓位 Sizing 规则抽象基类。

    所有 sizing 规则继承此类，实现 calculate_size 方法。
    规则是纯逻辑，不执行 IO 操作。

    依据 STRAT-070：仓位 sizing 基于信号强度和账户余额。
    """

    @property
    @abstractmethod
    def name(self) -> str:
        """规则名称。"""

    @abstractmethod
    def calculate_size(
        self,
        signal: Signal,
        balance: Balance,
        leverage: int,
    ) -> Decimal:
        """计算仓位大小（合约张数）。

        Args:
            signal: 交易信号（含方向和强度）。
            balance: 账户余额。
            leverage: 杠杆倍数。

        Returns:
            建议的仓位大小（合约张数）。

        Raises:
            SizingError: 计算失败。
        """
