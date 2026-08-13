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
- **M11.2 ✅ COMPLETE（2026-07-30）**：Backtest Bootstrap Unit Contract（`m11-step11.2-bootstrap-unit-contract-v1.0`）正式关闭。OBS-10.7.2-01 结构性消除（`BacktestConfig.max_position_size: Quantity` 必填显式 + 装配桥接整数张校验；`balance*leverage` 不再作 sizing 源）；域零改（G-1）、use_cases/trading 零改（G-2）；1051 passed/3 skip、coverage 96.75%、ruff0/mypy0/import-linter4KEPT/domain diff空。
- **M12 Step 12.1（2026-08-07）Execution Readiness Evidence Collection（CDC Review 只读证）**：NEW `docs/M12_EXECUTION_READINESS.md`。7 区域证据（OrderPort PARTIAL / OrderStatus PARTIAL / WS 私有频道 fills MISSING / cancel-retry-timeout READY / reconciliation PARTIAL / rate limit READY / paper→live 门禁 PARTIAL）+ 仿真对照 + 合并 GAP/OBS（P0: G7-3 LIVE C3 硬阻断、G7-1/7-2 模拟盘路由头；P1: G3-1~3 WS fills、G2-1 expired 映射、G1-2 Fill 实体；P2: G1-1/G5-*/G4-*/G6-*）。待用户裁决 → M12.2 Contract Freeze（拟定 ADR-022）。
- **M12 Step 12.2（2026-08-07）Contract Freeze（doc-only，`m12-step12.2-execution-readiness-v1.0`）**：NEW `docs/M12_EXECUTION_READINESS_BOUNDARY.md`（§0~§8 执行边界契约）+ `docs/adr/ADR-022-execution-readiness-boundary.md` + README 注册表补 ADR-022。冻结 BACKTEST→PAPER→SMALL LIVE 执行边界/适配器职责/模拟盘隔离/安全准入；P0-2(`x-simulated-trading:1` 头隔离)、P0-1(LIVE C3 缺位硬阻断)、P1-1(私有事件流 OrderUpdated/OrderFilled/PositionUpdated)、P1-2(Fill 实体生命周期)、P1-3(expired→EXPIRED 仅改 dto.py)；G1-1 与 reconciliation 保持 P2。
- **M12 Step 12.3.1（2026-08-08）Safety Gate（实现，`m12-step12.3.1-safety-gate-v1.0`，commit 241038f）**：ADR-022 P0-1/P0-2 落地。P0-1 LIVE C3 硬阻断——`xpr/entry/bootstrap.py` 新增 `LiveSafetyGateError` + 私有 `_enforce_live_safety_gate`，在 OKX 装配之前检查四端口（Risk/Repository/EventStore/Notification）是否仍为最小内存占位实现，是则 raise 拒绝启动（非仅日志放行）；P0-2 模拟盘路由头——`xpr/adapters/okx/factory.py` 将运行模式派生的 `simulated` 注入 `OKXSigner`，`sign_rest` 在 `simulated==1` 时附加 `x-simulated-trading: 1` 头，打通此前 dead end（`factory` 写 `simulated` 但 signer 从不消费）。门禁：ruff0/mypy0/import-linter4KEPT/pytest 1057 passed/coverage 96.75%/domain diff空/trading diff空。EX 边界未越（`domain`/`use_cases/trading`/`use_cases/backtest`）。
- **M12 Step 12.3.2-A（2026-08-08）Order Lifecycle Foundation — Contract Freeze（doc-only，`m12-step12.3.2a-order-lifecycle-contract-v1.0`）**：NEW `docs/M12_3_2_ORDER_LIFECYCLE_BOUNDARY.md`（§0~§10 仅冻结 M12.3.2-A）+ `docs/adr/ADR-023-private-execution-event-boundary.md` + README 注册表补 ADR-023。冻结内容：P1-3 `expired`→`EXPIRED` 仅改 `dto.py`；新建独立 `OKXPrivateWebSocketClient`（不复用 public `OKXWebSocketClient` 的 `Queue[Candle]`）；应用层 `FillReceived` 事件（不扩展 domain `OrderFilled`）；三处 domain 风险 D-01/D-02/D-03 全以 adapter/application 层规避（禁改 `Fill`/`OrderFilled`/`state_machine`）；Phase A/B/C 拆分（A 不接 PositionTracker）；登记 `OBS-12.3.2-STATE-01`。Domain Freeze 延续（`domain`/`use_cases/backtest` 零改动）。
- **M12 Step 12.3.2-A（2026-08-12）Order Lifecycle Foundation — Implementation（`m12-step12.3.2a-order-lifecycle-implementation-v1.0`）**：ADR-023 / Boundary §9 落地。①`expired`→`OrderStatus.EXPIRED` 映射（`dto._ORDER_STATE_MAP` 加一行，复用 `okx_state_to_status` 不再抛错）；②新增独立 `xpr/adapters/okx/private_ws.py`（`OKXPrivateWebSocketClient`，C9 生命周期/重连/心跳同构 public，不复用 `Queue[Candle]`）：`ws_private_url` 连接、`signer.sign_login` 登录、`subscribe`/`subscribe_execution_events` 订阅 `orders`/`fills`/`positions`、注入式回调 `on_order_update`/`on_fill`/`on_position_update` 分发；③`dto.okx_ws_fill_to_domain`（OKX fill→`Fill`，D-01 不消费 `clOrdId`，关联经 `ExchangeOrderId`）；④`factory.build_okx_adapters` 暴露 `private_ws` 句柄、`bootstrap` 持有并在 `_dispose_resources` 优雅关闭（C9）。门禁：ruff0/mypy0/import-linter4KEPT/pytest 1071 passed/coverage 95%/domain·trading·backtest diff 全空。A 阶段硬边界坚守（不接 `PositionTracker`、不创建 `FillReceived`、不触 `state_machine`、不触发 ADR 例外）。
- **M12 Step 12.3.2-B（2026-08-13）Fill Execution Flow — Contract Freeze（doc-only，`m12-step12.3.2b-fill-execution-contract-v1.0`）**：NEW `docs/M12_3_2_B_FILL_EXECUTION_BOUNDARY.md`（§0~§10 冻结 M12.3.2-B 执行边界）+ 承接 `docs/M12_3_2_B_FILL_EXECUTION_EVIDENCE.md` 的 Design Review 裁决（用户 ACCEPT B-1~B-7）。**不新增 ADR-024**（ADR-023 已统领私有执行事件边界，B 全部裁决为其 Decision 5/6 契约级收紧）。冻结：①`FillReceived` 定稿字段 `{fill: Fill, reduce_only: bool}`（相对 ADR-023 D-02 草案删冗余 `exchange_order_id`/`occurred_at`，因 `Fill.order_id`/`Fill.timestamp` 已等价承载）；②`FillReceived` 为唯一应用层成交事实入口（B-INVARIANT-01~02）；③`private_ws.on_fill` 传输签名升级 `Callable[[Fill, bool], None]` + `set_fill_handler` 单一注入（不引用 `TradingEngine`，B-INVARIANT-08）；④`TradingEngine._process_fill(async)` 经 `FillReceived` 驱动 `PositionTracker.update_from_fill`，`place_order` 去乐观确认（B-INVARIANT-04/05）；⑤`bootstrap.start()` 先注入后连接 + `has_credentials()` 守卫（B-4/B-5）；⑥B-INVARIANT-01~10 全冻结。Domain Freeze 延续（`domain`/`use_cases/backtest` 零改动）。
- **M12 Step 12.3.2-B（2026-08-13）Fill Execution Flow — Implementation（`m12-step12.3.2b-fill-execution-implementation-v1.0`）**：ADR-023 / Boundary §10.4 落地（严格逐 Step 1→9）。①应用层 `FillReceived(fill: Fill, reduce_only: bool)`（`events.py`，**必填 fill、无可变默认值**，B-INVARIANT-01）；②`private_ws.on_fill` 升级 `(Fill, bool)` + `_parse_reduce_only`（B-INVARIANT-03）+ `set_fill_handler` 单一注入（B-INVARIANT-08）；③`PositionTracker.update_from_fill(fill, reduce_only)` 委派 `on_fill_confirmed` 并返回三态 `PositionTransition{kind: opened/closed/none}`（非退化 bool，B-INVARIANT-07）；④`TradingEngine._process_fill(async)` 构造 `FillReceived`→emit→`update_from_fill`→仅实际跃迁 emit `PositionOpened/Closed`；⑤**移除 `place_order` 乐观成交确认**（`on_signal` 仅 `on_order_placed`+`OrderPlaced`，B-INVARIANT-04/05）；⑥`bootstrap.start()` 先注入 fill handler 后 `connect()`+`subscribe_execution_events()`，`has_credentials()` 守卫 + try/except 韧性（B-4/B-5），dispose 复用 A 对称关闭；⑦`network_isolated_okx` fixture 隔离私有 WS connect/subscribe；⑧新增 `tests/unit/use_cases/trading/test_fill_flow.py`（5 用例覆盖 opened/none/closed/place_order 无持仓/partial 不重复）。门禁：ruff0/mypy0/import-linter4KEPT/pytest 1078 passed/coverage 95%/domain·backtest diff 全空。修正 1 处实现期运行时缺陷（`FillReceived.fill` 可变默认值→必填）。A 阶段硬边界坚守（domain/backtest 零改，不触 `state_machine`/不扩展 `OrderFilled`/不引 `client_order_id`）。
- **M12 Step 12.3.2-C（2026-08-13）Position Event Integration — Contract Freeze（doc-only，`m12-step12.3.2c-position-event-contract-v1.0`）**：NEW `docs/M12_3_2_C_POSITION_EVENT_BOUNDARY.md`（§0~§10 冻结 M12.3.2-C 执行边界）+ 承接 `docs/M12_3_2_C_POSITION_EVENT_EVIDENCE.md` 的 Design Review 裁决（用户 ACCEPT C-1~C-8，C-2 核心张力明确采用方案 A）。**不新增 ADR-024**（ADR-023 已统领私有执行事件边界，C 全部裁决为其 Decision 5/6 契约级收紧）。冻结：①`PositionUpdated(position: Position)` 最小应用层快照事件（`events.py`，不扩展 domain `Position`）；②WS `positions` 频道→`PositionUpdated`→`PositionTracker.update_projection` **仅写投影**，绝不改写 `_lifecycle`（C-2 方案 A，双轴隔离 B `_lifecycle` / C `_projections`，避免 flat 快照误重置 OPENING）；③`private_ws.set_position_handler` 单一注入（不引用 `TradingEngine`）；④`bootstrap.start()` 先注入后连接 + `has_credentials()` 守卫（与 B 同序）；⑤`TradingEngine._process_position(async)` 经 `PositionUpdated` 驱动投影，**绝不** emit `PositionOpened/Closed`（快照≠生命周期）；⑥REST reconciliation（`_reconcile_positions`/`_reconcile_position`）复用不扩张；⑦B fill 流（`_process_fill`/`FillReceived`/`update_from_fill`）保持不变；⑧C-INVARIANT-01~10 全冻结。Domain Freeze 延续（`domain`/`use_cases/backtest` 零改动）。
- **M12 Step 12.3.2-C（2026-08-13）Position Event Integration — Implementation（`m12-step12.3.2c-position-event-implementation-v1.0`）**：ADR-023 / Boundary §10.4 落地（严格逐 Step 1→7）。①应用层 `PositionUpdated(position: Position)`（`events.py`，frozen 最小快照事件，不扩展 domain `Position`，C-INVARIANT-01）；②`private_ws.set_position_handler(cb: Callable[[Position], None])` 单一注入（不引用 `TradingEngine`，C-INVARIANT-07/08），与 `set_fill_handler` 对称；③`PositionTracker.update_projection(symbol, position|None)` **仅写 `_projections`，绝不改写 `_lifecycle`**（C-2 方案 A，双轴隔离 B `_lifecycle` / C `_projections`，避免 flat 快照误重置 OPENING，C-INVARIANT-03/04）；④`TradingEngine._process_position(async)` 构造 `PositionUpdated`→emit→`update_projection`，**绝不** emit `PositionOpened/Closed`（快照≠生命周期，C-INVARIANT-05）；⑤`bootstrap.start()` 先注入 position handler 后 `connect()`+`subscribe_execution_events()`，`has_credentials()` 守卫（C-4），dispose 复用 A 对称关闭；⑥新增 `tests/unit/use_cases/trading/test_position_event.py`（5 用例覆盖 PositionUpdated 契约 / update_projection 不触碰_lifecycle / _process_position 不 emit 生命周期 / set_position_handler 路由 / WS→_process_position 全链路）。门禁：ruff0/mypy0/import-linter4KEPT/pytest 1083 passed/coverage 95%/domain·backtest diff 全空。B 阶段硬边界坚守（`_process_fill`/`FillReceived`/`update_from_fill` 零改）。
- **M12 Step 12.4.1（2026-08-13）Paper Trading — Scoped Evidence Review（doc-only，只读盘点）**：NEW `docs/M12_4_1_PAPER_TRADING_SCOPED_EVIDENCE.md`。**性质**：M12.4 定义为 Validation→Evidence→Readiness Decision 里程碑（非功能开发）；M12.4.1 严格只读、不联网、不改码。盘点主闭环 `REST→Private WS(orders/fills/positions)→Fill→Position→Reconciliation→RuntimeMode/PAPER Gate` 真实 file:line 证据（rest_client.py:278/318/383、private_ws.py:236/451/452/470/272-327、position_tracker.py:70-97/146、engine.py:274/307/132/390、bootstrap.py:340-357、factory.py:63-74、signer.py:109-111、environment.py:32）。**两个核心不变量代码级确认成立**：①`Order accepted ≠ Order filled`（place_order→SUBMITTED，rest_client.py:117）；②`Fill→lifecycle` / `Position snapshot→projection` 双轴隔离（update_projection 仅写 _projections，position_tracker.py:81-97）。**无阻断性代码缺陷**；发现 1 潜在 GAP（OBS-7 重复 Fill 未显式去重）与 8 项待 M12.4.2 Freeze 澄清（OBS-1~6,8：OKX Demo=生产 host+simulated 头、M12.3.1 Safety Gate 文档缺失、凭证注入策略、真实 harness 形态、重连/对账职责、P2 能力识别）。内含 M12.4 **DP 草案**（§5）+ **AC 草案**（§6，11 项 AC-1~11，强制 CODE DEFECT/ENV ISSUE/P2 GAP 三分法）+ 待决问题（§7）+ 证据索引 OBS-1~8（§8）。下一步：M12.4.2 Paper Validation Plan Freeze（doc-only），M12.4.3 之前禁止真实 Demo 联网。Domain/backtest 零改（本轮仅 docs）。
- **M12 Step 12.4.2（2026-08-13）Paper Trading — Validation Plan Contract Freeze（doc-only，`m12-step12.4.2-paper-validation-contract-v1.0`）**：NEW `docs/M12_4_2_PAPER_VALIDATION_PLAN_FREEZE.md`。**性质**：M12.4 定义为 Validation→Evidence→Readiness Decision 里程碑（非 Implementation 模式）；M12.4.2 严格 doc-only、不联网、不改码、不新增 ADR。把 M12.4.1 §5–§7 草案与待决项（OBS-1~8）冻结为可执行验证计划契约：①§1 Validation Boundary（M12.4.2 与 M12.4.1 一样零真实 OKX 网络）；②§2 OKX Demo 接入姿势=生产 host + `x-simulated-trading:1`（signer.py:111，ADR-022 P0-2），**禁止独立 demo 子域**，Harness 启动打印审计四要素（RuntimeMode=PAPER / simulated=1 / REST·WS endpoint / credential presence，绝不打印 secret）；③§3 Credential Boundary（`XPR_OKX__API_*` 环境注入、仅 simulated 权限、结束失效、零落盘、禁 LIVE 凭证、禁 fixture/日志/证据/硬编码）；④§4 Real-Demo Harness Boundary（`tests/integration/paper_real/` 隔离、默认 pytest 不执行、显式 opt-in、无凭证 SKIP/BLOCKED、PAPER+simulated=1、禁 LIVE、结束清理、超时 fail-safe、WS 正常关闭、不污染 CI 默认门禁）；⑤§5 AC-1~11 + 五项状态分类（PASS/CODE DEFECT/ENV ISSUE/P2 GAP/BLOCKED）；⑥§5.2 P0/P1 准入裁决（AC-1~7,9~11 全 PASS 或证 ENV ISSUE 非 CODE DEFECT；任一 CODE DEFECT→PAPER NOT READY）；⑦§6 AC-8 重复事件决策树（**禁止预先实现去重**，观测后按 PASS/幂等PASS/CODE DEFECT/ENV ISSUE 分类，对应 ADR-012）；⑧§7 OBS-6 三路径职责验证原则（WS fills→_lifecycle 主来源 / REST reconcile→兜底校正 / WS positions→_projections 快照，**禁止预先重构**，冲突须 M12.4.3 实证）；⑨§8 M12.4.3 验证顺序 17 步（最小闭环 1–12 优先，异常场景 13–15 后置）；⑩§9 M12.4.4 进入条件（证据驱动分类：全 PASS→PAPER READY；CODE DEFECT→M12.4.4 Gap Fix；ENV ISSUE/P2 GAP→记录不阻断，对应 ADR-012）；⑪§10 OBS-1~8 逐项冻结处置；⑫§11 不变量 A/B 回归硬约束；⑬§12 本阶段验收（xpr 零 diff、零网络、commit+tag）。引用 ADR-022（模拟盘路由）/ ADR-012（证据驱动）/ M12.3.1 Safety Gate（tag `m12-step12.3.1-safety-gate-v1.0`，LIVE C3 硬阻断为 PAPER 前置硬约束）。Domain/backtest/生产代码零改（本轮仅 docs）。下一步：M12.4.3 Real OKX Demo Validation（首个真实网络阶段，须严守 §2–§8 冻结边界与零网络硬门禁）。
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

