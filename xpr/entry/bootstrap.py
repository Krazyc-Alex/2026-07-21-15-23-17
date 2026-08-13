"""系统启动器 — 应用入口，DI 容器组装。

依据 ARCH-064（入口层是唯一可注入具体实现的层）、ARCH-065~066（DI 容器）。
M2 阶段集成配置加载（ConfigLoader），M3 阶段集成日志系统（LoggingConfigurator），
M4 阶段集成数据库（AsyncEngine + SessionFactory）与 Redis 客户端。
后续 Milestone 逐步注入端口实现。
"""

from __future__ import annotations

import asyncio
from contextlib import suppress
from pathlib import Path

import aiohttp
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncEngine, AsyncSession, async_sessionmaker

from xpr.adapters.database.engine import create_engine, dispose_engine
from xpr.adapters.database.session import create_session_factory
from xpr.adapters.notification.logging_notification import LoggingNotificationAdapter
from xpr.adapters.okx.factory import build_okx_adapters
from xpr.adapters.okx.private_ws import OKXPrivateWebSocketClient
from xpr.adapters.okx.ws_client import OKXWebSocketClient, WSConnectionState
from xpr.adapters.persistence.in_memory_event_store import InMemoryEventStoreAdapter
from xpr.adapters.persistence.in_memory_repository import InMemoryRepositoryAdapter
from xpr.adapters.redis.client import close_redis_client, create_redis_client
from xpr.adapters.risk.in_memory_risk_adapter import InMemoryRiskAdapter
from xpr.domain.account.position import Position
from xpr.domain.fund_safety.safety_context import FundSafetyContext
from xpr.domain.order.entities import Fill, Order
from xpr.domain.order.value_objects import MarginMode
from xpr.domain.shared.environment import RuntimeMode
from xpr.domain.shared.types import Symbol
from xpr.infrastructure.config import ConfigLoader, SystemConfig
from xpr.infrastructure.config.secrets import EnvSecretProvider
from xpr.infrastructure.di.container import DIContainer
from xpr.infrastructure.logging import LoggingConfigurator, get_logger
from xpr.ports.account_port import AccountPort
from xpr.ports.market_data_port import MarketDataPort
from xpr.ports.notification_port import NotificationPort
from xpr.ports.order_port import OrderPort
from xpr.ports.repository_port import EventStorePort, RepositoryPort
from xpr.ports.risk_port import RiskPort
from xpr.use_cases.strategy.config import StrategyConfig
from xpr.use_cases.strategy.runner import StrategyRunner
from xpr.use_cases.trading.config import TradingEngineConfig
from xpr.use_cases.trading.engine import TradingEngine
from xpr.use_cases.trading.position_tracker import PositionTracker
from xpr.use_cases.trading.risk_gate import RiskGate

# DI 注册键（字符串别名，避免泛型类型注册方差问题，依据 ARCH-066）
_KEY_ASYNC_ENGINE = "async_engine"
_KEY_SESSION_FACTORY = "session_factory"
_KEY_REDIS = "redis"

_logger = get_logger(__name__)

# 环境名称 → 运行模式映射
_ENVIRONMENT_MODE_MAP: dict[str, RuntimeMode] = {
    "development": RuntimeMode.BACKTEST,
    "test": RuntimeMode.BACKTEST,
    "paper": RuntimeMode.PAPER,
    "live": RuntimeMode.LIVE,
}


def _environment_to_mode(environment: str) -> RuntimeMode:
    """将环境名称转换为运行模式。

    Args:
        environment: 环境名称（development/test/paper/live）。

    Returns:
        对应的 RuntimeMode。

    Raises:
        ValueError: 未知环境名称。
    """
    if environment not in _ENVIRONMENT_MODE_MAP:
        raise ValueError(f"未知环境: {environment}，支持: development/test/paper/live")
    return _ENVIRONMENT_MODE_MAP[environment]


