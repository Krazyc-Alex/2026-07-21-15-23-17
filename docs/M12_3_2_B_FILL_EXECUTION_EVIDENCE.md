# M12.3.2-B Fill Execution Flow — 只读证据收集（Evidence Review）

- 状态：**READ-ONLY Evidence**（不修改任何代码）
- 日期：2026-08-12
- 关联：ADR-023（Private Execution Event Boundary，2026-08-08）、`docs/M12_3_2_ORDER_LIFECYCLE_BOUNDARY.md`（M12.3.2-A Contract Freeze，`7e9d6cf`）、`docs/M12_3_2_ORDER_LIFECYCLE_EVIDENCE.md`（M12.3.2 六维证据）
- 基线：M12.3.2-A Implementation `57a0482` / tag `m12-step12.3.2a-order-lifecycle-implementation-v1.0`（**CLOSED**）
- 下一步：本证据 → **Design Review（用户裁决）** → **B Contract Freeze**（`m12-step12.3.2b-fill-execution-contract-v1.0`）→ Implementation

---

## 0. B 范围与目标（冻结自 ADR-023 Decision 5）

```
OKX private WS fills
        ↓
okx_ws_fill_to_domain()        # adapters/okx/dto.py（A 已落地，禁止改）
        ↓
Fill                            # domain 值对象（冻结，禁止加字段）
        ↓
FillReceived（application event）# 应用层，ADR-023 D-02 冻结字段，禁止扩展 domain OrderFilled
        ↓
PositionTracker.update_from_fill()  # 应用层新增，替换 engine 现有乐观调用
        ↓
TradingEngine 调整成交确认时序       # 删除 place_order 成功即确认成交的乐观路径
```

承接 ADR-023 Decision 5（Phase B 明确："`fills` → `Fill` → `FillReceived` → `PositionTracker`（含新增 `update_from_fill` + 改造 `TradingEngine` 调用时序，替换当前 `on_fill_confirmed` 乐观调用 `engine.py:261,264`）"）。

---

## 1. 约束复诵（用户指令 + ADR-023 Decision 6 IN/EX）

| # | 约束 | 性质 |
|---|------|------|
| C1 | 不得修改 `xpr/domain/**` | IN/EX 红线 |
| C2 | 不得修改 `xpr/use_cases/backtest/**` | IN/EX 红线 |
| C3 | 不扩展 domain `OrderFilled` | ADR-023 D-02 |
| C4 | 不给 `Fill` 增加 `client_order_id` | ADR-023 D-01 |
| C5 | 不修改 `PARTIALLY_FILLED → EXPIRED` 状态机 | ADR-023 D-03 |
| C6 | 不再把 `place_order` 成功直接等同真实成交 | 业务正确性 |
| C7 | `PositionTracker` 必须以真实 `fills` 作为成交确认来源 | 业务正确性 |
| C8 | 冻结契约不足时，先停在 Evidence → Design Review → Contract Freeze | 治理纪律 |

**IN（允许改动）**：`xpr/adapters/okx/**`、`xpr/entry/bootstrap.py`、`xpr/use_cases/trading/events.py`、`xpr/use_cases/trading/**`（限事件消费 seam，禁改 `TradingEngine` 核心逻辑）、`tests/**`。
**EX（禁止改动）**：`xpr/domain/**`、`xpr/use_cases/backtest/**`。

---

## 2. 逐 seam 证据

### Seam 2.1 — `Fill` 实体（domain，冻结）
- `xpr/domain/order/entities.py:32-58`
- 字段：`trade_id: TradeId`、`order_id: ExchangeOrderId`、`symbol: Symbol`、`side: OrderSide`、`price: Price`、`quantity: Quantity`、`fee: Decimal`、`fee_currency: str`、`timestamp: Timestamp`。
- **无 `reduce_only`、无 `client_order_id`**（C1/C4 禁止添加）。
- 结论：`reduce_only` 不能落在 `Fill` 上，只能作为 `FillReceived` 应用事件的独立字段（ADR-023 D-02 已冻结此形态）。

### Seam 2.2 — `OrderFilled` domain 事件（domain，冻结）
- `xpr/domain/order/events.py:48-70`
- 字段含 `client_order_id` / `exchange_order_id` / `fill_price` / `fill_quantity` / `status`。
- C3：禁止扩展。B 使用应用层 `FillReceived`，不触碰本事件。