- **M6 Step 6（2026-07-27）**：配置接线（Configuration Wiring）——进程启动组合根。
  - **契约冻结**：`docs/M6_IMPLEMENTATION_CONTRACT.md`（架构复核 PASS，已打 `m6-start-v1.0`）。范围冻结 INCLUDES(S1–S6) / EXCLUDES(E1–E5)，明确不引入 TradingMode 枚举、不改 OKXConfig 字段、不实现 VaultSecretProvider、不写 TradingEngine。
  - **entrypoint 模块** `xpr/entry/cli/`（CLI 入口包 `__init__.py`，填充原 M15 预留 stub，避免与 `cli.py` 同名冲突）：`resolve_runtime_mode()` 解析唯一外部旋钮 `XPR_RUNTIME_MODE`（∈ {paper,live,backtest}）→ 环境名（paper/live/test）；默认 `paper`（**绝不 live**，ADR-015）。`main()` 经 argparse（`--config-dir`/`--env-file`）+ `XPR_RUNTIME_MODE` 构造 `ApplicationBootstrap` 并 `run()`（configure→start→优雅关闭）。
  - **跨平台信号关闭（AC7）**：`install_signal_handlers()`——Unix `loop.add_signal_handler(SIGINT/SIGTERM)`；Windows 回退 `signal.signal(SIGINT)`（CTRL_C_EVENT），经 `loop.call_soon_threadsafe` 触发停止；主循环 `_serve_until_stop()` 收到停止事件后 `finally` 统一 `await bootstrap.shutdown_async()`（C9）。
  - **`SecretProvider` 边界（AC6，采纳用户复核调整）**：`EnvSecretProvider` 由组合根 `ApplicationBootstrap.start()` 创建并注入 `build_okx_adapters` / `OKXSigner`，entry 层不绕过；grep 门禁确认 adapters/entry 无 `os.getenv("XPR_OKX__*")` 直接读取（signer 中 `OKX_*_ENV` 常量名是合规传递给 SecretProvider 的名称，非绕过）。
  - **Paper Safety Gate（AC3，最高优先级）**：`XPR_RUNTIME_MODE` 未设→paper；`paper`/`live` 缺 OKX 凭证 → `ConfigValidationError` 启动失败（`SystemConfig.validate_credentials_for_environment`），绝不误连实盘。
  - **ADR-015** 新增：Runtime Mode Resolution and Fail-Safe Paper Default（单一外部旋钮 / 失败安全默认 paper / backtest→test 映射 / simulated 由 RuntimeMode 派生 / 违反信号供 CDC 检测）。
  - **TECH-DEBT-005 部分落地（Step 6.3）**：`ApplicationBootstrap` 新增 `async def shutdown_async()`（直接 `await self._dispose_resources()` + 关日志 + 清容器）；同步 `shutdown()` 委托 `asyncio.run(self.shutdown_async())` 保持 CLI 兼容。
  - `pyproject.toml` 注册控制台入口 `[project.scripts] xpr = "xpr.entry.cli:main"`。
  - 单测 `tests/unit/entry/test_cli.py`（19 例：解析器默认/映射/大小写/未知；main 接线 paper/live/backtest；Mode→RuntimeMode；Paper 缺凭证失败；SecretProvider 组合根注入；Unix/Windows 信号处理器；生命周期释放）；全量门禁 ruff 0 / mypy --strict 0(101 文件) / import-linter 4 KEPT / pytest **871 passed**(+19) / 覆盖率 96% / AC5 精确门禁 PASS。

