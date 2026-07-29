"""PositionLedger — backtest 模拟持仓账本（M10 Step 10.4）。

ADR-020 / DP-15：backtest 下持仓 + 余额 + Fill 历史的**唯一真相源**。
实现 ``PositionLedgerPort``（端口层），对外暴露 apply_fill / get_position /
get_all_positions / get_balance / get_account_summary（sync，与端口一致）。

应用层附加方法（不在端口内，DP-10 合规）：
- ``trades()``：Trade Ledger（成交序列），供 Metrics 消费（DP-5）。
- ``equity_curve()``：Equity Curve（权益快照序列），供 Metrics 消费（DP-5）。
- ``closed_trades()``：Closed Trade Ledger（已平仓交易序列），承载 realized pnl 唯一
  真相，供 Step 10.6 Metrics 消费（DP-31 / OBS-10.6-01）。
- ``mark_to_market()``：派生估值（仅更新 unrealized_pnl / equity，不产生事件，DP-16）。
- ``set_leverage()``：仅影响未来 fill（OBS-10.4-03）。

禁止：import xpr.adapters / xpr.infrastructure / xpr.entry；禁止新 domain 类型
（``EquityPoint`` 为应用层 dataclass，非 domain）。依据 ADR-019 / G-1（domain 只读）。
"""

from __future__ import annotations

from copy import copy
from dataclasses import dataclass
from decimal import Decimal

from xpr.domain.account.balance import AccountSummary, Balance
from xpr.domain.account.position import Position
from xpr.domain.order.entities import Fill
from xpr.domain.shared.position_side import PositionSide
from xpr.domain.shared.types import Price, Quantity, Symbol, Timestamp
from xpr.ports.ledger_port import PositionLedgerPort
from xpr.use_cases.backtest.closed_trade import ClosedTrade


@dataclass
class EquityPoint:
    """权益曲线采样点（应用层类型，非 domain）。

    ``unrealized_pnl`` 在此冗余存储以便 Metrics 直接消费快照，无需回算。
    """

    timestamp: Timestamp
    equity: Decimal
    balance_total: Decimal
    unrealized_pnl: Decimal


