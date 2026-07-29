"""M9 应用编排层 StrategyRunner（S2/S7, ADR-018）。

订阅双周期行情 → 维护滚动窗口 → 喂入 TrendModel → SignalGenerator → TradingEngine.on_signal。
Runner 仅是编排器，不演化成第二个 TradingEngine：不持有下单 / 账户 / 风控端口，
不 import 下单执行组件；唯一出口为 ``await engine.on_signal(signal)``。
行情订阅归本层（呼应 M8 engine 不订阅行情，依据 M9 契约 S2）。
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
from collections import deque

from xpr.domain.market.candle import Candle, CandleInterval
from xpr.ports.market_data_port import MarketDataPort
from xpr.use_cases.strategy.config import StrategyConfig
from xpr.use_cases.strategy.signal_generator import SignalGenerator
from xpr.use_cases.strategy.trend_model import TrendModel
from xpr.use_cases.trading.engine import TradingEngine

_logger = logging.getLogger(__name__)

_DEFAULT_MAX_WINDOW = 500


class StrategyRunner:
    """策略运行编排器（应用层）。

    职责：订阅 15m（入场）+ 1h（趋势）双周期行情，维护滚动 K 线窗口，
    对每根入场周期 K 线闭合触发「TrendModel 评估 → SignalGenerator 转换 →
    TradingEngine.on_signal」闭环。仅产出并按需下发 Signal，不执行下单。
    """

    def __init__(
        self,
        market: MarketDataPort,
        engine: TradingEngine,
        config: StrategyConfig,
        max_window: int = _DEFAULT_MAX_WINDOW,
    ) -> None:
        """构造策略运行器。

        Args:
            market: 行情数据端口（唯一行情来源，AC-RUNNER-01）。
            engine: 交易引擎（闭环消费方，仅调用其 ``on_signal``）。
            config: 策略配置（双周期 / 指标周期 / 强度尺度）。
            max_window: 单周期滚动窗口上限，防止内存无限增长。
        """
        self._market = market
        self._engine = engine
        self._config = config
        self._trend_model = TrendModel(config)
        self._signal_generator = SignalGenerator(config)
        self._window_entry: deque[Candle] = deque(maxlen=max_window)
        self._window_trend: deque[Candle] = deque(maxlen=max_window)
        self._task: asyncio.Task[None] | None = None
        self._running = False

    @property
    def is_running(self) -> bool:
        """是否属于运行状态（订阅已建立 / 消费循环存活）。"""
        return self._running

    async def start(self) -> None:
        """建立双周期订阅并启动消费循环（非阻塞）。

        行情订阅是唯一 IO 起点；消费循环在后台任务中运行。
        """
        if self._running:
            return
        await self._market.subscribe_candles(self._config.symbol, self._config.entry_interval)
        await self._market.subscribe_candles(self._config.symbol, self._config.trend_interval)
        self._running = True
        self._task = asyncio.create_task(self._consume())

    async def stop(self) -> None:
        """停止消费循环、退订双周期、释放后台任务（无泄漏）。"""
        if not self._running and self._task is None:
            return
        self._running = False
        task = self._task
        self._task = None
        if task is not None:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError):
                await task
        await self._safe_unsubscribe(self._config.entry_interval)
        await self._safe_unsubscribe(self._config.trend_interval)

    async def _consume(self) -> None:
        """消费行情流：每根已闭合 K 线 → 路由窗口 →（入场周期）触发策略。"""
        try:
            async for candle in self._market.stream_candles():
                await self.process_candle(candle)
        finally:
            self._running = False

    async def process_candle(self, candle: Candle) -> None:
        """将单根 K 线路由至对应周期窗口；入场周期触发策略评估。

        由 BacktestRunner 逐根驱动（DP-24）；live 下由 ``_consume`` 循环调用。
        内部逻辑与历史 ``_process_candle`` 完全一致，仅可见性由私有提升为公开。

        1h 仅更新趋势窗口（定偏向），15m 更新入场窗口并触发评估（DP-4 双周期隔离）。
        """
        if candle.interval == self._config.trend_interval:
            self._window_trend.append(candle)
            return
        if candle.interval == self._config.entry_interval:
            self._window_entry.append(candle)
            await self._evaluate_entry()

    async def _evaluate_entry(self) -> None:
        """入场周期触发：趋势评估 → 信号生成 → 可操作下发（失败安全）。"""
        if not self._window_entry:
            return
        try:
            decision = self._trend_model.evaluate(
                list(self._window_entry), list(self._window_trend)
            )
        except Exception:  # 单周期评估异常不应崩溃整条订阅
            _logger.exception(
                "趋势模型评估异常，跳过本周期",
                extra={"symbol": str(self._config.symbol)},
            )
            return
        signal = self._signal_generator.generate(decision, self._window_entry[-1])
        if signal is None or not signal.is_actionable:
            return
        await self._engine.on_signal(signal)

    async def _safe_unsubscribe(self, interval: CandleInterval) -> None:
        """退订单周期；失败仅告警（不应阻断停机）。"""
        try:
            await self._market.unsubscribe_candles(self._config.symbol, interval)
        except Exception:
            _logger.warning(
                "退订行情失败",
                extra={"symbol": str(self._config.symbol), "interval": str(interval)},
            )
