# Changelog

本项目所有重要变更记录于此文件。格式基于 [Keep a Changelog](https://keepachangelog.com/)，
版本号遵循 [语义化版本](https://semver.org/lang/zh-CN/) 与项目 18 Milestone 节奏。

每个 Milestone 完成时打 Git 标签 `vX.Y.0`。

## [Domain Frozen v1.0] - 2026-07-24

领域层（Domain）冻结里程碑。**Domain 从此由"可塑"转为"稳定契约"，M5 起适配器与用例在其上构建。**

### Frozen
- **七上下文模块审查全部通过（7/7，无 P0/P1）**：shared / order / market / strategy / risk / account / fund_safety。
- **CDC Review（§9 五维）通过**：异常体系（31 类，0 孤儿）/ 事件体系（8 类 frozen+kw_only）/ VO 一致性 / Port 一致性 / 类型安全（domain 零 `Any`/`cast`/`# type: ignore`）全部一致。
- **审查治理固化**：ADR-010（审查治理）/ ADR-011（CDC Review 闸口）/ ADR-012（证据驱动重构）/ ADR-013（Risk/FundSafety 边界）。

### 未决项（冻结后处理，非阻塞）
- P3 技术债：FS-2（`position_snapshot` 待 M9/M14 引入 shared 快照 Protocol）。
- Observation：FS-1（保持 `SafetyCheckRule` async）/ FS-3（Context vs Rule 两层模型文档）/ FS-4（`APIAnomalyError` 保持 str）/ CDC-1a·CDC-3a（`shared/types.py:72` 裸 `ValueError`）/ CDC-2a（5 个前向声明事件待 M5/M9 emit）。
- Won't Fix：FS-6（沿用 R-5/A-5 字符串金额约定）。
- 详见 `docs/reviews/`（各轮报告 + `cdc-review.md`）与 `docs/adr/`。

### Added (M1–M4 范围)
- 见 [0.1.0] ~ [0.4.0]。

## [Unreleased]

### Added
- `docs/adr/` 架构决策记录（ADR-001~006）。
- `CHANGELOG.md` 建立。
- **M5 Contract Refinement（2026-07-24）**：新增验收条款 **AC10-ADD**——`MarketDataPort.stream_candles()` 必须保持 `AsyncIterator[Candle]`；`confirm=0` 由 `dto.okx_candle_to_domain()` 返回 `None`，须在 `OKXMarketDataAdapter` / `OKXWebSocketClient` 内过滤，**禁止 `None`（`Candle | None` / `AsyncIterator[Candle | None]`）跨越端口边界**进入 use-case / domain（C9 + Issue 02）。属证据驱动重构（ADR-012），用户终审要求，锁定 Step 4 实现纪律。
- **M5 Step 3（2026-07-26）**：`OKXRestClient`（`xpr/adapters/okx/rest_client.py`）实现 `OrderPort` + `AccountPort`，**不实现** `MarketDataPort`（C9/B15）。
  - **C8 完成**：`OrderPort.place_order / cancel_order / get_order_status` 签名由 `Result[T, str]` 迁移至 `Result[T, AdapterError]`；`_request_json` 统一重试 / 错误分类核心；`OKXAdapterError` 不继承领域异常（C7）。
  - 交易所错误经 `Result[T, AdapterError]` 向应用层传递；`AccountPort` 裸返回方法在 `Failure` 时抛 `OKXAdapterError`。
  - 工具方法：`sync_time()`（GET `/public/time`）、`fetch_historical_candles()`（过滤 `confirm=0` 的 `None`，AC10-ADD）、`get_orderbook()`。
  - 单测 `tests/unit/adapters/okx/test_rest_client.py`（22 例，全绿）；全量门禁 ruff 0 / mypy --strict 0(98 文件) / import-linter 4 KEPT / pytest 820 passed。
- **M5 Step 4（2026-07-24）**：`OKXWebSocketClient`（`xpr/adapters/okx/ws_client.py`）——C9 生命周期状态机 + 流式行情引擎。
  - **C9 状态机（6 态）**：`WSConnectionState` = DISCONNECTED / CONNECTING / CONNECTED / SUBSCRIBED / STREAMING / RECONNECTING；单一 `_lifecycle` supervisor 任务拥有建连 / 读循环 / 重连；`disconnect()` 幂等关闭（由 `ApplicationBootstrap.shutdown()` 统一调用）。
  - **AC10-ADD**：`stream_candles()` 严格产出 `AsyncIterator[Candle]`；`confirm=0` 未闭合 K 线由 `okx_candle_to_domain` 返回 `None`，**仅在读循环内过滤不入队**，绝不跨越端口边界（C9 + Issue 02）；状态切换随 `stream_candles()` 调用立即生效（STREAMING），不依赖生成器首次迭代。
  - **双周期订阅**：`subscribe_candles` 为 fire-and-forget（OKX 语义），支持 15m + 1H 分别订阅；`unsubscribe_candles` 回到 CONNECTED。
  - **心跳**：应用层周期 ping + 响应对端 ping/pong；`heartbeat_timeout` 内无消息判僵死并触发重连。
  - **断线重连**：指数退避（上限 30s），重连后自动恢复既有订阅；次数耗尽置 `connect_failed_event` 并回到 DISCONNECTED。
  - **C7 异常层次**：新增 `OKXWebSocketError`（可重试）/ `OKXWebSocketStateError`（状态机非法转换，不可重试），均继承自 `OKXAdapterError`，不继承领域异常。
  - **dto.py WS 格式兼容**：`okx_candle_to_domain` 现支持 WS 8 列 `[ts,o,h,l,c,vol,volCcy,confirm]` 与 REST 9 列，原仅 9 列。
  - 单测 `tests/unit/adapters/okx/test_ws_client.py`（12 例，全绿，覆盖状态机 / AC10-ADD 过滤 / 双周期 / ping-pong / 重连重订阅 / 幂等关闭 / 退订 / paper 鉴权空操作 / 凭证登录 / 心跳 / 重连耗尽放弃）；全量门禁 ruff 0 / mypy --strict 0(99 文件) / import-linter 4 KEPT / pytest 832 passed / 覆盖率 96%。
- **M5 Step 4b（2026-07-26）**：`OKXMarketDataAdapter`（`xpr/adapters/okx/market_data.py`）——实现 `MarketDataPort`，组合 `OKXRestClient` + `OKXWebSocketClient`（C9）。
  - **AC2 落实**：`MarketDataPort` 由独立 `OKXMarketDataAdapter` 实现（非 `OKXRestClient`，B15/C9），向应用层屏蔽 OKX 双传输栈（REST 拉取 + WS 推送）复杂度。
  - **委托关系**：`subscribe_candles` / `unsubscribe_candles` / `stream_candles` 委托 `ws_client`；`fetch_historical_candles` / `get_latest_tick` / `get_orderbook` 委托 `rest_client` 助手方法。
  - **AC10-ADD 纯净性**：`stream_candles()` 严格返回 `AsyncIterator[Candle]`；`confirm=0` 的 `None` 已在 `ws_client` 读循环与 `dto.okx_candle_to_domain` 内过滤，适配器层仅透传闭合 K 线；`grep "AsyncIterator\[Candle | None\]"` 零匹配。
  - **`fetch_historical_candles(symbol, interval, start, end)`**：将端口 `[start, end]` 时间窗映射为 OKX `limit`（受单次上限 100 约束，OKX-127 分页为后续优化），委托 `rest_client` 后按窗口过滤并升序返回（OKX 默认降序）。
  - **`get_latest_tick` / `get_orderbook`**：直接回退 `rest_client`（`ws_client` 未订阅 tickers/books 频道，Step 4 冻结，WS 缓存为后续增强）；任意获取失败按端口契约返回 `None`。
  - **rest_client 补充**（`get_ticker` 助手方法，对齐 `get_orderbook`）：`OKXRestClient.get_ticker(inst_id) -> Tick` 经 `/api/v5/market/tickers` + `okx_tick_to_domain` 实现，供 `get_latest_tick` 回退；其余 `fetch_historical_candles` / `get_orderbook` 助手保持 Step 3 冻结形态。
  - 单测 `tests/unit/adapters/okx/test_market_data.py`（9 例，AsyncMock 验证委托 + 窗口过滤/升序 + 失败返回 None + stream 类型纯净）+ `test_rest_client.py` 增 `get_ticker` 直测（1 例）；全量门禁 ruff 0 / mypy --strict 0(100 文件) / import-linter 4 KEPT / pytest 842 passed / 覆盖率 96%。
- **M5 Step 5（2026-07-27）**：DI 工厂 + ApplicationBootstrap 接线（组合根）。
  - **DI 工厂** `xpr/adapters/okx/factory.py`：新增 `OKXAdapters` 数据类（`order` / `market` / `account` / `ws` / `session`）+ `build_okx_adapters(config, secrets, mode, *, instrument_id=None)`。内部创建共享 `aiohttp.ClientSession` / `OKXSigner` / `TokenBucketRateLimiter` / `TimeSync`，构造 `OKXRestClient`（base_url=config.rest_url）+ `OKXWebSocketClient` + `OKXMarketDataAdapter(rest, ws)`。
  - **设计收敛（采纳用户架构复核方案 A）**：`RuntimeMode`（BACKTEST/PAPER/LIVE，ADR-005）即"TradingMode"域概念，不新建枚举；`mode` → `simulated` 派生（LIVE→0 / 其余→1），用 `model_copy` 不污染入参 `config`；工厂放置于 `xpr/adapters/okx/`（与 OKX 同包，非新建顶层 `xpr/factory/`）。
  - **返回 `OKXAdapters` 数据类 v.s. 冻结计划 `tuple`**：在冻结的 `tuple[OrderPort, MarketDataPort, AccountPort]` 三端口基础上，额外暴露 `ws` 与 `session` 句柄——这是 C9「优雅关闭」所必需（shutdown 需 `disconnect()` + 关闭共享 session），属必要最小扩展。（决策依据见 **ADR-014**：OKX 适配器 Bundle 暴露生命周期句柄）
  - **ApplicationBootstrap 接线**（`xpr/entry/bootstrap.py`）：OKX 装配从同步 `configure()` 拆出到新增异步 `start()`（依据 aiohttp 约束——共享 `ClientSession` 构造需活跃事件循环）；`start()` 注册 OrderPort / MarketDataPort / AccountPort 到 DI 容器并保存 `_okx_ws` / `_okx_session` 句柄（受现有幂等守卫保护）。`shutdown()` 在 `_dispose_resources()` 中（异步）：ws 非 DISCONNECTED 时 `disconnect()` + 关闭共享 `session`，均 `try/except RuntimeError` 记 warning，不静默吞异常、不阻断关闭。
  - **AC 校验**：`AC2` MarketDataPort 由独立 adapter 实现 ✅；`AC10-ADD` `grep "AsyncIterator\[Candle | None\]"` 零真实匹配（仅 ws_client docstring 注释声明禁令）✅；`AC14` Domain 零改动（本步仅新增 factory.py + 改 entry/bootstrap.py，未动 ws/rest/market_data/domain）✅。
  - 单测 `tests/unit/adapters/okx/test_factory.py`（8 例：返回类型 / simulated 派生 LIVE→0 PAPER→1 / 入参 config 不被 model_copy 污染 / ws 句柄存在）+ `test_bootstrap.py` 增（start 注册三 OKX 端口 / start 幂等 / _dispose 连接中 ws 调 disconnect(AsyncMock STREAMING) / 未连接 ws 跳过 disconnect）；全量门禁 ruff 0 / mypy --strict 0(101 文件) / import-linter 4 KEPT / pytest 852 passed / 覆盖率 96%。

### Tech Debt (recorded)
- **TECH-DEBT-005**（不阻塞 Step 5，计划 Step 6/7 处理）：引入异步关闭生命周期 API。`ApplicationBootstrap.shutdown()` 当前为同步方法，内部 `asyncio.run(self._dispose_resources())`；当调用环境已存在事件循环（pytest-asyncio / Jupyter / FastAPI lifespan / asyncio service）时会抛 `RuntimeError: asyncio.run() cannot be called from a running event loop`（Step 5 测试已通过规避）。建议未来增加 `async def shutdown_async()`（直接 `await self._dispose_resources()`），保留同步 `shutdown()` 兼容 CLI 等无循环调用方；CLI 走 `shutdown()`，Async Server 走 `await shutdown_async()`。

### Changed
- 清理工作树缓存目录（`.ruff_cache`/`.mypy_cache`/`.pytest_cache`/`.import_linter_cache`），
  均已由 `.gitignore` 忽略。

## [0.4.0] - 2026-07-23

### Added
- **M4 数据库层（MS-004）**
  - PostgreSQL 异步引擎与异步会话工厂（`asyncpg` + `AsyncSession`）。
  - SQLAlchemy 2.0 ORM 模型：`candles`（RANGE 分区父表 + 6 个月分区）、`orders`/`signals`/`positions` 及约束/索引。
  - 仓储实现（candle/order/position/signal）+ 确定性 UUID5 幂等 upsert。
  - ORM↔领域映射层（NewType 安全转换）。
  - 数据库健康检查（连接 + 连接池状态）。
  - Redis 适配器：JSON 缓存、分布式锁（ttl≤30s 校验）、PubSub。
  - Alembic 迁移骨架：`env.py`（异步）+ `001_initial_schema.py`，offline DDL 校验通过。
  - `bootstrap.py` 集成：引擎/会话工厂/Redis 异步注册与释放。

### Changed
- `pyproject.toml` 增加 Alembic / 迁移相关 per-file-ignores（E402 for `alembic/env.py`）。

### Fixed
- 修复 `mappers.py` 中 NewType（Price/Quantity/ClientOrderId/ExchangeOrderId）误用 `.value` 的类型错误。
- 修复 `health.py` / `redis/cache.py` / `redis/pubsub.py` 的 mypy --strict 类型断言。

## [0.3.0] - 2026-07-23

### Added
- **M3 日志系统（MS-003）**
  - `StructuredJSONFormatter` 与 `ConsoleFormatter`（开发用）。
  - `ContextVar` 日志上下文（trace_id + 结构化字段）。
  - `StructuredLogger` 包装器（`**kwargs` → `extra={"_structured": ...}`）。
  - `LoggingConfigurator`：JSON/Console + 文件轮转（size/time）+ 异步 QueueHandler/QueueListener。
  - 敏感字段自动脱敏（复用 M2 masking）。
  - `bootstrap.py` 集成日志配置与关闭。

## [0.2.0] - 2026-07-23

### Added
- **M2 配置中心（MS-002）**
  - 9 个 Pydantic 配置模型，`SecretStr` 敏感字段。
  - 配置优先级链（default.yaml < env.yaml < .env < 环境变量）。
  - `SecretProvider` ABC（当前 `EnvSecretProvider`，预留 Vault）。
  - 密钥脱敏工具。
  - 5 套环境配置（default/development/test/paper/live）。

## [0.1.0] - 2026-07-22

### Added
- **M1 架构骨架（MS-001）**
  - 六边形架构分层：domain / ports / use_cases / adapters / infrastructure / entry。
  - DDD 七限界上下文：market / order / account / risk / strategy / fund_safety / shared。
  - 端口抽象（repository / market_data / order / account / risk / notification）。
  - 依赖注入容器（DI）。
  - 运行模式枚举（BACKTEST / PAPER / LIVE）。
  - AI 开发规范体系（XPR_MASTER_SPEC + 17 份规范文档）。
  - 6 个架构决策记录（ADR）。
  - pre-commit、CI 工作流、部署骨架。

[0.4.0]: https://github.com/local/xpr/releases/tag/v0.4.0
[Domain Frozen v1.0]: https://github.com/local/xpr/releases/tag/domain-frozen-v1.0
[0.3.0]: https://github.com/local/xpr/releases/tag/v0.3.0
[0.2.0]: https://github.com/local/xpr/releases/tag/v0.2.0
[0.1.0]: https://github.com/local/xpr/releases/tag/v0.1.0