### Seam 2.3 — `private_ws.on_fill` 回调（adapter，B 可改）
- `xpr/adapters/okx/private_ws.py:100`：`on_fill: Callable[[Fill], None] = _noop`（仅传 `Fill`）。
- `xpr/adapters/okx/private_ws.py:418-438`（`_handle_data`）：`fills` 分支 `for row in rows: self._on_fill(okx_ws_fill_to_domain(row))`。
- 原始 OKX fill `row` 含 `reduceOnly`（及 `clOrdId`），但 `okx_ws_fill_to_domain`（A 冻结，D-01 不消费 `clOrdId`）不产出 `reduce_only`，`Fill` 也无法承载。
- **GAP（OBS-B-1）**：`reduce_only` / `exchange_order_id`（`= fill.order_id`）/ `occurred_at` 需进入 `FillReceived`，但当前回调只给 `Fill`。`reduce_only` 是唯一真正缺失的字段。

### Seam 2.4 — `TradingEngine` 当前成交确认（application，B 核心改造点，C6）
- `xpr/use_cases/trading/engine.py:240-271`：`place_order` 成功（`order = order_result.value`）后**立即**：
  - `:241` `self._position_tracker.on_order_placed(...)`（opening/closing）
  - `:242` `await self._reconcile_position(...)`
  - `:252-259` emit `OrderPlaced`
  - `:261` / `:264` `self._position_tracker.on_fill_confirmed(...)`（opening/closing → open/flat）
  - `:262` / `:266` emit `PositionOpened` / `PositionClosed`
  - `:269` 交易通知
- **这正是约束 C6 要消除的"乐观确认"**：下单成功 ≠ 真实成交。B 须将 `on_fill_confirmed` + `PositionOpened/Closed` 从 `place_order` 路径移除，改由真实 `fills` 驱动。
- `xpr/use_cases/trading/engine.py:357-363`（`_emit_event`）：**异步**（`await self._event_store.append_event(event)`）。故成交确认处理器若需 emit 事件，必须为 `async`。

### Seam 2.5 — `PositionTracker`（application，B 新增 `update_from_fill`）
- `xpr/use_cases/trading/position_tracker.py:57-61`：`on_fill_confirmed(symbol, *, reduce_only)` —— 仅做生命周期跃迁 `opening/closing → open/flat`，**不改投影**（投影来源为 `AccountPort`，C2 真相源）。
- `:63-82`：`reconcile_position` / `reconcile`（来自 `AccountPort` 快照）。
- B 新增 `update_from_fill(fill, *, reduce_only)`：从 `fill.symbol` + `reduce_only` 驱动同一生命周期跃迁（建议内部委派 `on_fill_confirmed`，保持逻辑单点）。**不触碰投影**（C2 保持）。
- 现有 `tests/unit/use_cases/trading/test_position_tracker.py:24,32` 直接调用 `on_fill_confirmed` —— 若 B 保留 `on_fill_confirmed` 并由 `update_from_fill` 委派，这些测试保持有效。

### Seam 2.6 — 应用层事件（application，B 新增 `FillReceived`）
- `xpr/use_cases/trading/events.py`：现有 `OrderPlaced` / `PositionOpened` / `PositionClosed` / … **无 `FillReceived`**。
- ADR-023 D-02 冻结 `FillReceived` 字段：
  ```python
  @dataclass(frozen=True)
  class FillReceived:
      fill: Fill
      reduce_only: bool
      exchange_order_id: ExchangeOrderId
      occurred_at: Timestamp
  ```
- 禁止 `avg_price` / `cumulative_qty` / `client_order_id`。B 仅新增此事件，不扩展 domain。

### Seam 2.7 — 接线 seam：fill 处理器从未注入、private WS 从未连接（entry，B 核心接线）
- `xpr/adapters/okx/factory.py:127-133`：`private_ws = OKXPrivateWebSocketClient(...)` 以**默认 noop 回调**构造（A 阶段占位）。
- `xpr/entry/bootstrap.py:295-298`：`adapters = build_okx_adapters(...)` → `self._okx_private_ws = adapters.private_ws`。
- `xpr/entry/bootstrap.py:311-323`：构造 `TradingEntity` 等并 `engine = TradingEngine(...)`，**但从未把 fill 处理器注入 `private_ws`，也从未调用 `private_ws.connect()` / `subscribe_execution_events()`**。
- 对照 public WS：`xpr/use_cases/strategy/runner.py:66-76`（`StrategyRunner.start()`）经 `self._market.subscribe_candles(...)` 触发 public WS 连接；private WS 无对应触发点。
- **GAP（OBS-B-3 / OBS-B-4）**：
  - 注入点：`factory` 在 `engine` 之前构造，无法注入 engine 处理器；须在 `bootstrap.start()` 中 `engine` 构造后注入（需 `OKXPrivateWebSocketClient` 提供 setter / `set_fill_handler`）。
  - 触发点：须在 `bootstrap.start()` 中于处理器注入后显式 `await self._okx_private_ws.connect()` + `subscribe_execution_events()`（在 `engine.start()` / `strategy_runner.start()` 之前或之后均可，但须在 handler 注入之后）。