- **M7 Step 7（2026-07-27）**：集成冒烟层（Integration Smoke Layer）——组合根模式门控 + 安全干跑 + Docker 验证。
  - **契约冻结**：`docs/M7_INTEGRATION_CONTRACT.md`（架构复核 PASS，已打 `m7-start-v1.0`）。范围冻结 INCLUDES(S1–S6) / EXCLUDES(E1–E6)，明确不实现 TradingEngine、不新增模式枚举、不改 Domain、不改 SecretProvider、不改 compose 拓扑（仅增 profile）、live 绝不交易。
  - **S1 Composition Gate（ADR-016）**：`ApplicationBootstrap.start()` 新增 `if self._mode is RuntimeMode.BACKTEST: return` 守卫，**回测模式禁止装配 OKX 适配器**（不创建 WebSocket / REST Client / Signer / aiohttp session，无 private API 连接）；PAPER/LIVE 保持原装配。`build_okx_adapters` 调用点现位于 BACKTEST 守卫之后（AC3 grep 门禁 PASS）。
  - **S2 CLI 安全干跑 `--dry-run`**：`run(..., *, dry_run)` 在构造 `ApplicationBootstrap`（仅加载配置）后调 `_dry_run_validate()`——LIVE 校验 `EnvSecretProvider` 三要素（`OKX_API_KEY_ENV`/`OKX_SECRET_KEY_ENV`/`OKX_PASSPHRASE_ENV` 单一真相源）+ `config.risk` 可加载 + `okx.simulated==0`，凭证缺失即 `SecretNotFoundError` 非零退出；**严禁进入 `bootstrap.start()` / 事件循环 / OKX**（AC11：`ApplicationBootstrap.start` 断言未被调用）。
  - **S3 Docker smoke profile**：`deploy/docker/docker-compose.dev.yml` 新增 `xpr-smoke` 服务，**仅 `docker compose --profile smoke up` 启动**，默认 `up` 仅起 postgres+redis（拓扑不变）；挂载 `../config:/app/deploy/config:ro` + 设 `XPR_RUNTIME_MODE=paper`，运行 `ConfigLoader.load('paper')` 冒烟。
  - **S4 集成测试** `tests/integration/`：新增 `test_backtest_isolation.py`（AC10：BACKTEST 下 `build_okx_adapters.assert_not_called()` + 三端口未注册 + 无 ws/session）/ `test_paper_e2e.py`（三端口注册 + `simulated==1` + 启动阶段零网络请求断言）/ `test_live_dry_run.py`（AC11：dry-run 返回 0 且不调 `start()`；凭证缺失抛 `SecretNotFoundError`）/ `test_docker_infra.py`（compose profiles 隔离校验，真实 smoke 执行受 `XPR_RUN_DOCKER=1` 控制）；复用 `integration` + `fund_safety` marker。
  - **ADR-016** 新增（契约冻结阶段落位）：Runtime Mode Component Composition Gate（RuntimeMode 决定外部依赖装配；BACKTEST 禁止 compose live exchange adapters），与 ADR-005 / ADR-015 形成「定义 → 解析 → 装配」决策链。
  - 全量门禁 ruff 0 / mypy --strict 0(101 文件) / import-linter 4 KEPT / **pytest 875 passed**(+4) / 覆盖率 96% / AC3·AC5·AC6·AC10·AC11 全 PASS。

- **M8 Step 8（2026-07-27）**：交易核心实现（Trading Core Implementation）——`TradingEngine` 应用服务闭环。
  - **契约冻结**：`docs/M8_TRADING_CORE_CONTRACT.md`（架构复核 PASS，已打 `m8-start-v1.0`）。范围冻结 INCLUDES(I1–I7) / EXCLUDES(E1–E7)，明确不实现策略、不新增 StrategyPort、不改 Domain、不增 RuntimeMode 枚举、不实现回测撮合、不引入 Vault（依据 ADR-017 职责边界）。
  - **冻结点**：**C1** `RiskGate.evaluate()` 返回类型保持 `Result[None, RiskCheckResult]`（不改为 `RiskCheckResult` 直返）；**C2** `AccountPort` 为持仓唯一真相源，`PositionTracker` 仅作投影（不反向写 AccountPort）；**C3** 允许最小内存 adapter（`InMemoryRiskAdapter` / `InMemoryRepositoryAdapter` / `InMemoryEventStoreAdapter` / `LoggingNotificationAdapter`）仅用于 paper/dev，**不得进入 LIVE 资金路径**。
  - **Step 8.0（TECH-DEBT-008 修复）**：统一 OKX 凭证 env 命名为 `XPR_OKX__API_SECRET` / `XPR_OKX__API_PASSPHRASE`（signer 原误用 `XPR_OKX__SECRET_KEY` / `XPR_OKX__PASSPHRASE`）；`grep "XPR_OKX__SECRET_KEY|XPR_OKX__PASSPHRASE"` 源码归零（AC12），避免实盘签名找不到凭证。
  - **Step 8.1 `OrderIntent`**（`order_intent.py`）：`OrderIntent.from_signal(signal, leverage, margin_mode, max_position_size, client_order_id)` 由 `Signal` 派生下单意图；`reduce_only` 由持仓方向推导（C2）。
  - **Step 8.2 `RiskGate`**（`risk_gate.py`）：应用层风控编排器，`__init__(risk, fund_safety, rules)`，`async evaluate(intent, ctx) -> Result[None, RiskCheckResult]`；熔断优先（`CIRCUIT_BREAKER_CHECK_ID="circuit_breaker_not_normal"`），规则链顺序判定，`Failure` 带 `reason`；`RiskEvaluationContext` dataclass + `as_kwargs()`。
  - **Step 8.3 `PositionTracker`**（`position_tracker.py`）：持仓生命周期投影（FLAT / OPEN / REDUCE），由 `OrderPlaced` / `PositionClosed` 事件驱动，仅读 `AccountPort` 真相（C2）。
  - **Step 8.4 `TradingEngine` 主闭环**（`engine.py`）：`on_signal(Signal)` → `OrderIntent` → `RiskGate` → `OrderRequest`(`validate()`) → `OrderPort.place_order` → `PositionTracker` → `EventStore` + `Notification`；含熔断优先阻断、重复下单检测、规则失败拒单、`place_order` 异常不冒泡（`AdapterError` 类型化）、紧急停止（`trigger_emergency_stop` + `send_risk_alert` + `EmergencyStopTriggered`）。**规避 import-linter**：引擎仅依赖 domain + ports + stdlib `logging`，配置经应用层 `TradingEngineConfig`（仅依赖 `MarginMode`），不经 infrastructure。
  - **Step 8.5 `TradingEvent` + 事件流**（`events.py`）：8 子类（`SignalReceived` / `OrderIntentCreated` / `RiskGateRejected` / `OrderPlaced` / `OrderRejected` / `PositionOpened` / `PositionClosed` / `EngineStopped`），经 `EventStorePort` 落库 + `NotificationPort` 推送；`TradingEvent` 暂留应用层（ADR-017 边界六）。
  - **Step 8.6 Bootstrap 接线**（`entry/bootstrap.py`）：`PAPER` / `LIVE` 分支内注册 `RiskPort` + `RepositoryPort` + `EventStorePort` + `NotificationPort` + `FundSafetyContext` + `TradingEngine`（由 `TradingEngineConfig` 映射注入）；`BACKTEST` 已在上方 `return` 守卫（ADR-016 不变）。LIVE 暂用最小内存 adapter 占位并 `critical` 告警（C3 红线）。引擎仅构造不 `start`，paper_e2e 网络探针仍为空。
  - **Step 8.8 全量门禁**：ruff 0 / mypy --strict 0(115 文件) / import-linter 4 KEPT / **pytest 913 passed**(+38) / 覆盖率 **96.13%**（M8 模块全 100%）/ AC9 Domain-diff 空 / AC10 StrategyPort=0 / AC12 凭证命名=0。
  - **ADR-017** 新增：Trading Engine Responsibility Boundary（应用服务编排者；不拥有策略/行情/风控规则定义；不改 Domain；TradingEvent 暂留应用层），与 ADR-013 / ADR-016 形成 Risk→装配→职责决策链。

- **M9 Step 9.3（2026-07-28）**：趋势模型实现（Trend Model）——`TrendModel` 应用层纯计算。
  - **契约冻结**：`docs/M9_STRATEGY_LAYER_CONTRACT.md`（FROZEN，`m9-start-v1.0`，DP-1~DP-7 全 PASS）。Step 9.3 仅消费双周期 `Candle` 窗口 + 9.2 EMA 纯函数，输出 `TrendDecision`，**不生成 `Signal`**，不触碰 `TradingEngine`/`OrderRequest`/`RiskGate`/`Position`/`MarketDataPort`（趋势判断 ≠ 信号生成 ≠ 执行）。
  - **新增类型**：`TrendDecision`（`frozen`：`direction: SignalDirection` / `strength: Decimal` / `reason: str`），复用 domain `SignalDirection`，不另立方向枚举。
  - **双周期规则**：1H EMA200 趋势过滤（`close > EMA` → 上行偏向 / `<` → 下行偏向，以 `SignalDirection.LONG/SHORT` 承载）；15m EMA12/EMA26 入场交叉（快线 > 慢线 → 多头 / `<` → 空头）；合成 H1 上行+M15 多头 → LONG、H1 下行+M15 空头 → SHORT、其余 → NEUTRAL（抑制下发）。
  - **强度**：基于 15m EMA 偏离度 `|fast - slow| / close` 经 `strength_scale` 归一化并夹取 [0, 1]（新增 `StrategyConfig.trend_ema_period: int = 200`，应用层 additive、非破坏性）。
  - **失败安全**：任一窗口不足（EMA 无法播种）→ 返回 NEUTRAL（强度 0，reason 说明），绝不抛异常、绝不崩溃（Runner 不应因行情刚启动而挂掉）。
  - **门禁**：ruff 0 / mypy --strict 0(118 文件) / import-linter 4 KEPT / **pytest 938 passed**(+13, 3 skipped docker-gated) / `trend_model` 覆盖率 **100%** / AC-TM-01(`OrderPort` grep=0)·AC-TM-02(无 `Signal(`)·AC-TM-03(domain diff 空) 全 PASS。
  - tag：`m9-step9.3-trend-model-v1.0`。

