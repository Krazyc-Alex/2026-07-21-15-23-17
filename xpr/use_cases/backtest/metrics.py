"""MetricsCalculator — 回测绩效指标计算器（M10 Step 10.6, DP-26~32）。

纯应用层、确定性、无状态计算器。输入单一 ``BacktestResult``，输出 ``BacktestMetrics``。
全程 ``Decimal``（含 ``stddev`` 用 ``Decimal.sqrt()``），禁 float / 随机 / 时钟 / 网络
（DP-30 financial-state determinism）。

依赖边界（DP-26 / DP-28 / DP-29 / OBS-10.6-03）：仅读取 ``BacktestResult`` 的
``equity_curve``（``EquityPoint[]``）与 ``closed_trades``（``ClosedTrade[]``）；
**不**依赖 ``PositionLedger`` / ``SimulationBroker`` / ``MatchingEngine`` / ``Exchange``
（否则形成第二状态源）。``realized_pnl`` 的 owner 是 ``PositionLedger``，此处仅读取。

禁止：import xpr.adapters.okx / aiohttp / websocket（E5）；domain 零改（G-1）。
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal

from xpr.use_cases.backtest.backtest_runner import BacktestResult
from xpr.use_cases.backtest.closed_trade import ClosedTrade
from xpr.use_cases.backtest.position_ledger import EquityPoint


@dataclass(frozen=True)
class BacktestMetrics:
    """回测绩效指标（DP-32 冻结字段）。

    Attributes:
        total_return: 总收益率 = (终权益 - 初权益) / 初权益（初权益==0 → 0）。
        max_drawdown: 最大回撤 = max(峰值 - 权益) / 峰值（峰值==0 → 0）。
        sharpe: 原始夏普 = mean(ret) / std(ret)（risk_free=0, 年化=1, std==0 → 0）。
        win_rate: 胜率 = 盈利笔数 / 平仓笔数（realized_pnl > 0 计胜）。
        profit_factor: 盈亏比 = 毛利 / 毛亏（双零→0，profit>0&loss=0→Infinity）。
        avg_win: 平均盈利（无盈利→0）。
        avg_loss: 平均亏损（无亏损→0，负值）。
        trade_count: 平仓笔数。
    """

    total_return: Decimal
    max_drawdown: Decimal
    sharpe: Decimal
    win_rate: Decimal
    profit_factor: Decimal
    avg_win: Decimal
    avg_loss: Decimal
    trade_count: int


class MetricsCalculator:
    """回测绩效指标计算器（DP-26）。

    纯函数式、确定性；同一 ``BacktestResult`` 必得同一 ``BacktestMetrics``（DP-30）。
    """

    @staticmethod
    def calculate(result: BacktestResult) -> BacktestMetrics:
        """由回测原始结果计算绩效指标。

        Args:
            result: 回测原始结果（``BacktestResult``），含 ``equity_curve`` 与
                ``closed_trades``（DP-27 修订：单一输入边界）。

        Returns:
            ``BacktestMetrics`` 冻结指标集（DP-32）。
        """
        equity_curve = result.equity_curve
        closed = result.closed_trades
        return BacktestMetrics(
            total_return=_total_return(result),
            max_drawdown=_max_drawdown(equity_curve),
            sharpe=_sharpe(equity_curve),
            win_rate=_win_rate(closed),
            profit_factor=_profit_factor(closed),
            avg_win=_avg_win(closed),
            avg_loss=_avg_loss(closed),
            trade_count=len(closed),
        )


# --- 派生计算（模块级纯函数，DP-26/DP-30）---

_ZERO = Decimal("0")


def _total_return(result: BacktestResult) -> Decimal:
    """总收益率（DP-32）。初权益==0 → 0。"""
    initial = result.initial_balance.equity
    if initial == _ZERO:
        return _ZERO
    final = result.final_balance.equity
    return (final - initial) / initial


def _periodic_returns(equity_curve: list[EquityPoint]) -> list[Decimal]:
    """逐期收益率 r_i = (eq_i - eq_{i-1}) / eq_{i-1}（eq_{i-1}==0 跳过，DP-32）。"""
    returns: list[Decimal] = []
    for prev, cur in zip(equity_curve, equity_curve[1:], strict=False):
        if prev.equity == _ZERO:
            continue
        returns.append((cur.equity - prev.equity) / prev.equity)
    return returns


def _max_drawdown(equity_curve: list[EquityPoint]) -> Decimal:
    """最大回撤（DP-32）。峰值为截至当前权益的滚动最大值；空曲线/峰值==0 → 0。"""
    if not equity_curve:
        return _ZERO
    peak = equity_curve[0].equity
    max_dd = _ZERO
    for point in equity_curve:
        eq = point.equity
        if eq > peak:
            peak = eq
        if peak == _ZERO:
            continue
        dd = (peak - eq) / peak
        if dd > max_dd:
            max_dd = dd
    return max_dd


def _sharpe(equity_curve: list[EquityPoint]) -> Decimal:
    """原始夏普比率（DP-32）：mean(ret) / std(ret)，std==0 → 0。

    全程 Decimal（方差 ``Decimal.sqrt()``），禁 float 不稳计算（DP-30）。
    """
    returns = _periodic_returns(equity_curve)
    if not returns:
        return _ZERO
    n = Decimal(len(returns))
    mean = sum(returns, start=_ZERO) / n
    variance = sum(((r - mean) ** 2 for r in returns), start=_ZERO) / n
    if variance == _ZERO:
        return _ZERO
    # Decimal 下 variance > 0 ⇒ std = sqrt(variance) > 0，除法安全（DP-30 稳计算）。
    std = variance.sqrt()
    return mean / std


def _win_rate(closed: list[ClosedTrade]) -> Decimal:
    """胜率（DP-32）：盈利笔数 / 平仓笔数；无交易 → 0。"""
    n = len(closed)
    if n == 0:
        return _ZERO
    wins = sum((1 for t in closed if t.realized_pnl > _ZERO), start=0)
    return Decimal(wins) / Decimal(n)


def _profit_factor(closed: list[ClosedTrade]) -> Decimal:
    """盈亏比（DP-32）：毛利 / 毛亏。双零→0；profit>0 & loss=0 → Infinity。"""
    gross_profit = sum(
        (t.realized_pnl for t in closed if t.realized_pnl > _ZERO), start=_ZERO
    )
    gross_loss = sum(
        (-t.realized_pnl for t in closed if t.realized_pnl < _ZERO), start=_ZERO
    )
    if gross_loss == _ZERO:
        if gross_profit == _ZERO:
            return _ZERO
        return Decimal("Infinity")
    return gross_profit / gross_loss


def _avg_win(closed: list[ClosedTrade]) -> Decimal:
    """平均盈利（DP-32）：盈利笔均值；无盈利 → 0。"""
    wins = [t.realized_pnl for t in closed if t.realized_pnl > _ZERO]
    if not wins:
        return _ZERO
    return sum(wins, start=_ZERO) / Decimal(len(wins))


def _avg_loss(closed: list[ClosedTrade]) -> Decimal:
    """平均亏损（DP-32）：亏损笔均值（负值）；无亏损 → 0。"""
    losses = [t.realized_pnl for t in closed if t.realized_pnl < _ZERO]
    if not losses:
        return _ZERO
    return sum(losses, start=_ZERO) / Decimal(len(losses))