### Seam 2.8 — 异步回调张力（OBS-B-2）
- `xpr/adapters/okx/private_ws.py:433`：`self._on_fill(...)` 为**同步直接调用**，无 `await`。
- 但 `engine._emit_event` 为 `async`（Seam 2.4）。若 fill 处理器需 emit `FillReceived` / `PositionOpened/Closed`，不可在同步回调内 `await`。
- 推荐方案：注入的回调为**轻量同步包装器**，内部 `asyncio.create_task(engine._process_fill(fill, reduce_only))`，`_process_fill` 为 `async`。保持 `private_ws` 同步回调契约（不改动 A 冻结的 async 模型）。

### Seam 2.9 — `OrderPort.get_order`（端口，B 不需要）
- `xpr/ports/order_port.py:64-76`：`get_order(exchange_order_id) -> Order | None`，返回的 `Order` 含 `reduce_only`（`entities.py:88`）。
- 若采用"经 `fill.order_id` 反查 `Order` 取 `reduce_only`"（OBS-B-1 备选）需此端口，但会在 fill 热路径引入网络往返。**不推荐**。B 采用回调直传 `reduce_only`（OBS-B-1 主方案），故 `get_order` 不在 B 范围。

---

## 3. Domain 违规风险检查（B 类）

| 风险 | 是否会触碰 domain | 规避 |
|------|-------------------|------|
| B-R1 `Fill` 加 `reduce_only`/`client_order_id` | 否（C1/C4） | `reduce_only` 作为 `FillReceived` 独立字段；`Fill` 与 `okx_ws_fill_to_domain` 均不改 |
| B-R2 扩展 domain `OrderFilled` | 否（C3） | 用应用层 `FillReceived`，禁止扩展 |
| B-R3 改 `PARTIALLY_FILLED→EXPIRED` 状态机 | 否（C5） | B 不涉及状态机；`expired` 已在 A 仅经 DTO 映射 |
| B-R4 改 `xpr/use_cases/backtest/**` | 否（C2） | B 改动限于 adapters/okx + entry + use_cases/trading + tests |
| B-R5 改 `place_order` 端口语义 | 否 | 仅去除 engine 对成功响应的乐观消费，不改端口 |

**结论**：B 全部改动均落在 ADR-023 Decision 6 IN 边界内，**无需触发 ADR 例外 / Domain Exception Review**。

---

## 4. GAP / OBS 清单（提交 Design Review 裁决）