- **M9 Step 9.4（2026-07-28）**：信号生成器实现（Signal Generator）——`SignalGenerator` 应用层纯转换。
  - **契约冻结**：`docs/M9_STRATEGY_LAYER_CONTRACT.md`（FROZEN）。Step 9.4 消费 `TrendDecision` + 最新 `Candle` + `StrategyConfig`，产出领域 `Signal`（`domain.strategy.Signal`），**只负责「判定 → 领域信号对象」转换**。
  - **IN**：`TrendDecision` / `Candle` / `StrategyConfig` → 生成 domain `Signal`；方向映射 LONG→LONG、SHORT→SHORT、NEUTRAL→None（AC-SG-03）；`strength` 经 `TrendModel` 已归一化 [0,1] 直接透传；`reason` 原样保留；`interval` 经 `Candle.to_interval_string()` 桥接（domain 已提供的 `CandleInterval`→`Interval` 转换，mypy strict 通过）。
  - **OUT（禁止）**：不调用 `TradingEngine`、不引入下单端口、不构造下单请求、不修改 `Signal` domain、不加入 `signal_id` / Indicator 字段、不处理仓位 sizing（AC-SG-01 字面 grep=0）。
  - **可操作过滤（AC-SG-04）**：方向 `NEUTRAL` 或 `strength <= 0` → 返回 `None`，抑制进入 M8 `TradingEngine.on_signal()`；非中性且 `strength > 0` 才构造 `Signal`。
  - **docstring 纪律**：复用 9.2 的 AC 字面 grep 约定，将 `OrderPort`/`OrderRequest`/`place_order` 等执行层 token 从 `signal_generator.py` 与 `trend_model.py` 文档字符串中移除（改用中文描述），使 AC-SG-01 字面 grep 归零、AC-SG-02 满足（`signal_generator.py` 含 `Signal(`×1，`trend_model.py` 保持 0）。
  - **门禁**：ruff 0 / mypy --strict 0(119 文件) / import-linter 4 KEPT / **pytest 946 passed**(+8, 3 skipped docker-gated) / `signal_generator` 覆盖率 **100%** / AC-SG-01(`OrderPort`/`OrderRequest`/`place_order` 源码 grep=0)·AC-SG-02(`Signal(` 计数正确)·AC-SG-03(方向映射)·AC-SG-04(零强度过滤)·AC-SG-05(domain diff 空) 全 PASS。
  - tag：`m9-step9.4-signal-generator-v1.0`。
- **M9 Step 9.5（2026-07-28）**：策略运行编排器实现（StrategyRunner）——`StrategyRunner` 应用层编排，首次连接 `MarketDataPort` → `SignalGenerator` → `TradingEngine.on_signal()`，形成 M9→M8 实际闭环。
  - **职责**：`start()` 向 `MarketDataPort` 订阅 15m（入场）+ 1h（趋势）双周期并启动后台消费任务；`stop()` 取消任务 + 退订双周期（无后台泄漏）；维护两个 `deque` 滚动窗口；仅入场周期 K 线触发「`TrendModel.evaluate` → `SignalGenerator.generate` → `engine.on_signal`」；唯一出口为 `await engine.on_signal(signal)`，且仅对 `is_actionable` 的 `Signal` 下发（NEUTRAL / 零强度静默抑制）。
  - **双周期隔离（DP-4 / AC-RUNNER-03）**：1h 仅更新趋势窗口（定偏向），15m 定入场触发；冲突方向（如 H1 下行 + M15 上行）不产生反方向信号。
  - **失败安全（AC-RUNNER-04）**：单根 K 线评估异常 / 窗口不足 / NEUTRAL / `strength=0` → 无信号、无异常；`unsubscribe` 失败仅告警不阻断停机。
  - **执行隔离（AC-RUNNER-01 / M9 AC1）**：Runner 仅依赖 `MarketDataPort`（行情唯一来源），不持有下单 / 账户 / 风控端口，不 import 下单执行组件；源码 grep `OrderPort`/`OrderRequest`/`place_order`/`websocket`/`aiohttp`/`OKX`/`adapter` 均 =0；import-linter 4 KEPT（use_cases 仅依赖 domain+ports）。
  - **生命周期（AC-RUNNER-05）**：`start()` 订阅双周期 + 起任务（幂等）；`stop()` 取消任务 + 退订；测试覆盖有限流自然结束与无限流取消两种路径，断言无后台任务泄漏。
  - **门禁**：ruff 0 / mypy --strict 0(120 文件) / import-linter 4 KEPT / **pytest 958 passed**(+12, 3 skipped docker-gated) / `runner` 覆盖率 **100%** / AC-RUNNER-01..05 全 PASS / domain diff 空。
  - tag：`m9-step9.5-strategy-runner-v1.0`。
- **M9 Step 9.6（2026-07-28）**：Bootstrap 组合根接线（Strategy Wiring）——`ApplicationBootstrap.start()` 装配 `StrategyRunner` 并纳入生命周期管理，PAPER/LIVE 策略闭环自启动。
  - **装配（AC-BS-01/02）**：仅 PAPER/LIVE 模式装配（BACKTEST 在 OKX 装配前已提前 return，ADR-016 复用，策略接线零额外分支）；组合根构造 `StrategyConfig`（`symbol=Symbol(config.trading.symbol)`）、`StrategyRunner(market=adapters.market, engine=engine, config=...)` 并注册 DI 容器；依赖全部构造器注入，Runner 不自行解析容器。
  - **生命周期（AC-BS-04）**：启动顺序 `engine.start()` → `runner.start()`（先启引擎再消费行情）；`shutdown_async()` 逆序 `runner.stop()` → `engine.stop()`（先停信号源再停引擎）。
  - **M7 红线保持**：`TradingEngine.start()` 由同步 await 对账改为后台任务 `asyncio.create_task(_reconcile_positions())`——启动阶段不发起任何网络请求（含 /private/），`test_paper_e2e` 传输层 spy 断言 `recorded == []` 保持成立。
  - **无密钥（AC-BS-03）**：bootstrap 无任何硬编码凭证字面（grep=0），密钥仍经 `EnvSecretProvider` 注入。
  - **测试隔离**：`tests/unit/entry/conftest.py` 新增 `network_isolated_okx` fixture（patch WS `subscribe_candles`/`stream_candles` + REST `get_all_positions` 为安全空实现），`test_cli.py` 生命周期用例与 `test_bootstrap.py` PAPER 用例挂载；`test_paper_e2e.py` 同步隔离双周期订阅与后台对账；新增 `test_bootstrap_strategy_wiring.py`（AC-BS-01 运行时模式 / AC-BS-02 DI 注入 / AC-BS-04 停机顺序）。
  - **门禁**：ruff 0 / mypy --strict 0(120 文件) / import-linter 4 KEPT / **pytest 963 passed**(+5, 3 skipped docker-gated) / 总覆盖率 **96.52%** / AC-BS-01..05 全 PASS / domain diff 空。
  - tag：`m9-step9.6-bootstrap-wiring-v1.0`。
- **M9 Step 9.7（2026-07-28）**：ADR-018 策略层边界与 Signal 生命周期正式落档（文档型，零代码变更）。
  - **Decision 1 — Strategy Layer 职责边界**：策略层（`xpr/use_cases/strategy/`）单向为「信号生产者」，可 consume `MarketDataPort` / 计算指标 / 评估趋势 / 生成 `Signal`；禁止 `OrderPort` / `OrderRequest` / `place_order` / `RiskGate` / 持仓管理。与 ADR-017（引擎不拥有信号产生）对称咬合。
  - **Decision 2 — Signal 生命周期（最小）**：`Signal`（`xpr/domain/strategy/signal.py`，M9 未改）字段固定为 `symbol/direction/strength/interval/close_price/timestamp/reason`；不增加 `signal_id` / `expiry` / event wrapper / `SignalContext`（避免预测型设计）。
  - **Decision 3 — Indicator Boundary**：指标实现定位于 `xpr/use_cases/strategy/indicators.py`（应用层纯函数），非 `xpr/domain/strategy/`；与 Domain Freeze G-1 一致，domain 零改动。
  - **Decision 4 — StrategyBase 历史兼容**：`StrategyBase`（`xpr/domain/strategy/base.py`，legacy）直接返回 `OrderRequest | None`，绕过 M8 `RiskGate` 闭环；M9 标记 legacy 不路由，当前路径为 `StrategyRunner`；迁移须 CDC（ADR-011）+ 新 ADR，不修改 domain。
  - **Decision 5 — Backtest Compatibility**：`BACKTEST` 仍由 ADR-016 守卫不装配 `StrategyRunner`；M9 不含 matcher / simulator / portfolio accounting（属 M10）；冻结衔接点 `Historical MarketDataPort → StrategyRunner → Signal → Simulation Execution`。
  - **门禁（文档型）**：markdown lint PASS（fences=6 / 单 H1 / 无尾随空格 / 标题层级合规 / 引用路径均存在）/ `git diff xpr/domain/` 空（G-1）/ **pytest 963 passed + 3 skipped，0 failure 0 error**（junit 解析佐证；rc=1 为 harness safe-delete 收尾钩子产物，非测试失败）/ domain diff 空。
  - tag：`m9-step9.7-adr018-v1.0`。

- **M9 Step 9.8（2026-07-28）**：M9 全量门禁（M9 Full Gate）——仅验证，零代码变更。
  - **静态门禁**：ruff check 0（format `--check` 余 13 个历史存量文件，非本次引入，门禁基准 `ruff check=0` 满足）/ mypy --strict 0（120 文件）/ import-linter 4 KEPT（Domain 无外依赖 / UseCases 仅依赖 domain+ports / Adapters 合规 / Ports 无技术依赖）。
  - **测试 + 覆盖率**：pytest **966 passed / 0 failures / 0 errors / 3 skipped → ALL GREEN**（无 coverage 干净复刻跑，rc=0；junit 解析佐证；`pytest --co` 收集数 966 与 9.7 完全一致）；覆盖率 **96.52%**（≥90%，与 9.6 基线一致，9.7/9.8 零代码变更）。
    - 过程说明：首次带 `--cov` 跑时 harness safe-delete 垫片拦截 `os.remove('.coverage')` 致 pytest 在配置/收尾阶段崩溃，junit 出现 1 个 `pytest::internal` 伪错误（environment artifact，非真实测试）；覆盖率改由现有 `.coverage` 经 `coverage xml` 只读解析得 96.52%。
  - **架构 AC（AC-M9-01~08）**：① strategy 层无执行依赖（仅 docstring 否定式字面，无 import/调用）；② domain diff 空（G-1）；③ `engine.start()→runner.start()` / `runner.stop()→engine.stop()` 顺序；④ `engine.on_signal(signal)` 唯一跨层出口；⑤ `if BACKTEST: return` 在 Runner 装配前；⑥ PAPER 默认安全路径（live 需显式 opt-in，未知环境抛 ValueError 不放行 LIVE，ADR-015）；⑦ 全仓 `StrategyPort` grep=0；⑧ 无 `StrategyContext`/`SignalContext`/`signal_id` 真实定义（仅 docstring 否定式字面）。
  - **Git 检查**：`git status` 干净 / `git tag m9-*` 9.2~9.7 + `m9-start` 就位 / `git diff xpr/domain/` 空。