class LiveSafetyGateError(RuntimeError):
    """LIVE 模式安全门禁拒绝（C3 红线，ADR-022 P0-1）。

    LIVE 要求生产级 Risk/Repository/EventStore/Notification 适配器；任一仍为最小内存
    占位实现即违反 C3 红线，组合根必须启动失败，禁止仅记日志放行。
    """


def _enforce_live_safety_gate(
    mode: RuntimeMode,
    risk: RiskPort,
    repository: RepositoryPort[Order],
    event_store: EventStorePort,
    notification: NotificationPort,
) -> None:
    """LIVE 模式安全门禁（ADR-022 P0-1）。

    依据 ADR-022 §3：``RuntimeMode.LIVE`` 下，若任一执行支撑端口仍为最小内存占位实现
    （``InMemoryRiskAdapter`` / ``InMemoryRepositoryAdapter`` / ``InMemoryEventStoreAdapter`` /
    ``LoggingNotificationAdapter``），则禁止启动真实资金路径，直接拒绝。

    PAPER / BACKTEST 不受影响（门禁仅针对 LIVE）。判定基于入口层可知的具体实现类型
    （ARCH-064），不向 Domain/Port 引入 ``production_ready`` 等标记（ADR-012 禁止预测型设计）。

    Args:
        mode: 运行模式。
        risk: 风控端口实现。
        repository: 仓储端口实现。
        event_store: 事件存储端口实现。
        notification: 通知端口实现。

    Raises:
        LiveSafetyGateError: LIVE 下任一端口为占位适配器。
    """
    if mode is not RuntimeMode.LIVE:
        return

    placeholder_checks: tuple[tuple[str, object, type[object]], ...] = (
        ("Risk", risk, InMemoryRiskAdapter),
        ("Repository", repository, InMemoryRepositoryAdapter),
        ("EventStore", event_store, InMemoryEventStoreAdapter),
        ("Notification", notification, LoggingNotificationAdapter),
    )
    blocked = [
        name
        for name, adapter, placeholder_type in placeholder_checks
        if isinstance(adapter, placeholder_type)
    ]
    if blocked:
        raise LiveSafetyGateError(
            "LIVE 模式安全门禁拒绝启动（C3 红线，ADR-022 P0-1）："
            f"以下端口仍为最小内存占位实现，须接入生产级适配器：{', '.join(blocked)}"
        )