- **OBS-B-1（reduce_only 传输）**：原始 OKX fill 含 `reduceOnly`，但 `Fill` 不可承载（C1/C4）。**主方案**：`private_ws._handle_data` 自原始 `row` 提取 `reduce_only: bool`，将回调签名改为 `Callable[[Fill, bool], None]`（adapter 内完成，不改 domain）。**备选（不推荐）**：经 `OrderPort.get_order(fill.order_id)` 反查 `Order.reduce_only`（热路径网络往返）。→ 需冻结 `on_fill` 签名变更（A 冻结的 `private_ws` API 扩展，须 B Contract 明确）。
- **OBS-B-2（异步处理器）**：`private_ws` 同步调用回调，但 `engine._emit_event` 为 async。→ 注入**同步包装器** `asyncio.create_task(engine._process_fill(...))`；`engine._process_fill` 为 async。冻结于 B Contract。
- **OBS-B-3（回调注入点）**：`factory` 无法注入 engine 处理器。→ 为 `OKXPrivateWebSocketClient` 增 `set_fill_handler(cb)`（或属性 setter），在 `bootstrap.start()` 中 `engine` 构造后调用。冻结 API 新增。
- **OBS-B-4（connect/subscribe 触发）**：private WS 当前无人连接订阅。→ 在 `bootstrap.start()` 处理器注入后、engine/runner start 前，显式 `connect()` + `subscribe_execution_events()`。
- **OBS-B-5（PAPER 无凭证）**：OKX 私有频道需登录；若 PAPER 未配置凭证，`authenticate()` 为 noop，`subscribe_execution_events` 将被服务端拒绝。→ 推荐守卫：仅当 `okx_config.has_credentials()` 时连接订阅 private WS，否则记 warning（fills 流不可用）。与 M12.3.2 证据中 paper 凭证处理一致。
- **OBS-B-6（update_from_fill vs on_fill_confirmed）**：保留 `on_fill_confirmed`（生命周期跃迁单点），新增 `update_from_fill(fill, *, reduce_only)` 委派之；engine `place_order` 路径不再调用 `on_fill_confirmed`（C6）。
- **OBS-B-7（部分成交多重性）**：真实成交可能为部分成交（同订单多笔 fill）。`update_from_fill` 生命周期跃迁（opening→open）幂等；但 `PositionOpened`/`PositionClosed` 与 `FillReceived` 的 emit 频率需定：推荐 `FillReceived` 每笔 fill 均 emit，`PositionOpened/Closed` 仅在生命周期跃迁发生时 emit（避免每笔部分成交重复 emit 持仓事件）。→ 细节待 Design Review 裁定。
- **OBS-B-8（与 reconciliation 交互）**：`engine._reconcile_position`（AccountPort 真相）仍在 per-signal / start 运行；真实 fill 驱动生命周期，投影仍来自 AccountPort（C2 保持），无冲突。仅记录，无需决策。

---

## 5. 测试影响分析（Implementation 门禁前置）

| 测试文件 | 现状 | B 处理 |
|----------|------|--------|
| `tests/unit/use_cases/trading/test_engine.py:290` `test_on_signal_reduce_only_emits_position_closed` | 断言 `place_order` 成功即 emit `PositionClosed` | **必须改写**：`place_order` 成功仅 emit `OrderPlaced`；`PositionClosed` 改由 fill 确认路径 emit |
| `tests/unit/use_cases/trading/test_engine.py:315` `test_on_signal_short_reduce_emits_position_closed` | 同上 | 同上 |
| `tests/unit/use_cases/trading/test_engine.py:199,304` 等 happy-path | 隐含乐观确认 | 同步调整断言时序 |
| `tests/unit/use_cases/trading/test_position_tracker.py:24,32` | 直接调 `on_fill_confirmed` | 保留 `on_fill_confirmed`，新增 `update_from_fill` 委派测试；现有测试保持绿 |
| `tests/unit/adapters/okx/test_private_ws.py` | A 阶段契约隔离测试 | 新增 `on_fill` 新签名 + 真实处理器接入的契约测试（OBS-B-1/2/3） |
| 新增 `tests/unit/use_cases/trading/test_fill_flow.py`（建议） | — | Fill→FillReceived→PositionTracker→engine 时序集成测试（C6/C7 验证） |

---

## 6. 推荐裁决（供 Design Review 参考，非定论）

1. OBS-B-1 采用**主方案**（回调直传 `reduce_only`），冻结 `on_fill` 签名为 `Callable[[Fill, bool], None]`。
2. OBS-B-2 采用**同步包装器 + `create_task`**，冻结 `engine._process_fill` 为 async 私有方法。
3. OBS-B-3 采用 **`set_fill_handler`** 方法；OBS-B-4 在 `bootstrap.start()` 注入后触发 `connect()` + `subscribe_execution_events()`。
4. OBS-B-5 采用**凭证守卫**，无凭证时不连私有 WS（记 warning）。
5. OBS-B-6 保留 `on_fill_confirmed`，新增 `update_from_fill` 委派。
6. OBS-B-7 采用"每笔 fill emit `FillReceived`；持仓事件仅在生命周期跃迁时 emit"。

以上推荐均**不触碰 domain / backtest**，全部落在 ADR-023 Decision 6 IN 边界内。

---

## 7. 下一步

提交 **M12.3.2-B Design Review**：用户就 OBS-B-1~B-7 裁决（采纳推荐 / 提出替代）。裁决后进入 **M12.3.2-B Contract Freeze**（产出 `docs/M12_3_2_B_FILL_EXECUTION_BOUNDARY.md` + 必要时 ADR-024，更新 README 注册表，tag `m12-step12.3.2b-fill-execution-contract-v1.0`），再 Implementation。

**本证据文档为只读产物，未修改任何代码；`git diff xpr/domain/` 与 `xpr/use_cases/backtest/` 维持空。**