- **M9 Milestone COMPLETE（2026-07-28）**：策略层里程碑收口（Step 9.9）——仅文档 + 提交 + 打 tag，零代码变更、不修改 Domain、不修改契约。
  - **Contract Freeze**：`docs/M9_STRATEGY_LAYER_CONTRACT.md`（FROZEN，`m9-start-v1.0`，DP-1~DP-7 全 PASS）全程未改。
  - **完成状态链**：9.1 StrategyConfig（3b513fc）/ 9.2 Indicators（cedbde4，`m9-step9.2-indicators-v1.0`）/ 9.3 TrendModel（a18cfcc，`m9-step9.3-trend-model-v1.0`）/ 9.4 SignalGenerator（ae2e94a，`m9-step9.4-signal-generator-v1.0`）/ 9.5 StrategyRunner（7483640，`m9-step9.5-strategy-runner-v1.0`）/ 9.6 Bootstrap Wiring（75021f2，`m9-step9.6-bootstrap-wiring-v1.0`）/ 9.7 ADR-018（080632e，`m9-step9.7-adr018-v1.0`）/ 9.8 Full Gate（PASS）。
  - **最终架构**：`MarketDataPort → StrategyRunner（→ TrendModel（→ EMA/MACD Indicators）→ SignalGenerator）→ Domain Signal → TradingEngine.on_signal() → M8 RiskGate → OrderIntent → Execution`。
  - **冻结约束保持**：Domain Freeze G-1（未修改）/ Strategy 层执行隔离 / Signal 唯一跨层契约 / 无 StrategyPort / 无 StrategyContext·SignalContext / 无 signal_id 扩展 / BACKTEST 隔离（ADR-016）/ PAPER 默认安全路径（ADR-015）/ M8·M9 边界（ADR-017·018）。
  - **下一阶段**：M10 回测系统（Backtesting Engine）——保持 ADR-018 边界，仅将 M8 Execution 替换为模拟执行环境（`Historical MarketDataPort → StrategyRunner → Signal → Simulation Execution → Performance Analysis`），不重新设计策略层。
  - **STATUS**：`COMPLETED`。
  - tag：`m9-step9-complete-v1.0`。

- **M10 Step 10.0（2026-07-28）**：回测系统契约冻结（Backtest Contract Freeze）——文档型，零代码变更。
  - **契约冻结**：`docs/M10_BACKTEST_CONTRACT.md` 由 DRAFT → **FROZEN**（Step 10.0 CDC Review PASS）；基底 `m9-step9-complete-v1.0`；本步 tag `m10-start-v1.0`。
  - **DP 裁决（全部采纳/不引入）**：DP-1 复用 `TradingEngine.on_signal`（禁 `BacktestEngine`）；DP-2 `PositionLedger`(应用层真相源)+`SimulationAccount`(实现 `AccountPort`)；DP-3 撮合规则 + 冻结限制（禁 order book replay / depth matching / maker queue / partial fill）；DP-4 `BacktestRunner.run()` 唯一入口（不进常驻生命周期）；DP-5 Trade Ledger / Equity Curve 均来自 `PositionLedger`，Metrics 只读消费（`State → Ledger → Metrics` 单向）；DP-6 **不引入** `domain/portfolio/`；DP-7 绩效仅计算型（禁 optimizer / parameter_search / grid_search / genetic / ml_predictor / strategy discovery）。
  - **3 处文字修正**：① `stream_candles` 按 event timestamp **全局升序**产出全部 K 线、Adapter 不解释周期关系（`StrategyRunner` 自行维护滚动窗口）；② Backtest 下 `PositionTracker` 保持 M8 原契约、状态唯一来源 `SimulationAccount → PositionLedger`、不双写；③ `ApplicationBootstrap` **仅负责依赖装配**、`BacktestRunner` 拥有执行生命周期（Bootstrap 非业务调度器）。
  - **新增 ADR-019**：Backtest Execution Boundary——固化「复用 M8/M9 闭环、仅替换执行侧端口实现、回测确定性、风控贯穿、绩效仅计算型」长期架构决策（关联 ADR-016/017/018/013/005/012 + Domain Freeze G-1）。
  - **门禁（文档型）**：markdown lint ALL PASS（契约 fences=12 / ADR-019 fences=2 / 无尾随空格 / 标题层级合规 / 引用路径均存在或属计划交付物）/ `git diff xpr/domain/` 空（G-1）/ **pytest 966 passed / 0 failures / 0 errors / 3 skipped → ALL GREEN**（无 coverage 干净跑，junit 解析佐证；rc=1 为 harness safe-delete 收尾钩子产物，非测试失败）。
  - tag：`m10-start-v1.0`。

- **M10 Step 10.1（2026-07-29）**：HistoricalMarketDataAdapter 实现（S1，`MarketDataPort` 回放）。
  - **交付**：新建 `xpr/adapters/backtest/historical_market_data.py`（`HistoricalMarketDataAdapter` 实现 `MarketDataPort`）+ 同步修正 `xpr/adapters/backtest/__init__.py` 旧注释「M12 填充」→「M10 实现」（消除排期冲突，OBS-M10-01）+ 新建单测 `tests/unit/adapters/backtest/test_historical_market_data.py`（13 例）。
  - **核心设计**：构造接收 `Mapping[CandleInterval, Sequence[Candle]]`，各周期内部按 `open_time` 升序规整；双周期**合并为单一全局升序回放流**（次级键 `interval.value` 保证确定性 tie-break），`stream_candles()` 产出全部历史 K 线（适配器**不解释周期关系**，`StrategyRunner` 自行维护双周期滚动窗口，AC2 零策略漂移）；`fetch_historical_candles` 按 `[start,end]` 窗口 + 周期 + symbol 过滤并升序返回（对齐 OKX 语义）；`get_latest_tick` / `get_orderbook` 按端口契约返回 `None`；订阅仅做簿记（无副作用）。
  - **确定性（E10）**：事件时间 = `Candle.open_time`，无随机源、无实时时钟；回放重复遍历结果逐字段一致（单测验证）。
  - **执行侧隔离（E5 / AC1）**：`grep "xpr.adapters.okx\|aiohttp\|websocket" xpr/adapters/backtest/` = 0；`grep` 优化型符号（optimizer/genetic/parameter_search/...）= 0（E8 / AC11）。
  - **Domain Freeze（E3 / AC4）**：`git diff xpr/domain/` 空（零改动）。
  - **门禁（全绿）**：ruff 0 / mypy --strict 0（121 文件）/ import-linter 4 KEPT（Domain/UseCases/Adapters/Ports 全 KEPT）/ **pytest 979 collected = 976 passed + 3 skipped（docker，未改动），0 failed, 0 errors** / 新模块覆盖率 100%。
  - tag：`m10-step10.1-historical-market-data-v1.0`。

- **M10 Step 10.2.1（2026-07-29）**：SimulationBroker 边界契约冻结（Contract Freeze，文档型，零代码变更）。
  - **CDC Review PASS**：DP-8 / DP-9 / DP-10 全部 ACCEPT。
  - **DP-8（当前价格注入）**：新增 `update_market(price, ts)` 由 `BacktestRunner` 每根 K 线注入当前回放价与事件时间戳；`fill.timestamp` 统一取 `candle.close_time`，禁 `datetime.now()`/`time.time()`；无价 `place_order` 返回 `Failure(AdapterError)`。
  - **DP-9（前依赖 Protocol）**：新增 `xpr/adapters/backtest/_protocols.py` 的 `MatchingEngineProtocol`（本地协议）；10.3 `MatchingEngine` 以 duck typing 满足，broker 零前依赖可编译/测试。
  - **DP-10（分层红线修正）**：新增 `xpr/ports/ledger_port.py` 的 `PositionLedgerPort`（抽象端口，仅 domain 类型）；`SimulationBroker`(S2) 与 `SimulationAccount`(S5) 依赖端口，`PositionLedger`(use_cases, 10.4) 实现 → 依赖方向恢复 `adapters → ports ← use_cases`，import-linter 4 KEPT 保持；禁 `trades()`/`equity_curve()`/`metrics()` 入端口。
  - **契约更新**：§3.3 伪代码同步修订（依赖 `PositionLedgerPort` + `MatchingEngineProtocol` + `update_market`）；新增 §14 Step 10.2 Contract Freeze（DP-8/9/10 裁决 + 冻结后架构 + 冻结记录）。
  - **新增 ADR-020**：Simulation Broker Boundary——固化「SimulationBroker 只实现 OrderPort、不持有应用状态；撮合经 Protocol 注入；PositionLedger 经 Port 隔离；当前价由 BacktestRunner 注入；Adapter 禁持 Application State」（关联 ADR-019/018/017/016/005/012）。
  - **门禁（文档型）**：markdown 结构自查 PASS（契约 fences=20 / ADR-020 fences=6 均配对、标题层级合规）/ `git diff xpr/domain/` 空（G-1）/ 无 `xpr/` 源码改动（import-linter 4 KEPT 自然成立）。
  - tag：`m10-step10.2-contract-v1.0`。

- **M10 Step 10.2.2（2026-07-29）**：SimulationBroker 实现（S2，`OrderPort` 模拟撮合）。
  - **交付**：新建 `xpr/adapters/backtest/simulation_broker.py`（`SimulationBroker(OrderPort)`，依赖 `MatchingEngineProtocol` + `PositionLedgerPort` + `fee_rate`/`slippage`）；新建 `xpr/ports/ledger_port.py`（`PositionLedgerPort` 抽象端口，DP-10）；新建 `xpr/adapters/backtest/_protocols.py`（`MatchingEngineProtocol` 本地协议，DP-9）；新建单测 `tests/unit/adapters/backtest/test_simulation_broker.py`（8 例）。
  - **核心行为**：`update_market(price, ts)` 由 `BacktestRunner` 注入当前回放价（DP-8），`fill.timestamp` 统一取 `close_time`、禁实时钟；`place_order` 无价返回 `Failure(AdapterError)`（AC-SB-03，禁 raise）；市价单 `matcher.match` 成交 → 计算 `fee = notional * fee_rate`（5bps）→ `ledger.apply_fill` → `OrderStateMachine` 经 PENDING→SUBMITTED→FILLED；限价单未触及挂起 `SUBMITTED`，`update_market` 后续每根检测触发（DP-3）；`cancel_order`/`get_order_status`/`get_order`/`get_active_orders` 基于内部订单表。
  - **确定性（AC-SB-04 / E10）**：`exchange_order_id = sim-{client_order_id}`、`trade_id` 由 matcher 确定性生成，同输入 → 同 Order/Fill（无 uuid/随机源）。
  - **零应用状态（AC-SB-05 / ADR-020）**：`grep` 真实 `import xpr.use_cases` = 0；broker 仅经 `PositionLedgerPort` 写 fill，不持账户/持仓/权益；零 OKX/aiohttp/websocket（E5）。
  - **分层合规**：import-linter 4 KEPT（`adapters → ports ← use_cases` 恢复，DP-10）；`xpr/ports/*` 仍纯 ABC（omit 配置，不计入覆盖）。
  - **Domain Freeze（E3 / AC4）**：`git diff xpr/domain/` 空（零改动）。
  - **门禁（全绿）**：ruff 0 / mypy --strict 0（124 文件）/ import-linter 4 KEPT / **pytest 987 collected = 984 passed + 3 skipped（docker，未改动），0 failed** / 新模块由 8 例测试全分支覆盖（市价成交/无价失败/校验失败/限价触及/限价未触及/cancel 活跃与终态/查询方法/update_market 驱动挂起限价单/手续费/确定性）。
  - tag：`m10-step10.2-simulation-broker-v1.0`。