class ApplicationBootstrap:
    """系统启动器。

    负责加载配置、组装 DI 容器、注入对应的端口实现。
    M2 阶段实现配置加载和 DI 注册；M4 阶段创建数据库引擎与 Redis 客户端并注册；
    端口实现在后续 Milestone 中注入。

    依据 ARCH-064：入口层是唯一可以 import DI 容器并注入具体实现的层。
    依据 ARCH-066：运行模式 -> 具体实现映射在此定义。
    依据 TDS-042：启动序列的第一步是加载配置（ConfigLoader）。

    Attributes:
        environment: 运行环境名称。
        mode: 运行模式。
        config: 系统配置。
        container: DI 容器实例。
    """

    def __init__(
        self,
        environment: str,
        config_dir: str | Path,
        env_file: str | Path | None = None,
    ) -> None:
        """初始化启动器。

        加载配置并注册到 DI 容器。配置加载依据 TDS-130 优先级链：
        default.yaml < {environment}.yaml < .env < 环境变量。
        M3 阶段在配置加载后初始化日志系统（LoggingConfigurator），
        依据 TDS-190~193（日志架构与异步日志）。

        Args:
            environment: 运行环境（development/test/paper/live）。
            config_dir: YAML 配置文件目录。
            env_file: .env 文件路径，None 表示不加载 .env。

        Raises:
            ValueError: 未知环境名称。
            ConfigError: 配置加载或校验失败。
        """
        self._environment = environment
        self._mode = _environment_to_mode(environment)
        self._config_loader = ConfigLoader(config_dir, env_file)
        self._config = self._config_loader.load(environment)
        self._container = DIContainer()
        self._container.register(RuntimeMode, self._mode)
        self._container.register(SystemConfig, self._config)

        # M4：数据库引擎 / 会话工厂 / Redis 客户端（configure 中创建，shutdown 中释放）
        self._engine: AsyncEngine | None = None
        self._session_factory: async_sessionmaker[AsyncSession] | None = None
        self._redis: Redis | None = None

        # M5：OKX 适配器句柄（configure 中构建，shutdown 中统一释放，C9）
        self._okx_ws: OKXWebSocketClient | None = None
        self._okx_private_ws: OKXPrivateWebSocketClient | None = None
        self._okx_session: aiohttp.ClientSession | None = None

        # 依据 TDS-190~193：初始化日志系统
        LoggingConfigurator.configure(self._config.logging)

        # M9（9.6）：策略执行闭环句柄（start 中装配，shutdown_async 中按序释放）
        self._trading_engine: TradingEngine | None = None
        self._strategy_runner: StrategyRunner | None = None

    @property
    def environment(self) -> str:
        """运行环境名称。"""
        return self._environment

    @property
    def mode(self) -> RuntimeMode:
        """运行模式。"""
        return self._mode

    @property
    def config(self) -> SystemConfig:
        """系统配置。"""
        return self._config

    @property
    def container(self) -> DIContainer:
        """DI 容器。"""
        return self._container

    def configure(self) -> None:
        """配置 DI 容器，注入同步安全的端口实现。

        M4 阶段创建数据库引擎、会话工厂与 Redis 客户端并注册到 DI 容器。
        OKX 适配器（需事件循环）的装配在异步 ``start()`` 中完成（M5，C9）。

        幂等：重复调用不会重复创建资源（依据 ARCH-066 单例语义）。
        """
        if self._container.has(_KEY_ASYNC_ENGINE):
            return

        self._engine = create_engine(self._config.database)
        self._session_factory = create_session_factory(self._engine)
        self._redis = create_redis_client(self._config.redis)

        self._container.register(_KEY_ASYNC_ENGINE, self._engine)
        self._container.register(_KEY_SESSION_FACTORY, self._session_factory)
        self._container.register(_KEY_REDIS, self._redis)

    async def start(self) -> None:
        """装配 OKX 三端口适配器并注册到 DI 容器（M5，C9 组合根）。

        必须在运行中的事件循环内调用：``OKXRestClient`` / ``OKXWebSocketClient``
        共享的 ``aiohttp.ClientSession`` 在构造时需要活跃事件循环（aiohttp 约束），
        故 OKX 装配与 DB/Redis（同步安全）分离到异步 ``start()``。

        依据 ADR-016（RuntimeMode → Component Composition Gate）：
        ``BACKTEST`` 模式**禁止**装配 OKX 适配器——不创建 WebSocket /
        REST Client / Signer / aiohttp session，也不发起任何 private API 连接。
        仅保留 ConfigLoader / DB / RepositoryPort / RiskPort / MarketDataPort
        等接口能力。未来回测行情源通过独立端口（如 BacktestFeedPort）在此分支注册，
        本次不加 NoOp adapter（依据 M7 契约 S1）。

        依据 C9：运行模式（由 entry 层 ``_environment_to_mode`` 设定）经工厂注入
        对应适配器实现与 ``simulated`` 标志（LIVE→实盘 / 其余→模拟盘）。
        幂等：重复调用不重复创建资源（依据 ARCH-066 单例语义）。
        """
        if self._container.has(OrderPort):
            return
        # ADR-016：回测模式禁止装配 OKX 适配器（无外部依赖、无连接、无资源）
        if self._mode is RuntimeMode.BACKTEST:
            _logger.info("backtest 模式：跳过 OKX 适配器装配（ADR-016 Composition Gate）")
            return

        okx_config = self._config.okx
        secrets = EnvSecretProvider()

        # M8（8.6）：交易核心组合根支撑端口 —— 仅 PAPER/LIVE（BACKTEST 已在上方 return，ADR-016）。
        # 组合 RiskPort + TradingEngine（注入四端口 + 支撑端口 + FundSafetyContext +
        # RiskGate + PositionTracker），形成 Signal->RiskGate->OrderIntent->Execution->Position 闭环。
        # C3：最小内存 adapter 仅用于 paper/dev。LIVE 下为占位实现，生产级
        # 风控/仓储/事件存储/通知 adapter 须在实盘前于 M14+ 接入（C3 红线：不得进入真实资金路径）。
        risk_adapter = InMemoryRiskAdapter()
        repository_adapter: RepositoryPort[Order] = InMemoryRepositoryAdapter[Order]()
        event_store_adapter = InMemoryEventStoreAdapter()
        notification_adapter = LoggingNotificationAdapter()

        # ADR-022 P0-1（M12.3.1）：LIVE C3 安全门禁 —— 在 OKX 装配之前（内存适配器不联网）
        # 前移，使 LIVE 在创建任何 OKX 会话/引擎前即被拒绝，无网络副作用、无资源泄漏。
        _enforce_live_safety_gate(
            self._mode,
            risk_adapter,
            repository_adapter,
            event_store_adapter,
            notification_adapter,
        )
        self._container.register(RiskPort, risk_adapter)
        self._container.register(RepositoryPort, repository_adapter)
        self._container.register(EventStorePort, event_store_adapter)
        self._container.register(NotificationPort, notification_adapter)

        adapters = build_okx_adapters(okx_config, secrets, self._mode)
        self._okx_ws = adapters.ws
        self._okx_private_ws = adapters.private_ws
        self._okx_session = adapters.session
        self._container.register(OrderPort, adapters.order)
        self._container.register(MarketDataPort, adapters.market)
        self._container.register(AccountPort, adapters.account)

        fund_safety = FundSafetyContext()
        engine_config = TradingEngineConfig(
            leverage=self._config.trading.leverage,
            margin_mode=MarginMode(self._config.trading.margin_mode),
            max_position_size=self._config.risk.max_position_size,
        )
        risk_gate = RiskGate(risk=risk_adapter, fund_safety=fund_safety, rules=[])
        position_tracker = PositionTracker()
        engine = TradingEngine(
            order=adapters.order,
            market=adapters.market,
            account=adapters.account,
            risk=risk_adapter,
            repository=repository_adapter,
            notifier=notification_adapter,
            event_store=event_store_adapter,
            fund_safety=fund_safety,
            config=engine_config,
            risk_gate=risk_gate,
            position_tracker=position_tracker,
        )
        self._container.register(TradingEngine, engine)

        # M12.3.2-B（ADR-023 Decision 5 / B-4 / B-INVARIANT-08）：私有执行事件 WS 接线。
        # 必须在 connect() 之前注入 fill handler，避免启动窗口内收到 fill 但 handler 未安装
        # 导致丢事件。private_ws 不直接引用 TradingEngine（B-INVARIANT-08）：经注入单一同步
        # 回调 → 入口层包装为 asyncio 任务（B-2）→ engine._process_fill（async）。
        private_ws = self._okx_private_ws
        if private_ws is not None:

            def _on_private_fill(fill: Fill, reduce_only: bool) -> None:
                asyncio.create_task(engine._process_fill(fill, reduce_only))

            def _on_private_position(position: Position) -> None:
                asyncio.create_task(engine._process_position(position))

            private_ws.set_fill_handler(_on_private_fill)
            private_ws.set_position_handler(_on_private_position)

            # B-5：无凭证（如未配置 key 的 paper/dev）不连接私有 WS，仅记录 warning，
            # 不得导致 PAPER 启动失败；连接/订阅失败同样不得阻断启动（韧性要求）。
            if okx_config.has_credentials():
                try:
                    await private_ws.connect()
                    await private_ws.subscribe_execution_events()
                except Exception as exc:  # noqa: BLE001 - 私有 WS 连接失败不阻断启动
                    _logger.warning(
                        "私有执行事件 WS 连接/订阅失败，跳过（不阻断启动）",
                        error=str(exc),
                    )
            else:
                _logger.warning(
                    "未配置 OKX 凭证，私有执行事件 WS 不连接（模拟盘/缺凭证场景）"
                )

        # M9（9.6）：策略执行闭环组合根 —— 仅 PAPER/LIVE（BACKTEST 已在上方 return，ADR-016）。
        # 生命周期顺序：engine.start() 必须先于 runner.start()，因为 runner 消费行情后会
        # 推送 ``engine.on_signal``，引擎须已 ready（依据 M9 契约生命周期顺序）。
        await engine.start()
        strategy_config = StrategyConfig(symbol=Symbol(self._config.trading.symbol))
        strategy_runner = StrategyRunner(
            market=adapters.market,
            engine=engine,
            config=strategy_config,
        )
        self._trading_engine = engine
        self._strategy_runner = strategy_runner
        self._container.register(StrategyRunner, strategy_runner)
        await strategy_runner.start()

    async def _dispose_resources(self) -> None:
        """释放数据库引擎、Redis 客户端与 OKX 适配器资源（异步）。

        仅释放已创建的资源；释放后将引用置空，保证幂等。
        OKX WebSocket 与共享会话的关闭依据 C9 由入口层统一负责。
        """
        if self._engine is not None:
            await dispose_engine(self._engine)
            self._engine = None
        if self._redis is not None:
            await close_redis_client(self._redis)
            self._redis = None
        self._session_factory = None

        # M5（C9）：统一关闭 WebSocket 并释放共享会话。
        # 仅在已连接时调用 disconnect，避免跨事件循环 await 未绑定任务；
        # 跨循环异常（shutdown 在独立事件循环中调用）记 warning，不阻断关闭。
        if self._okx_ws is not None and self._okx_ws.state is not WSConnectionState.DISCONNECTED:
            try:
                await self._okx_ws.disconnect()
            except RuntimeError as exc:
                _logger.warning("okx ws 断开失败（可能跨事件循环）", error=str(exc))
            self._okx_ws = None
        # M12.3.2-A（ADR-023）：私有执行事件 WS 句柄同样由入口层统一关闭（C9）。
        if (
            self._okx_private_ws is not None
            and self._okx_private_ws.state is not WSConnectionState.DISCONNECTED
        ):
            try:
                await self._okx_private_ws.disconnect()
            except RuntimeError as exc:
                _logger.warning("okx private ws 断开失败（可能跨事件循环）", error=str(exc))
            self._okx_private_ws = None
        if self._okx_session is not None:
            try:
                await self._okx_session.close()
            except RuntimeError as exc:
                _logger.warning("okx 会话关闭失败（可能跨事件循环）", error=str(exc))
            self._okx_session = None

    def get_service(self, service_type: type) -> object | None:
        """获取已注册的服务。

        Args:
            service_type: 服务类型。

        Returns:
            服务实例，未注册时返回 None。
        """
        if self._container.has(service_type):
            return self._container.resolve(service_type)
        return None

    async def shutdown_async(self) -> None:
        """异步关闭系统，释放资源（TECH-DEBT-005 显式 async API）。

        供 async 运行时（FastAPI lifespan / asyncio service / 信号处理器）直接 await。
        释放顺序与 ``shutdown()`` 一致：DB 引擎 → Redis → WS 断开 + 会话关闭
        （C9，ADR-014）→ 日志系统 → DI 容器清空。
        """
        # M9（9.6）：按生命周期逆序释放策略闭环 —— runner.stop() 先于 engine.stop()
        # （依据 AC-BS-04：停止顺序与启动顺序相反，先停行情消费再停引擎，防止卸载时漏信号）。
        if self._strategy_runner is not None:
            with suppress(Exception):
                await self._strategy_runner.stop()
            self._strategy_runner = None
        if self._trading_engine is not None:
            with suppress(Exception):
                await self._trading_engine.stop()
            self._trading_engine = None

        if self._engine is not None or self._redis is not None or self._okx_session is not None:
            await self._dispose_resources()
        LoggingConfigurator.shutdown()
        self._container.clear()

    def shutdown(self) -> None:
        """同步关闭系统，释放资源（兼容 CLI / 旧调用方）。

        委托 ``asyncio.run(shutdown_async())`` 保持同步签名（依据 M3 测试契约）。
        """
        asyncio.run(self.shutdown_async())