class PositionLedger(PositionLedgerPort):
    """backtest 模拟持仓账本 —— 持仓唯一真相源（类比 M8 AccountPort 角色）。

    消费 Fill → 维护 Position / Balance / 内部 Fill 历史；``mark_to_market`` 仅做
    派生估值更新。状态全部集中于此，避免多真相源（DP-15）。
    """

    def __init__(self, starting_balance: Decimal, *, leverage: int = 1) -> None:
        self._leverage = leverage
        self._clock = Timestamp(0)
        self._balance = Balance(
            currency="USDT",
            total=starting_balance,
            available=starting_balance,
            frozen=Decimal("0"),
            equity=starting_balance,
            timestamp=self._clock,
        )
        self._positions: dict[Symbol, Position] = {}
        self._fills: list[Fill] = []
        self._closed_trades: list[ClosedTrade] = []
        # 开仓时间戳追踪（DP-31：ClosedTrade.opened_at 来源）。Position.timestamp 在每次
        # fill 后被覆盖，不能反映「腿」的真实开仓时间，故在 ledger 内并行维护。
        self._opened_at: dict[Symbol, Timestamp] = {}
        self._equity_curve: list[EquityPoint] = [
            EquityPoint(
                timestamp=self._clock,
                equity=starting_balance,
                balance_total=starting_balance,
                unrealized_pnl=Decimal("0"),
            )
        ]

    # --- PositionLedgerPort 实现（sync）---

    def apply_fill(self, fill: Fill) -> Position:
        """应用一笔成交，更新并返回对应交易对的持仓（真相源突变）。"""
        self._fills.append(fill)
        self._clock = fill.timestamp
        position = self._positions.get(fill.symbol)
        if position is None or not position.is_open:
            position = self._open_new(fill)
        elif (fill.side.is_buy and position.side.is_long) or (
            fill.side.is_sell and position.side.is_short
        ):
            position = self._increase(position, fill)
        else:
            position = self._reduce_or_flip(position, fill)
        self._positions[fill.symbol] = position
        self._recompute_available()
        self._recompute_equity()
        self._snapshot_equity()
        return copy(position)

    def get_position(self, symbol: Symbol) -> Position | None:
        position = self._positions.get(symbol)
        return copy(position) if position is not None else None

    def get_all_positions(self) -> list[Position]:
        return [copy(p) for p in self._positions.values()]

    def get_balance(self) -> Balance:
        return copy(self._balance)

    def get_account_summary(self) -> AccountSummary:
        open_positions = [p for p in self._positions.values() if p.is_open]
        total_unrealized = sum(
            (p.unrealized_pnl for p in open_positions), start=Decimal("0")
        )
        total_margin = sum((p.margin for p in open_positions), start=Decimal("0"))
        return AccountSummary(
            balance=copy(self._balance),
            positions=[copy(p) for p in open_positions],
            total_unrealized_pnl=total_unrealized,
            total_margin_used=total_margin,
            timestamp=self._clock,
        )

    # --- 应用层方法（不在端口内，DP-10 合规）---

    def trades(self) -> list[Fill]:
        """Trade Ledger（成交序列），供 Metrics 消费（DP-5 / State→Ledger→Metrics）。"""
        return list(self._fills)

    def equity_curve(self) -> list[EquityPoint]:
        """Equity Curve（权益快照序列），供 Metrics 消费（DP-5）。"""
        return list(self._equity_curve)

    def closed_trades(self) -> list[ClosedTrade]:
        """Closed Trade Ledger（已平仓交易序列），供 Step 10.6 Metrics 消费（DP-31）。

        ``realized_pnl`` / ``fee`` 的唯一真相源；Metrics 仅读取，禁重算（DP-29）。
        """
        return list(self._closed_trades)

    def mark_to_market(self, price: Price, timestamp: Timestamp) -> None:
        """派生估值：更新所有开仓 ``unrealized_pnl`` 与 ``Balance.equity``。

        冻结边界（DP-16）：不产生状态事件（无 PriceEvent/EquityEvent）；mark 不
        入 ``_fills`` 历史、不触发 realized PnL。由 BacktestRunner 每根 K 线与
        ``broker.update_market`` 同步调用（同一 close 价）。
        """
        self._clock = timestamp
        for position in self._positions.values():
            if not position.is_open:
                continue
            position.unrealized_pnl = self._unrealized(position, price)
        self._recompute_equity()
        self._snapshot_equity()

    def set_leverage(self, symbol: Symbol, leverage: int) -> None:
        """设置后续开仓杠杆（OBS-10.4-03：仅影响未来 fill，不回溯历史仓位）。"""
        self._leverage = leverage

    # --- 内部状态转换（privé）---

    def _open_new(self, fill: Fill) -> Position:
        side = PositionSide.LONG if fill.side.is_buy else PositionSide.SHORT
        self._opened_at[fill.symbol] = fill.timestamp
        notional = fill.notional_value
        margin = notional / Decimal(self._leverage)
        self._balance.frozen += margin
        self._balance.total -= fill.fee
        return Position(
            symbol=fill.symbol,
            side=side,
            size=fill.quantity,
            entry_price=fill.price,
            margin=margin,
            leverage=self._leverage,
            unrealized_pnl=Decimal("0"),
            liquidation_price=None,
            timestamp=fill.timestamp,
        )

    def _increase(self, position: Position, fill: Fill) -> Position:
        old_size = position.size
        old_entry = position.entry_price
        add_size = fill.quantity
        old_notional = Decimal(old_entry) * Decimal(old_size)
        add_notional = fill.notional_value
        new_size = Quantity(Decimal(old_size) + Decimal(add_size))
        new_entry = Price((old_notional + add_notional) / Decimal(new_size))
        new_margin = (Decimal(new_entry) * Decimal(new_size)) / Decimal(self._leverage)
        self._balance.frozen += new_margin - position.margin
        self._balance.total -= fill.fee
        return Position(
            symbol=position.symbol,
            side=position.side,
            size=new_size,
            entry_price=new_entry,
            margin=new_margin,
            leverage=self._leverage,
            unrealized_pnl=position.unrealized_pnl,
            liquidation_price=None,
            timestamp=fill.timestamp,
        )

    def _reduce_or_flip(self, position: Position, fill: Fill) -> Position:
        cur_side = position.side
        cur_size = position.size
        close_size = fill.quantity
        entry = position.entry_price
        exit_price = fill.price
        # realized PnL 仅由「实际平仓部分」= min(close, cur) 产生（DP-16 第一部分）。
        # 反手时 close > cur，仅 cur 部分平仓产生盈亏，超出部分开新仓。
        closed = min(Decimal(close_size), Decimal(cur_size))
        if cur_side.is_long:
            realized = (Decimal(exit_price) - Decimal(entry)) * closed
        else:
            realized = (Decimal(entry) - Decimal(exit_price)) * closed
        # DP-31：平仓手续费按实际平仓比例分摊（部分/全平 = fill.fee；反手按比例）。
        close_fee = fill.fee * (closed / Decimal(close_size))
        # DP-31 / OBS-10.6-01：捕获已实现盈亏为交易结果事实（所有平仓分支共一笔）。
        # realized_pnl 的 owner 是 PositionLedger；Metrics 仅读取，禁重算。
        opened_at = self._opened_at.get(position.symbol, fill.timestamp)
        self._closed_trades.append(
            ClosedTrade(
                symbol=position.symbol,
                side=cur_side,
                entry_price=entry,
                exit_price=exit_price,
                quantity=Quantity(closed),
                realized_pnl=realized,
                fee=close_fee,
                opened_at=opened_at,
                closed_at=fill.timestamp,
            )
        )
        self._balance.total += realized - fill.fee

        if Decimal(close_size) < Decimal(cur_size):
            # 部分平仓：按比例释放保证金，保留剩余持仓
            released = position.margin * (Decimal(close_size) / Decimal(cur_size))
            new_size = Quantity(Decimal(cur_size) - Decimal(close_size))
            new_margin = position.margin - released
            self._balance.frozen -= released
            return Position(
                symbol=position.symbol,
                side=cur_side,
                size=new_size,
                entry_price=entry,
                margin=new_margin,
                leverage=position.leverage,
                unrealized_pnl=Decimal("0"),
                liquidation_price=None,
                timestamp=fill.timestamp,
            )
        if Decimal(close_size) == Decimal(cur_size):
            # 全平：仓位清零，保证金全释放
            self._balance.frozen -= position.margin
            return Position(
                symbol=position.symbol,
                side=PositionSide.NONE,
                size=Quantity(Decimal("0")),
                entry_price=Price(Decimal("0")),
                margin=Decimal("0"),
                leverage=position.leverage,
                unrealized_pnl=Decimal("0"),
                liquidation_price=None,
                timestamp=fill.timestamp,
            )
        # 反手：先平后开反向剩余仓位
        remainder = Quantity(Decimal(close_size) - Decimal(cur_size))
        rem_notional = Decimal(exit_price) * Decimal(remainder)
        rem_margin = rem_notional / Decimal(self._leverage)
        new_side = PositionSide.SHORT if cur_side.is_long else PositionSide.LONG
        # 新反向腿的开仓时间 = 本次反手 fill 时间（DP-31：opened_at 追踪）。
        self._opened_at[position.symbol] = fill.timestamp
        self._balance.frozen -= position.margin
        self._balance.frozen += rem_margin
        return Position(
            symbol=position.symbol,
            side=new_side,
            size=remainder,
            entry_price=exit_price,
            margin=rem_margin,
            leverage=self._leverage,
            unrealized_pnl=Decimal("0"),
            liquidation_price=None,
            timestamp=fill.timestamp,
        )

    # --- 派生计算 ---

    def _unrealized(self, position: Position, price: Price) -> Decimal:
        diff = Decimal(price) - Decimal(position.entry_price)
        if position.side.is_short:
            diff = -diff
        return diff * Decimal(position.size)

    def _recompute_available(self) -> None:
        self._balance.available = self._balance.total - self._balance.frozen

    def _recompute_equity(self) -> None:
        upnl = sum(
            (p.unrealized_pnl for p in self._positions.values() if p.is_open),
            start=Decimal("0"),
        )
        self._balance.equity = self._balance.total + upnl

    def _snapshot_equity(self) -> None:
        self._equity_curve.append(
            EquityPoint(
                timestamp=self._clock,
                equity=self._balance.equity,
                balance_total=self._balance.total,
                unrealized_pnl=self._balance.equity - self._balance.total,
            )
        )