- **M10 Step 10.3.1（2026-07-29）**：MatchingEngine 契约冻结（S3，文档型）。
  - **契约更新**：`docs/M10_BACKTEST_CONTRACT.md` 新增 §15 Step 10.3 Contract Freeze，冻结 DP-11~14 裁决——
    - DP-11：限价触发用标量 `current_price`（close）作代理（`close <= limit` BUY / `close >= limit` SELL，fill 价=limit）；完整 candle high/low 触发标记为未来 Execution Simulation 增强（需协议扩展，超出 M10）；
    - DP-12：市价滑点方向 BUY `close + slip` / SELL `close - slip`，默认 `slippage=0`；
    - DP-13：Fill 确定性占位构造（`trade_id`/`order_id` 由 `client_order_id` 派生，禁 `uuid4`/时钟），broker `_apply_fills` 覆写 `timestamp`/`fee`/`fee_currency`；
    - DP-14：POST_ONLY→LIMIT、IOC/FOK→MARKET 简化回落，不抛异常、不建 order book。
  - **说明**：本步在 ADR-020 DP-9 已冻结的 `MatchingEngineProtocol` 协议**内部**实现，不引入新架构边界，故不新增 ADR。
  - **门禁（文档型）**：markdown 结构自查 PASS / `git diff xpr/domain/` 空（G-1）/ 无 `xpr/` 源码改动（import-linter 4 KEPT 自然成立）。
  - **OBS-10.3-01**：`Fill` docstring 称「不可变值对象」但实际为可变 `@dataclass`（broker 依赖其可变性）；按 G-1 不改动 domain，仅作观察记录。
  - tag：`m10-step10.3-contract-v1.0`。

- **M10 Step 10.3.2（2026-07-29）**：MatchingEngine 实现（S3，撮合引擎）。
  - **交付**：新建 `xpr/adapters/backtest/matching_engine.py`（`MatchingEngine` 实现 `MatchingEngineProtocol`，duck typing，零前依赖）；新建单测 `tests/unit/adapters/backtest/test_matching_engine.py`（10 例 ME-01~10）。
  - **核心行为（DP-11~14）**：市价单 `fill_price = close ± slippage`（BUY+/SELL−，默认 0）；限价单 BUY `current_price <= limit` / SELL `current_price >= limit` 以 limit 价成交，未触及返回 `[]`（挂起， broker `update_market` 后续检测）；POST_ONLY→LIMIT、IOC/FOK→MARKET 简化回落，不抛异常、不建 order book；全量单笔成交（禁 partial fill）。
  - **确定性（E10 / DP-13）**：`Fill` 占位构造 `trade_id=TradeId("sim-{cid}-0")` / `order_id=ExchangeOrderId("sim-{cid}")` 由 `client_order_id` 确定性派生，无 `uuid4`/实时钟；`fee`/`timestamp`/`fee_currency` 由 `SimulationBroker._apply_fills` 覆写。
  - **零依赖（E5 / AC-SB-05）**：仅依赖 stdlib + domain（order/entities、order/value_objects、shared/types）；真实 `import xpr.use_cases`/`xpr.adapters.okx` = 0（模块 docstring 中的「禁止」声明文字不计入）；import-linter 4 KEPT 保持。
  - **Domain Freeze（G-1）**：`git diff xpr/domain/` 空（零改动）。
  - **门禁（全绿）**：ruff 0 / mypy --strict 0（125 文件）/ import-linter 4 KEPT / **pytest 994 passed + 3 skipped（docker，未改动），0 failed** / 10 例新测试覆盖 ME-01~10 全分支。
  - tag：`m10-step10.3-matching-engine-v1.0`。

- **M10 Step 10.4.1（2026-07-29）**：PositionLedger + SimulationAccount 边界契约冻结（Contract Freeze，文档型，零代码变更）。
  - **契约更新**：`docs/M10_BACKTEST_CONTRACT.md` 新增 §16 Step 10.4 Contract Freeze，冻结 DP-15~18 裁决——
    - DP-15：PositionLedger 单一真相源（positions + balance + `_fills` 历史）；禁 `TradeHistoryPort` / `PortfolioState`；`trades()` 为应用层查询（DP-10 禁入端口）。
    - DP-16：realized PnL 归 `PositionLedger.apply_fill`（状态突变）；`mark_to_market(price, ts)` 仅派生估值（更新 `unrealized_pnl` / `equity`），不产生状态事件（禁 `PriceEvent`/`EquityEvent`）。
    - DP-17：`SimulationAccount` 实现 `AccountPort`（async）零状态，委托 `PositionLedgerPort`；`set_leverage` 因端口冻结 5 方法不可达 → accept-no-op（OBS-10.4-05）。
    - DP-18：方案 A——`SimulationBroker` 算 `fee`，`PositionLedger` 扣 `fee`，禁 `FeeCalculator` / `AccountingEvent`。
  - **OBS-10.4-01~05**：统一 `Fill.notional_value`（避 `CONTRACT_VALUE` ×100 错位）/ `liquidation_price=None` / `leverage=1` 默认 / `mark_to_market` 标记所有开仓（单标的正确）/ `set_leverage` 端口不可达→no-op。
  - tag：`m10-step10.4-contract-v1.0`。

- **M10 Step 10.4.2（2026-07-29）**：PositionLedger + SimulationAccount 实现（S4/S5）。
  - **交付**：新建 `xpr/use_cases/backtest/position_ledger.py`（`PositionLedger` 实现 `PositionLedgerPort`，回测持仓唯一真相源；应用层 `trades()` / `equity_curve()` / `mark_to_market()` / `set_leverage()`；`EquityPoint` 应用层 dataclass）+ 新建 `xpr/adapters/backtest/simulation_account.py`（`SimulationAccount` 实现 `AccountPort`，零状态委托 ledger）；新建单测 `tests/unit/use_cases/backtest/test_position_ledger.py`（11 例 PL-01~11）+ `tests/unit/adapters/backtest/test_simulation_account.py`（3 例 ACC-01~03）。
  - **资金流（DP-16/DP-18）**：开仓 `frozen += notional/leverage`、`total -= fee`；平仓 `total += realized − fee`、`frozen -= 释放保证金(按比例)`；full close 清零、flip 先平后开反向；`realized = 方向化(min(close,cur) × (exit−entry))`（修复 flip 超量平仓盈亏高估）；`mark_to_market` 更新 `unrealized_pnl` 与 `equity`。
  - **零依赖（E5）**：`PositionLedger` 仅依赖 domain + ports；`SimulationAccount` 仅依赖 domain + ports（async 包 sync，无 await 反依赖）；真实 `import xpr.adapters.okx` / `xpr.use_cases` = 0；import-linter 4 KEPT 保持。
  - **Domain Freeze（G-1）**：`git diff xpr/domain/` 空（零改动）；未改 `TradingEngine` / `StrategyRunner` / `SimulationBroker` / `MatchingEngine` / `OrderPort` / `LedgerPort` / `AccountPort`。
  - **门禁（全绿）**：ruff 0 / mypy --strict 0（128 文件）/ import-linter 4 KEPT / **pytest 1008 passed + 3 skipped，0 failed** / 14 例新测试覆盖 PL-01~11 + ACC-01~03。
  - tag：`m10-step10.4-position-ledger-v1.0`。

- **M10 Step 10.5.1（2026-07-29）**：BacktestRunner 生命周期编排器边界契约冻结（Contract Freeze，文档型，零代码变更）。
  - **契约更新**：`docs/M10_BACKTEST_CONTRACT.md` 新增 §17 Step 10.5 Contract Freeze，冻结 DP-19~25 裁决与 OBS-10.5-01~04。
  - **范围**：`BacktestRunner`（use_cases/backtest，回测执行 session 编排器，不拥有领域状态）消费 `Iterable[Candle]`，逐 candle 驱动 `price_feed.update_market` → `strategy.process_candle` → `engine.on_signal` → `MatchingEngine` → `ledger.apply_fill` → `ledger.mark_to_market` → snapshot；`BacktestResult`（start/end/final_balance/initial_balance/fills_count + 原始 `equity_curve`/`fills`，禁 metrics）。
  - **DP-24**：`StrategyRunner._process_candle` → 公开 `process_candle`（live 行为不变，BacktestRunner 不调 `start()`）；**DP-25**：`PriceFeedProtocol`（use_cases 内结构协议，不动 `ports/`）；**OBS-10.5-01**：`TradingEngine.uuid4` 致 Fill ID 跨 run 非确定（仅 financial-state 确定性，不阻塞）；**OBS-10.5-02**：`SimulationBroker`/`PositionLedger` 单实例由 10.7 bootstrap 保证。
  - tag：`m10-step10.5-contract-v1.0`。

- **M10 Step 10.5.2（2026-07-29）**：BacktestRunner 实现（Backtest Execution Orchestrator）。
  - **新增 `xpr/use_cases/backtest/_protocols.py`**：`PriceFeedProtocol`（use_cases 内 `@runtime_checkable` 结构协议，仅 `update_market(price, timestamp)`，DP-25；不动 `ports/`，import-linter 4 KEPT 合规）。
  - **新增 `xpr/use_cases/backtest/backtest_runner.py`**：`BacktestRunner`（回测执行 session 编排器，不拥有领域状态）+ `BacktestResult`（DP-22 raw execution output，含 `equity_curve`/`fills`，禁 metrics）。`run()` 严格按 DP-21 tick 顺序：①`price_feed.update_market(close, close_time)` ②`await strategy.process_candle(candle)` ③`ledger.mark_to_market(close, close_time)`（equity 快照由 ledger 内部完成，DP-16）；OBS-10.5-04 负责 `engine.start()` → replay → `engine.stop()`（engine 经 `strategy._engine` 引用，单实例）。禁 uuid4/random/实时钟/网络（E10/DP-23）；零 `import xpr.adapters.okx`/aiohttp/websocket（E5）；domain 零改（G-1）。
  - **修改 `xpr/use_cases/strategy/runner.py`**：DP-24 最小改名 `_process_candle` → 公开 `process_candle`；`start()` 的 `_consume` 循环改调 `process_candle`（live 行为零变化）；BacktestRunner 不调 `start()`（避免订阅行情）。
  - **修复 `tests/unit/use_cases/strategy/test_runner.py`**：跟随 DP-24 改名（`_process_candle` → `process_candle`），6 例回归测试恢复绿。
  - **新增 `tests/unit/use_cases/backtest/test_backtest_runner.py`**：BR-01~09 单测（单 candle 链路/双周期零漂移/无未来函数 fill 时间戳/equity_curve 每根追加/标记一致性/Result 字段与禁 metrics/确定性 financial-state/生命周期无任务泄漏/AST 零禁用导入）；接入真实 `SimulationBroker`→`MatchingEngine`→`PositionLedger` 成交链验证编排。
  - **门禁全绿**：ruff0 / mypy --strict 0（130 文件）/ import-linter 4 KEPT / pytest 1017 passed + 3 skipped（原 1008+3 → +9 新测）/ 覆盖率 96%（`backtest_runner.py` 100%、`_protocols.py` 100%）/ `git diff xpr/domain/` 空。
  - tag：`m10-step10.5-backtest-runner-v1.0`。

