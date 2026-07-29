"""持仓账本端口 — backtest 模拟持仓状态真相源的抽象边界（M10 DP-10）。

ADR-020 Decision 4：SimulationBroker（S2）与 SimulationAccount（S5）依赖此端口，
PositionLedger（use_cases, 10.4）实现之。端口仅依赖 domain 类型，保持 ports 层纯净
（不依赖 use_cases / infrastructure / entry），满足 import-linter「Ports 无技术依赖」。

禁止进入端口（DP-10）：trades() / equity_curve() / metrics() —— 属
State → Ledger → Metrics 应用层分析能力，留作 PositionLedger 应用层方法，
由 BacktestRunner / Metrics 直消费，不污染执行端口。
"""

from __future__ import annotations

from abc import ABC, abstractmethod

from xpr.domain.account.balance import AccountSummary, Balance
from xpr.domain.account.position import Position
from xpr.domain.order.entities import Fill
from xpr.domain.shared.types import Symbol


class PositionLedgerPort(ABC):
    """持仓账本端口抽象基类。

    backtest 下模拟持仓状态的唯一真相源边界。适配器层（SimulationBroker /
    SimulationAccount）经此端口写入 fill、读取持仓/余额/账户汇总，不直接持有
    应用层状态。
    """

    @abstractmethod
    def apply_fill(self, fill: Fill) -> Position:
        """应用一笔成交，更新并返回对应交易对的持仓。"""

    @abstractmethod
    def get_position(self, symbol: Symbol) -> Position | None:
        """查询指定交易对的当前持仓；无持仓返回 None。"""

    @abstractmethod
    def get_all_positions(self) -> list[Position]:
        """查询全部当前持仓列表。"""

    @abstractmethod
    def get_balance(self) -> Balance:
        """查询当前账户余额快照。"""

    @abstractmethod
    def get_account_summary(self) -> AccountSummary:
        """查询账户汇总（余额 + 持仓 + 汇总指标）。"""
