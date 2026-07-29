"""BacktestRunner — 回测生命周期编排器（M10 Step 10.5, ADR-019 / DP-19~24）。

职责边界（ADR-019 / DP-19）：拥有回测执行 session（回放循环 + 协作者编排），
**不拥有领域状态**（Position/Balance/Order 状态归 PositionLedger 真相源；
撮合归 MatchingEngine；风控归 RiskGate；存储归 RepositoryPort）。

依 Contract §17 冻结约束：
- DP-20：消费 ``Iterable[Candle]``（已排序合并流），不直接依赖 ``MarketDataPort``/OKX。
- DP-21：每根 K 线冻结顺序
          ① ``price_feed.update_market(close, close_time)``
          ② ``await strategy.process_candle(candle)``
          ③ ``ledger.mark_to_market(close, close_time)``
          （equity 快照由 ledger 内部完成，Runner 不另存，DP-16）。
- DP-22：产出 ``BacktestResult``（raw execution output，禁 metrics）。
- DP-23：禁 ``uuid4``/``random``/``datetime.now``/``time.time``/网络；时间戳一律取自 candle/fill。
- DP-24：经 ``strategy.process_candle`` 驱动，不调 ``strategy.start()``（避免订阅行情）。
- OBS-10.5-04：``run()`` 负责 ``engine.start()`` → replay → ``engine.stop()``
         （engine 经 ``strategy._engine`` 引用，单实例）。

禁止：import xpr.adapters.okx / aiohttp / websocket（E5）；domain 零改（G-1）。
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass

from xpr.domain.account.balance import Balance
from xpr.domain.market.candle import Candle
from xpr.domain.order.entities import Fill
from xpr.domain.shared.types import Timestamp
from xpr.use_cases.backtest._protocols import PriceFeedProtocol
from xpr.use_cases.backtest.closed_trade import ClosedTrade
from xpr.use_cases.backtest.position_ledger import EquityPoint, PositionLedger
from xpr.use_cases.strategy.runner import StrategyRunner

_EPOCH: Timestamp = Timestamp(0)


@dataclass
class BacktestResult:
    """回测原始执行结果（DP-22，禁 metrics）。

    ``initial_balance``/``final_balance`` 取自回放前后 ``ledger.get_balance()``；
    ``equity_curve``/``fills`` 为原始序列，供 Step 10.6 Metrics 纯计算消费。

    Attributes:
        start_time: 首根 candle.close_time（空输入回退 ``Timestamp(0)``，禁实时钟）。
        end_time: 末根 candle.close_time。
        initial_balance: 回放前账户余额快照。
        final_balance: 回放后账户余额快照（``equity`` == ``equity_curve[-1].equity``）。
        fills_count: 成交笔数（== ``len(fills)``）。
        equity_curve: 权益曲线原始序列（``EquityPoint``）。
        fills: 成交记录原始序列（``Fill``）。
        closed_trades: 已平仓交易结果序列（``ClosedTrade``），承载 realized pnl 唯一
            真相（owner = PositionLedger，DP-31）；供 Step 10.6 Metrics 纯计算消费。
    """

    start_time: Timestamp
    end_time: Timestamp
    initial_balance: Balance
    final_balance: Balance
    fills_count: int
    equity_curve: list[EquityPoint]
    fills: list[Fill]
    closed_trades: list[ClosedTrade]


class BacktestRunner:
    """回测生命周期编排器（应用层）。

    拥有回测执行 session：逐根回放历史 K 线，按 DP-21 顺序驱动价格注入 →
    策略评估 → 持仓估值；不持有任何领域状态。
    """

    def __init__(
        self,
        candles: Iterable[Candle],
        strategy: StrategyRunner,
        price_feed: PriceFeedProtocol,
        ledger: PositionLedger,
    ) -> None:
        """构造回测编排器。

        Args:
            candles: 已排序合并的历史 K 线流（调用方物化为 ``list``，DP-20）。
            strategy: 策略运行器（仅经 ``process_candle`` 驱动，DP-24）。
            price_feed: 当前回放价注入源（结构满足 ``PriceFeedProtocol``，如 SimulationBroker）。
            ledger: 回测持仓账本（PositionLedger 真相源，DP-15）。
        """
        self._candles = candles
        self._strategy = strategy
        self._price_feed = price_feed
        self._ledger = ledger

    async def run(self) -> BacktestResult:
        """执行回放并返回原始结果（唯一回测入口，DP-7）。

        严格按 DP-21 编排；OBS-10.5-04 负责引擎 start/stop 生命周期。

        Returns:
            ``BacktestResult`` 原始执行输出（不含 metrics）。
        """
        engine = self._strategy._engine  # OBS-10.5-04：单实例引擎引用
        await engine.start()
        try:
            candles = list(self._candles)
            initial_balance = self._ledger.get_balance()
            start_time = candles[0].close_time if candles else _EPOCH

            for candle in candles:
                # DP-21 ①：注入当前回放价（close，finalized，无未来数据、无 intrabar 推测）
                self._price_feed.update_market(candle.close_price, candle.close_time)
                # DP-21 ②：驱动策略评估（仅 entry 周期触发交易链；trend 周期仅更新窗口）
                await self._strategy.process_candle(candle)
                # DP-21 ③+④：每根标记市值，ledger 内部完成 equity 快照
                self._ledger.mark_to_market(candle.close_price, candle.close_time)

            final_balance = self._ledger.get_balance()
            end_time = candles[-1].close_time if candles else start_time
        finally:
            await engine.stop()

        trades = self._ledger.trades()
        return BacktestResult(
            start_time=start_time,
            end_time=end_time,
            initial_balance=initial_balance,
            final_balance=final_balance,
            fills_count=len(trades),
            equity_curve=self._ledger.equity_curve(),
            fills=trades,
            closed_trades=self._ledger.closed_trades(),
        )