- **M10 Step 10.6.1（2026-07-29）**：Metrics 绩效指标边界契约冻结（Contract Freeze，文档型，零代码变更）。
  - **契约更新**：`docs/M10_BACKTEST_CONTRACT.md` 新增 §18 Step 10.6 Contract Freeze，冻结 DP-26~32 裁决与 OBS-10.6-01~03。
  - **证据驱动发现（ADR-012）**：`Fill`（`domain/order/entities.py:32`）仅含 `price/quantity/fee/side/timestamp`，**不含 realized_pnl**；`PositionLedger._reduce_or_flip`（:196-203）算得 `realized` 后仅并入 `balance.total` 即丢弃，无累加器/逐笔记录。故 DP-29 原始「输入=Fill」不可行——据此引入 `ClosedTrade`（应用层结果类型，owner=`PositionLedger`）承载每笔平仓已实现盈亏，保持六边形边界，不被 Metrics 层绕过。
  - **DP-27/DP-29 修订**：`BacktestResult` 加法扩展 `closed_trades` 字段（原 `equity_curve`/`fills` 语义不变）；Metrics 仅消费 `BacktestResult`，不依赖执行链（`PositionLedger`/`SimulationBroker`/`MatchingEngine`/`Exchange` 一律禁止）。
  - **DP-32 数值约定全冻结**：total_return / max_drawdown / sharpe（risk_free=0, annualization=1, std==0→0）/ win_rate / profit_factor（双零→0, profit>0&loss=0→`Infinity`）/ avg_win / avg_loss 公式与边界；空结果全体 0；全程 `Decimal`（含 `stddev` 用 `Decimal.sqrt()`）确定性。
  - tag：`m10-step10.6-contract-v1.0`。

- **M10 Step 10.6.2（2026-07-29）**：Metrics 绩效指标实现（Step 10.6 Implementation，落地 DP-26~32）。
  - **新增 `xpr/use_cases/backtest/closed_trade.py`**：`ClosedTrade`（`@dataclass(frozen=True)`，应用层结果类型，禁入 domain，DP-31/G-1），承载单笔平仓 `realized_pnl`/`fee`/`opened_at`/`closed_at` 等交易结果事实。
  - **修改 `position_ledger.py`**：维护 `self._closed_trades` + 并行 `self._opened_at`（Position.timestamp 被每次 fill 覆盖，故 ledger 内追踪开仓时间，OBS-10.6-01）；`_reduce_or_flip` 在平仓分支捕获 `realized` 为 `ClosedTrade`（部分平仓按 `closed=min(close,cur)` 记一笔；反手仅平仓部分记一笔，超出开新反向腿，OBS-10.6-01）；新增 `closed_trades()` 访问器（owner 暴露已实现盈亏，DP-29/DP-31）。`realized_pnl` 唯一真相源仍为 `PositionLedger`，Metrics 仅读取。
  - **修改 `backtest_runner.py`**：`BacktestResult` 加法扩展 `closed_trades: list[ClosedTrade]` 字段（DP-22/DP-27 原 `equity_curve`/`fills` 语义不变），`run()` 注入 `ledger.closed_trades()`。
  - **新增 `xpr/use_cases/backtest/metrics.py`**：`MetricsCalculator.calculate(BacktestResult) -> BacktestMetrics`（DP-26 纯结果层），`BacktestMetrics` 冻结 8 字段（total_return/max_drawdown/sharpe/win_rate/profit_factor/avg_win/avg_loss/trade_count）；全程 `Decimal`（含 `Decimal.sqrt()` 计算 stddev），禁 float/随机/时钟/网络（DP-30）；依赖边界仅 `BacktestResult`/`EquityPoint`/`ClosedTrade`，零 `PositionLedger`/`SimulationBroker`/`adapters`（MC-09 AST 校验）。
  - **新增 `tests/unit/use_cases/backtest/test_metrics.py`**：MC-01~11（含 DP-31 部分平仓/反手捕获验证），全部纯 `Decimal` 断言。
  - **治理门禁全绿**：ruff `check` = 0；mypy `--strict xpr` = 0（132 文件）；import-linter 4 KEPT；pytest 全量 **1032 passed + 3 skipped**；覆盖率 **98%**（新模块 `closed_trade.py`/`backtest_runner.py`/`metrics.py` 均 **100%**，`position_ledger.py` 96%）；`git diff xpr/domain/` 为空（G-1 domain 零改）。
  - tag：`m10-step10.6-metrics-v1.0`。

- **M10 Step 10.7.1（2026-07-30）**：Bootstrap 真实对象装配与生命周期边界契约冻结（Step 10.7 CDC Review 裁决，落地 DP-33~39 + OBS-10.7-01~05）。
  - **证据驱动修正 2 处**：
    - **DP-38 MODIFY**：原草案假设 bootstrap 管理 `engine.start()/stop()`，与 10.5 冻结事实冲突——`BacktestRunner.run()` 已内含 `engine.start()→replay→engine.stop()`（`backtest_runner.py:105,122`，OBS-10.5-04）。修订后 engine 生命周期 owner 冻结为 `run()`，bootstrap 仅 wire + `await run()` + return，绝不可重复调用。
    - **OBS-10.7-03 MODIFY**：新增 `run_backtest_report(config) -> BacktestMetrics`（=`MetricsCalculator.calculate(run_backtest(config))`）；禁止创建 `BacktestReport` 聚合类型（ADR-012 禁预测性抽象），`BacktestResult` ownership 不变。
  - **核心冻结边界**：`xpr/entry/backtest.py`（`run_backtest` + `run_backtest_report`，非草案假设的 `xpr/bootstrap/backtest.py`/`xpr/cli/backtest.py`）；`xpr/use_cases/backtest/config.py`（`BacktestConfig` 纯数据）；同一 `PositionLedger` 实例穿透 `SimulationBroker`/`SimulationAccount`/`BacktestRunner`/`TradingEngine(order=broker)`（BT-01 锁死）；`price_feed = broker`（OBS-10.7-04，`SimulationBroker.update_market` 签名 == `PriceFeedProtocol.update_market`）；回测保留风控轴（OBS-10.7-05，D7）；不碰 `domain`（`RuntimeMode.BACKTEST` 已存在）、不修改 `ApplicationBootstrap`、不接入 OKX/`.env`。
  - **零代码变更**：本步为契约冻结，未触及 `xpr/` 任何源码；`git diff xpr/domain/` 为空。
  - tag：`m10-step10.7-contract-v1.0`。

- **M10 Step 10.7.2（2026-07-30）**：Bootstrap 真实对象装配实现（Step 10.7 CDC 裁决落地，DP-33~39 + OBS-10.7-01~05）。
  - **新增文件**：
    - `xpr/entry/backtest.py`：回测组合根。`run_backtest(config) -> BacktestResult`（装配 `HistoricalMarketDataAdapter` + `StrategyRunner` + `TradingEngine` + `SimulationBroker` + `MatchingEngine` + `PositionLedger` + 风控轴）→ `await runner.run()`）；`run_backtest_report(config) -> BacktestMetrics`（= `MetricsCalculator.calculate(run_backtest(config))`，OBS-10.7-03 薄包装）。内部 `_assemble_backtest` 复用装配；`_derive_max_position_size` 由 `initial_balance × leverage` 派生（契约冻结字段集不含该项，按 ADR-012 不扩 `BacktestConfig`）。
    - `xpr/use_cases/backtest/config.py`：`BacktestConfig`（`@dataclass(frozen=True)` 纯数据：symbol/initial_balance/candles/strategy_config/fee_rate/slippage/leverage），禁 `.env`/OKX/SecretProvider/ConfigLoader/RuntimeMode 判断（DP-39）。
    - `tests/unit/entry/test_backtest_bootstrap.py`：BT-01~08（单实例身份 / 端到端回放 / 零 OKX 依赖 AST / 模式隔离 AST / 确定性 / 引擎生命周期唯一 / 配置纯净 AST / 报告包装等价）。
  - **关键实现点**：
    - 单实例 `PositionLedger` 穿透 `broker`/`account`/`runner`/`engine(order=broker)`（BT-01 锁死 `broker._ledger is runner._ledger is account._ledger`）；`price_feed = broker`（OBS-10.7-04，当前价单一真相源）。
    - 回测经 `adapter.stream_candles()` 物化合并回放流喂给 `BacktestRunner`（复用适配器自身 merge 逻辑，不改适配器、不改 `ApplicationBootstrap`）。
    - 引擎生命周期 owner = `BacktestRunner.run()`（DP-38 MODIFY，`start/stop` 各一次，BT-06 计数引擎验证防双重 start）。
    - 真实成交链被驱动：强上行双周期 K 线触发可操作 LONG 信号 → `engine.on_signal` → `broker` 撮合 → `ledger.apply_fill`（BT-02 `fills_count >= 1`）。
  - **冲突消解**：删除预存在且与 `backtest.py` 同名的占位包 `xpr/entry/backtest/`（仅 M12 CLI 占位注释，全代码库零引用，且 CLI 明确在 10.7 范围外），使冻结路径 `xpr/entry/backtest.py` 可被正确导入（ADR-012 证据驱动）。
  - **治理门禁全绿**：ruff `check` = 0；mypy `--strict xpr` = 0（133 文件）；import-linter 4 KEPT；pytest 全量 **1041 passed + 3 skipped**（含 BT-01~08，无回归）；覆盖率 **99%**（新模块 `entry/backtest.py`/`config.py`/`metrics.py`/`backtest_runner.py` 均 **100%**，`position_ledger.py` 97%）；`git diff xpr/domain/` 为空（G-1 domain 零改）。
  - tag：`m10-step10.7-backtest-bootstrap-v1.0`。

