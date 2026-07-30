"""回测组合根（M10 Step 10.7, DP-33~39 / OBS-10.7-01~05）。

职责（DP-33 Bootstrap Ownership）：依 ``BacktestConfig`` 创建回测对象图 → 接线依赖 →
执行回放生命周期 → 返回 ``BacktestResult``。仅做装配与编排，**不**承载交易 / 风控 /
指标逻辑（指标计算交 ``MetricsCalculator``，DP-26）。

生命周期所有权（DP-38 MODIFY）：``engine.start()`` / ``engine.stop()`` 已在
``BacktestRunner.run()`` 内部闭环（OBS-10.5-04），本模块仅 wire + 调用 ``run()``，
**绝不**重复管理引擎生命周期（防双重 start）。

单实例身份（DP-34）：同一 ``PositionLedger`` 实例必须穿透 ``SimulationBroker`` /
``SimulationAccount`` / ``BacktestRunner`` / ``TradingEngine(order=broker)``；
``price_feed`` 复用 ``broker``（OBS-10.7-04，``SimulationBroker.update_market`` 签名 ==
``PriceFeedProtocol``），当前价单一真相源。

隔离（DP-36 / DP-39 / AC-BT-03）：不触碰 OKX / ``.env`` / ``SecretProvider``；不修改
``ApplicationBootstrap``；不新增 CLI。回测保留完整风控轴（OBS-10.7-05，D7，零 OKX）。

禁止：import xpr.adapters.okx / aiohttp / websocket / SecretProvider / ConfigLoader
（E5 / DP-39）；domain 零改（G-1）。
"""

from __future__ import annotations

from decimal import Decimal

from xpr.adapters.backtest.historical_market_data import HistoricalMarketDataAdapter
from xpr.adapters.backtest.matching_engine import MatchingEngine
from xpr.adapters.backtest.simulation_account import SimulationAccount
from xpr.adapters.backtest.simulation_broker import SimulationBroker
from xpr.adapters.notification.logging_notification import LoggingNotificationAdapter
from xpr.adapters.persistence.in_memory_event_store import InMemoryEventStoreAdapter
from xpr.adapters.persistence.in_memory_repository import InMemoryRepositoryAdapter
from xpr.adapters.risk.in_memory_risk_adapter import InMemoryRiskAdapter
from xpr.domain.fund_safety.safety_context import FundSafetyContext
from xpr.domain.market.candle import Candle
from xpr.domain.order.entities import Order
from xpr.domain.order.value_objects import MarginMode
from xpr.use_cases.backtest.backtest_runner import BacktestResult, BacktestRunner
from xpr.use_cases.backtest.config import BacktestConfig
from xpr.use_cases.backtest.metrics import BacktestMetrics, MetricsCalculator
from xpr.use_cases.backtest.position_ledger import PositionLedger
from xpr.use_cases.strategy.runner import StrategyRunner
from xpr.use_cases.trading.config import TradingEngineConfig
from xpr.use_cases.trading.engine import TradingEngine
from xpr.use_cases.trading.position_tracker import PositionTracker
from xpr.use_cases.trading.risk_gate import RiskGate


async def _assemble_backtest(
    config: BacktestConfig,
    *,
    engine: TradingEngine | None = None,
) -> tuple[BacktestRunner, TradingEngine, PositionLedger, SimulationBroker, SimulationAccount]:
    """装配回测对象图（DP-33 / DP-34 / DP-37 / OBS-10.7-04/05）。

    单实例 ``ledger`` 穿透 broker / account / runner / engine；``price_feed=broker``；
    回测保留完整风控轴（D7，零 OKX）。``engine`` 可注入（BT-06 用计数引擎验证生命周期）。

    Returns:
        ``(runner, engine, ledger, broker, account)`` 元组。
    """
    ledger = PositionLedger(config.initial_balance.total, leverage=config.leverage)
    broker = SimulationBroker(
        ledger,
        MatchingEngine(),
        fee_rate=config.fee_rate,
        slippage=config.slippage,
    )
    account = SimulationAccount(ledger)
    # 单实例身份锁死（DP-34）：broker / account / runner / engine 共享同一 ledger。

    adapter = HistoricalMarketDataAdapter(config.candles)
    # 物化合并回放流：复用适配器自身 merge 逻辑（按 open_time + interval 升序），
    # 不在组合根重复实现；stream_candles 确定性回放（E10）。
    candles: list[Candle] = [candle async for candle in adapter.stream_candles()]

    # 风控轴（D7 / OBS-10.7-05，零 OKX）。
    risk_adapter = InMemoryRiskAdapter()
    repository_adapter: InMemoryRepositoryAdapter[Order] = InMemoryRepositoryAdapter[Order]()
    event_store_adapter = InMemoryEventStoreAdapter()
    notification_adapter = LoggingNotificationAdapter()
    fund_safety = FundSafetyContext()
    # ADR-021：max_position_size 为显式合约张数（Quantity），不再由 balance*leverage 推导。
    # 桥接：Quantity(Decimal) → int 为同单位（张数）提取；合约张数须为整数，禁止小数截断。
    quantity_value = int(config.max_position_size)
    if Decimal(quantity_value) != config.max_position_size:
        raise ValueError(
            f"BacktestConfig.max_position_size 必须为整数合约张数（禁止小数截断），"
            f"收到 {config.max_position_size}"
        )
    engine_config = TradingEngineConfig(
        leverage=config.leverage,
        margin_mode=MarginMode.CROSS,
        max_position_size=quantity_value,
    )
    risk_gate = RiskGate(risk=risk_adapter, fund_safety=fund_safety, rules=[])
    position_tracker = PositionTracker()

    if engine is None:
        engine = TradingEngine(
            order=broker,
            market=adapter,
            account=account,
            risk=risk_adapter,
            repository=repository_adapter,
            notifier=notification_adapter,
            event_store=event_store_adapter,
            fund_safety=fund_safety,
            config=engine_config,
            risk_gate=risk_gate,
            position_tracker=position_tracker,
        )

    strategy = StrategyRunner(
        market=adapter,
        engine=engine,
        config=config.strategy_config,
    )

    runner = BacktestRunner(
        candles=candles,
        strategy=strategy,
        price_feed=broker,  # OBS-10.7-04：broker 结构满足 PriceFeedProtocol
        ledger=ledger,
    )
    return runner, engine, ledger, broker, account


async def run_backtest(config: BacktestConfig) -> BacktestResult:
    """装配并运行一次回测，返回原始执行结果（DP-22 / DP-33）。

    ``engine.start()`` / ``engine.stop()`` 生命周期由 ``BacktestRunner.run()`` 内部闭环
    （OBS-10.5-04 / DP-38），本函数仅触发回放。

    Args:
        config: 回测配置（``BacktestConfig``）。

    Returns:
        ``BacktestResult`` 原始执行输出（不含 metrics）。
    """
    runner, *_ = await _assemble_backtest(config)
    return await runner.run()


async def run_backtest_report(config: BacktestConfig) -> BacktestMetrics:
    """等价于 ``MetricsCalculator.calculate(run_backtest(config))``（OBS-10.7-03 MODIFY）。

    薄包装链 ``BacktestConfig -> BacktestResult -> BacktestMetrics``；**不**新增
    ``BacktestReport`` 聚合层（ADR-012 禁预测性抽象），不改变 ``BacktestResult`` 所有权。
    """
    result = await run_backtest(config)
    return MetricsCalculator.calculate(result)
