"""SimulationAccount — 回测模拟账户（M10 Step 10.4）。

ADR-020 / DP-17：实现 ``AccountPort``（async），**零状态**，委托 ``PositionLedgerPort``。
不持有 ``_balance`` / ``_positions``（避免与 PositionLedger 双真相源）。

注意 ``AccountPort``(async) 与 ``PositionLedgerPort``(sync) 接口差异：async 方法内
直接调用 sync ledger，无 await 反依赖，import-linter 合规（adapters→ports）。

禁止引入实盘/分层违规依赖（OKX 适配器 / aiohttp / websocket）（E5）。
"""

from __future__ import annotations

from xpr.domain.account.balance import AccountSummary, Balance
from xpr.domain.account.position import Position
from xpr.domain.shared.types import Symbol
from xpr.ports.account_port import AccountPort
from xpr.ports.ledger_port import PositionLedgerPort


class SimulationAccount(AccountPort):
    """回测模拟账户 —— AccountPort 的 backtest 实现（只读 facade）。"""

    def __init__(self, ledger: PositionLedgerPort) -> None:
        self._ledger = ledger

    async def get_balance(self) -> Balance:
        return self._ledger.get_balance()

    async def get_position(self, symbol: Symbol) -> Position | None:
        return self._ledger.get_position(symbol)

    async def get_all_positions(self) -> list[Position]:
        return self._ledger.get_all_positions()

    async def get_account_summary(self) -> AccountSummary:
        return self._ledger.get_account_summary()

    async def set_leverage(self, symbol: Symbol, leverage: int) -> None:
        """OBS-10.4-05：``PositionLedgerPort``（DP-10 冻结 5 方法）未暴露该方法，
        accept-no-op（不报错）。回测杠杆由 ``PositionLedger`` 构造期固定。
        """
        return