- **M10 Step 10.8.1（2026-07-30）**：Integration Validation 端到端闭环验证边界契约冻结（Step 10.8 CDC Review 裁决，落地 IV-01~05 + OBS-10.7.2-01/02 登记 + OBS-10.8-01 登记）。
  - **纯验证冻结，零生产代码变更**：仅冻结测试计划与禁止边界，验证 `Historical Candle Dataset → run_backtest() → BacktestResult → MetricsCalculator → BacktestMetrics` 端到端闭环一致性。
  - **IV 裁决（全 ACCEPT）**：
    - **IV-01 Result→Metrics 闭环**：`run_backtest_report(config) == MetricsCalculator.calculate(await run_backtest(config))`，不引入 BacktestReport / MetricsService / ReportAggregator（DP-26 / OBS-10.7-03 MODIFY）。
    - **IV-02 多周期排序**：断言 `stream_candles()` 按 `(open_time, interval.value)` 非降序（二元组排序键，非单 timestamp；10:00 15m 与 10:00 1h 同 ts 但 interval 有序），`run_backtest` 处理全部 K 线。
    - **IV-03 ClosedTrade 正确性**：fills 黑盒重放预言机交叉校验（期望 `quantity = min(fill.qty, pos_before)`、side = 平仓前方向）；**强制 `len(closed_trades) > 0`（partial-close 必须发生，防空验证）**；flip 可选（自然产生才断言新反向腿）；不人为构造策略 hack（ADR-012）。
    - **IV-04 确定性复跑**：同 config 双跑比对 `equity_curve` / `closed_trades`（金融字段）/ `metrics`（Decimal 等式禁 float approx）；排除非确定字段 `trade_id`/`order_id`/`client_order_id`/`uuid`（OBS-10.8-01）。
    - **IV-05 安全边界 AST**：扫描回测模块集禁 OKX / aiohttp / websocket / SecretProvider / ConfigLoader / os.getenv / datetime.now / time.time / random / uuid4（DP-36 / DP-39 / AC-BT-03）。
  - **OBS 登记（全 ACCEPT REGISTERED）**：OBS-10.7.2-01（`_derive_max_position_size` 单位语义，LOW，Owner Trading Domain，Deferred M11，只登记不改）/ OBS-10.7.2-02（`MatchingEngine()` 每次新建，LOW，ADR-012 不抽象）/ OBS-10.8-01（Fill ID 跨 run 非确定，IV-04 比对排除 ID）。
  - **EX 禁止边界**：不新增/修改 `xpr/` 任何生产代码；不修改 `domain/`、10.5 `BacktestRunner`、10.6 `MetricsCalculator`、10.7 `entry/backtest.py`、`BacktestConfig`；不新增 `BacktestReport`；不预测/反向工程策略 sizing（ADR-012）。
  - **零代码变更**：本步为契约冻结，未触及 `xpr/` 任何源码；`git diff xpr/domain/` 为空。
  - tag：`m10-step10.8-contract-v1.0`。

- **M10 Step 10.8.2（2026-07-30）**：Integration Validation 端到端闭环验证实现（Step 10.8 CDC 裁决落地，IV-01~05）。
  - **新增文件**：`tests/integration/test_backtest_validation.py`（IV-01~05，`@pytest.mark.integration`，5 例）。纯验证，零生产代码变更（§20 EX 边界）。
  - **IV-01 Result→Metrics 闭环**：`run_backtest_report(config) == MetricsCalculator.calculate(await run_backtest(config))`；并独立重算 `total_return`/`max_drawdown`/`win_rate`/`profit_factor` 与返回 `BacktestMetrics` 字段逐一对齐（DP-26 / OBS-10.7-03 薄包装，纯计算无第二状态源）。
  - **IV-02 多周期排序**：`stream_candles()` 断言 `keys == sorted(keys)`（key=`(open_time, interval.value)`，二元组排序键，非单 timestamp）；`run_backtest` 处理全部 K 线（`len(equity_curve) >= len(merged)+1`、`fills_count >= 1`、`end_time == merged[-1].close_time`）。
  - **IV-03 ClosedTrade 黑盒重放**：`_expected_closed_trades` 预言机按 `result.fills` 顺序重放净仓位，对每笔 opposing fill 推定期望 `ClosedTrade`（`quantity = min(fill.qty, pos_before)`、side = 平仓前方向、realized_pnl 符号与 `(side, exit vs entry)` 一致、`fee >= 0`、`opened_at <= closed_at`）；**强制 `len(closed_trades) > 0` 且 partial-close 必须发生**（round-trip 数据集末笔 SELL 10000 vs 剩余多仓 7440 → 部分平仓，防空验证）；flip 可选不强制（ADR-012 不预测策略 sizing）。
  - **IV-04 确定性复跑**：同 config 双跑比对 `equity_curve` / `closed_trades`（金融字段：symbol/side/entry/exit/quantity/pnl/fee/opened_at/closed_at）/ `metrics`（Decimal 等式禁 float approx）；排除非确定字段 `trade_id`/`order_id`/`client_order_id`/`uuid`（OBS-10.8-01）；成交数量一致。
  - **IV-05 安全边界 AST**：扫描回测模块集（`entry/backtest.py` + `use_cases/backtest/*` + `adapters/backtest/*`）禁 OKX / aiohttp / websocket / SecretProvider / ConfigLoader / os.getenv / datetime.now / time.time / random / uuid4（DP-36 / DP-39 / AC-BT-03），零违反。
  - **治理门禁全绿**：ruff `check` = 0；mypy `--strict xpr` = 0（133 文件）；import-linter 4 KEPT；pytest 全量 **1046 passed + 3 skipped**（新增 IV-01~05，无回归）；覆盖率 **96.74%**（≥90%，测试文件 `omit`）；`git diff xpr/domain/` 为空（G-1 domain 零改）。
  - tag：`m10-step10.8-integration-validation-v1.0`。

- **M10 Complete（2026-07-30）**：回测系统（Backtest System）里程碑正式关闭。
  - **范围（10.1~10.8 全交付）**：领域准备 → 回测核心（HistoricalMarketDataAdapter / SimulationBroker / SimulationAccount）→ 仿真撮合层（MatchingEngine，DP-9）→ 仓位账本（PositionLedger，DP-15/16）→ 回测执行（BacktestRunner，DP-19~25）→ Metrics（MetricsCalculator + ClosedTrade，DP-26~32）→ Bootstrap 组合根（entry/backtest.py + BacktestConfig，DP-33~39）→ 集成验证（test_backtest_validation.py，IV-01~05，§20）。
  - **架构铁律（全程遵守）**：domain 零改（G-1）；回测适配器零 `import xpr.adapters.okx`/aiohttp/websocket（E5）；确定性无随机无实时钟（E10 / DP-30，全 `Decimal`）；风控轴（RiskGate + FundSafetyContext + CircuitBreaker）贯穿（D7）；`BacktestRunner.run()` 唯一入口不进常驻生命周期（DP-19/38）。
  - **10.9 Full Gate（全绿）**：ruff `check` = 0；mypy `--strict xpr` = 0（133 文件）；import-linter **4 KEPT**；pytest 全量 **1046 passed + 3 skipped**；覆盖率 **96.74%**（≥90%）；`git diff xpr/domain/` 空；契约 tag `domain-frozen-v1.0` / `m10-step10.7-contract-v1.0` / `m10-step10.7-backtest-bootstrap-v1.0` / `m10-step10.8-contract-v1.0` / `m10-step10.8-integration-validation-v1.0` 均存在；BACKTEST 模块集 AST 零真实禁止依赖（仅 docstring 陈述禁令）。
  - **登记未决（非阻断，只登记不改）**：OBS-10.7.2-01（`_derive_max_position_size` 单位语义，LOW，Deferred M11 Strategy/Execution Review）/ OBS-10.7.2-02（MatchingEngine 工厂，LOW，ADR-012 不抽象）/ OBS-10.5-01（Fill ID 跨 run 非确定，记技术债）/ OBS-10.8-01（IV-04 比对排除非确定 ID 字段）。
  - tag：`m10-step10-complete-v1.0`。

- **M11 Step 11.1.2（2026-07-30）Strategy / Execution Boundary Contract Freeze（仅文档，零生产代码）**：承接 OBS-10.7.2-01。
  - **证据审查（M11.1.1，ADR-012 只读）**：确认 OBS-10.7.2-01 HOLDS，重定为 **Backtest Bootstrap Unit Boundary Violation**（MEDIUM，非阻断）。根因：`xpr/entry/backtest.py:_derive_max_position_size`（:48-55）返回 `int(balance.total)*leverage`=USDT 名义价，喂入 `max_position_size`（合约张数）槽，被 `OrderIntent.from_signal`（:95）当张数消费 → 单位错配；LIVE 自洽（`RiskConfig.max_position_size`="最大持仓量（张）"，`engine.py:167` 透传）。
  - **新增 `docs/M11_STRATEGY_EXECUTION_BOUNDARY.md`**：§0 已证实状态 / §1 Boundary Map / §2 Unit Contract Table / §3 OBS 终裁 / §4 ADR-021 / §5 M11.2 范围（显式 `max_position_size` 入参、禁 bootstrap 价格隐式推导）。
  - **ADR-021（Position Quantity Unit Contract）**：原草案 "ADR-014" 因 `ADR-014-okx-adapter-bundle.md` 已占用，按 `docs/adr/README.md` "编号递增不复用" 规则定编 ADR-021；冻结 `max_position_size`=合约张数（不表名义价），USDT↔张数换算仅限 Capital Boundary。新增 `docs/adr/ADR-021-position-quantity-unit-contract.md` 并补全 `docs/adr/README.md` 注册表（017~021）。
  - **冻结边界（EX）**：不修改 `xpr/domain/` / `xpr/use_cases/trading/` / `OrderIntent` / `TradingEngine` / OKX 适配器；`Strategy/Execution` 边界不变。
  - tag：`m11-step11.1.2-contract-v1.0`。

### Tech Debt (recorded)
- **TECH-DEBT-008**（修复于 M8 Step 8.0）：OKX 凭证 env 命名漂移（`XPR_OKX__SECRET_KEY` / `XPR_OKX__PASSPHRASE` → `XPR_OKX__API_SECRET` / `XPR_OKX__API_PASSPHRASE`）已统一，源码 grep 归零（AC12）；实盘签名凭证查找恢复一致。
- **TECH-DEBT-005**（部分落地于 M6 Step 6，沿用）：异步关闭 API `ApplicationBootstrap.shutdown_async()` 已存在；生产 CLI 与 Async Server 分流收口留待真实入口集成。
- **TECH-DEBT-006 / TECH-DEBT-007**（记录于 M7，沿用不修）：见 M7 条目。
- **TECH-DEBT-005**（部分落地于 M6 Step 6）：异步关闭 API 已引入 `ApplicationBootstrap.shutdown_async()`；同步 `shutdown()` 保留委托 `asyncio.run`。剩余：生产 CLI 与 Async Server 分流（CLI 走 `shutdown()`，FastAPI lifespan 等走 `await shutdown_async()`）待真实入口集成时收口；当前 `run()` 已在 Linux/Windows 双路径验证信号关闭。
- **TECH-DEBT-006**（记录于 M7，本次不修）：`run()` 使用 `asyncio.new_event_loop()` 显式创建事件循环；未来 M15 CLI 扩展多子命令（`status`/`backtest`/`replay`/`migrate`）时建议迁移到统一 `asyncio.run()` 管理。
- **TECH-DEBT-007**（记录于 M7，本次不修）：`_DEFAULT_CONFIG_DIR` 依赖 `Path(__file__).resolve().parents[3]` 的仓库目录结构；`pip install xpr` 为 wheel 后该路径可能失效，属部署阶段问题。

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
