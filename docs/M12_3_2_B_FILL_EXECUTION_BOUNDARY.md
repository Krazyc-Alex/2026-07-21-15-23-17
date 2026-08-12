# M12.3.2-B Fill Execution Flow — Boundary Contract Freeze

> 范围：**仅冻结 M12.3.2-B（Fill Execution Flow）**。  
> 性质：**Contract Freeze（doc-only）**，不修改任何 `xpr/` 生产代码（与 M12.2 / M12.3.2-A 同纪律）。  
> 生成日期：2026-08-13。  
> 上游证据：`docs/M12_3_2_B_FILL_EXECUTION_EVIDENCE.md`（只读取证，B-1~B-7 提交裁决）。  
> 上游裁决：M12.3.2-B Design Review（用户 ACCEPT，2026-08-13）。  
> 统领 ADR：`docs/adr/ADR-023-private-execution-event-boundary.md`（Private Execution Event Boundary）。  
> **本冻结不新增 ADR-024**：B 阶段全部裁决均为 ADR-023 Decision 5（Phase B 明确 `fills→Fill→FillReceived→PositionTracker` + 改造 `TradingEngine` 时序）与 Decision 6（IN/EX 边界）的契约级收紧，无新架构决策，依用户指示"不要为了形式重复 ADR-023"。  
> 目标：为 M12.3.2-B Implementation 提供单一契约真相；C 在各自 Contract Freeze 阶段独立冻结。

---

## §0 Scope（本冻结覆盖什么）

M12.3.2 整体被证据拆为 A / B / C 三阶段（ADR-022 §8、ADR-023 Decision 5）。本冻结**仅冻结 M12.3.2-B** 的边界与契约：

**M12.3.2-B — Fill Execution Flow**
- `private WS fills` → `okx_ws_fill_to_domain`（A 已落地，冻结不改）→ `Fill`（domain，冻结）→ `FillReceived`（应用层事件，本冻结定稿字段）→ `PositionTracker.update_from_fill`（应用层新增）→ `TradingEngine` 成交确认时序改造。
- 核心目标：建立 **`place_order` 成功 ≠ 真实成交** 的 execution lifecycle invariant，消除 engine 当前的乐观成交确认（约束 C6）。

**不在本冻结内（前移交由 C 阶段）**：
- M12.3.2-C：`positions` 频道 → `PositionUpdated` + REST reconciliation + WS event。
- 即：`positions` reconciliation / `PositionUpdated` 继续留在 C（B-INVARIANT-10）。

---

## §1 Domain Freeze（重申，延续 M11 / M12.2 / M12.3.2-A）

下列目录在 M12.3.2 全阶段（含 A/B/C）**保持冻结**，本冻结不得修改：

- `xpr/domain/**`
  - `order/entities.py`（`Fill` 实体，**禁止加 `reduce_only` / `client_order_id`**，D-01 / B-INVARIANT-01）
  - `order/events.py`（`OrderFilled` domain 事件，**禁止扩展字段**，D-02）
  - `order/value_objects.py`（`OrderStatus.EXPIRED` 已存在，仅消费）
  - `order/state_machine.py`（`PARTIALLY_FILLED` 出边**禁止加 `EXPIRED`**，D-03）
- `xpr/use_cases/backtest/**`

门禁延续 G-1（`git diff xpr/domain/` 空）/ B-INVARIANT-09（`use_cases/backtest/**` 空）。

---

## §2 FillReceived Application Event Contract（B 阶段定稿字段）

- 定义位置：`xpr/use_cases/trading/events.py`（应用层，沿用 ADR-017 模式）。
- **禁止**扩展 `xpr/domain/order/events.py` 的 `OrderFilled`（D-02 / B-INVARIANT-01 的延伸）。
- **B 定稿冻结字段**（与 ADR-023 D-02 草案相比做了最小契约收紧，见下注）：

```python
@dataclass(frozen=True)
class FillReceived:
    fill: Fill            # domain Fill：price/quantity/fee/timestamp/side/symbol/trade_id
                          #   fill.order_id 即交易所订单 ID（ExchangeOrderId），等价 ADR-023 草案的 exchange_order_id
    reduce_only: bool     # 来自 OKX raw fill 的 reduceOnly；adapter→application 边界不得丢失（B-INVARIANT-03）
```

- **禁止字段**：`avg_price` / `cumulative_qty` / `client_order_id`（属 OKX adapter / reconciliation metadata，非最小应用契约）。
- **相对 ADR-023 D-02 草案的收紧说明**（不破坏 ADR-023 决策，仅消除冗余）：
  - `exchange_order_id`：删除。因 `Fill.order_id` 本就是 `ExchangeOrderId`（交易所订单 ID），`fill.order_id` 即等价承载，无需重复字段（D-01 已确立 `Fill` 关联经 `ExchangeOrderId`）。
  - `occurred_at`：删除。因 `Fill.timestamp: Timestamp` 已是成交的交易所时间戳（Unix 毫秒），`fill.timestamp` 即等价承载，无需重复字段。
  - 若未来确需"系统接收时刻"等衍生时间，应**新增** `received_at` 字段并走本 Contract 修订，B 阶段不引入。
- 语义边界：这是「外部执行事实进入交易应用层」事件，**不是** domain Order Aggregate 状态变化事件，故为 application event 而非 domain event（D-02）。它是 B 阶段**唯一的应用层成交事实入口**（B-INVARIANT-02 / 用户裁决"FillReceived 应当成为 B 阶段唯一的应用层成交事实入口"）。
- A 阶段（§4）已冻结设计；本冻结定稿字段并由 B Implementation 实际创建。

---

## §3 Fill → FillReceived → PositionTracker 调用边界（冻结）

固定链路（adapter 同步 → 应用异步，最小改动路径）：

```text
OKXPrivateWebSocketClient (adapter)
   │
   │ on_fill(Fill, reduce_only)          # 同步回调（A 已冻结同步契约）
   ▼
injected single handler                  # 由 application/entry 层注入，private_ws 不知 TradingEngine
   │
   │ asyncio.create_task(engine._process_fill(fill, reduce_only))
   ▼
TradingEngine._process_fill(fill, reduce_only)   # [async]
   ├── FillReceived(fill, reduce_only)   # 构造应用层成交事实
   ├── await _emit_event(FillReceived)   # 经 EventStorePort 落地 + NotificationPort 推送
   ├── position_tracker.update_from_fill(fill, reduce_only=reduce_only)  # 驱动持仓生命周期
   └── 仅当实际生命周期跃迁时 emit PositionOpened / PositionClosed
```

冻结要点：
- **adapter → application 单向**：`private_ws` 仅通过注入回调向外传递 `(Fill, reduce_only)`；**禁止** `private_ws` 直接引用 `TradingEngine` / 调用 `engine.on_fill(...)`（B-INVARIANT-08 / B-3 裁决）。
- **同步 → 异步桥接**：`private_ws` 保持 A 冻结的同步回调模型（不改造为另一套 coroutine 模型，B-2 裁决）；由注入的 handler 用 `asyncio.create_task(...)` 转入 async 应用处理（`engine._process_fill` 为 async，因 `_emit_event` 为 async）。
- **单一 handler**：`private_ws` 暴露单一 fill handler 注入点（§4 `set_fill_handler`），禁止在 private_ws 内分派到具体 engine 方法。

---

## §4 private_ws Fill 传输与 Handler 注入（冻结 API）

基于 A 阶段已落地的 `OKXPrivateWebSocketClient`（独立私有 WS，不复用 public `Queue[Candle]`）：

- **传输签名**：`on_fill: Callable[[Fill, bool], None]`（A 阶段为 `Callable[[Fill], None]`，B 升级为携带 `reduce_only` 的 `(Fill, bool)`）。
  - `Fill` 由 `okx_ws_fill_to_domain(row)` 产出（A 冻结，D-01 不消费 `clOrdId`）。
  - `bool` = OKX raw fill 的 `reduceOnly`（在 `_handle_data` 的 `fills` 分支自原始 `row` 提取，**不得丢弃**，B-INVARIANT-03）。
- **Handler 注入**：`OKXPrivateWebSocketClient.set_fill_handler(cb: Callable[[Fill, bool], None])`（单一 handler + 生命周期）。注入点位于 `bootstrap.start()` 在 `engine` 构造之后（§7），禁止在 `connect()` 之前未注入即收消息导致丢事件。
- **还原选择**：采用 OBS-B-1 **主方案**（回调直传 `reduce_only`），**不采用**经 `OrderPort.get_order(fill.order_id)` 反查 `Order.reduce_only` 的备选（避免 fill 热路径网络往返）。
- **语义契约说明（B-1 收紧）**：`(Fill, bool)` 是 B 阶段的 adapter→application 传输边界；**应用侧的权威契约是 `FillReceived`**。未来若需扩展字段，应扩展 `FillReceived` 而非追加 tuple 参数；本 Contract 冻结"不得为绕过而把 `reduce_only` 塞进 domain `Fill`"（B-INVARIANT-01）。

---

## §5 TradingEngine 成交确认时序契约（B 核心，消除乐观成交）

- **`place_order` 路径（C6 / B-INVARIANT-04）**：`engine.py:240-271` 当前在 `place_order` 成功（`order = order_result.value`）后**立即**调用 `on_fill_confirmed` + emit `PositionOpened`/`PositionClosed` —— 此乐观确认**必须移除**。
  - B 完成后 `place_order` 成功仅做：`on_order_placed(...)` + emit `OrderPlaced`（及既有通知）。**不得**再触发 `on_fill_confirmed()` 或等价的真实成交确认。
- **真实成交确认来源（C7 / B-INVARIANT-05）**：仅由 `private WS fills → FillReceived → PositionTracker.update_from_fill` 驱动。
- **新增 `TradingEngine._process_fill(fill, reduce_only)`（async，B-INVARIANT-02 落点）**：
  - 构造 `FillReceived(fill, reduce_only)` 并 `await _emit_event(...)`；
  - 调用 `position_tracker.update_from_fill(fill, reduce_only=reduce_only)`；
  - 仅当 `update_from_fill` 报告**实际生命周期跃迁**时 emit `PositionOpened` / `PositionClosed`（B-INVARIANT-07）。
- **execution lifecycle invariant（B-INVARIANT-04/05）**：
  ```text
  place_order()  → Order accepted      （仅 emit OrderPlaced）
       ↓ 等待 private WS fills
  真实 Fill       → FillReceived → PositionTracker.update_from_fill() → 必要时 PositionOpened / PositionClosed
  ```
  > **Order accepted ≠ Order filled**

---

## §6 PositionTracker.update_from_fill 契约（B 新增，保留兼容 seam）

- `xpr/use_cases/trading/position_tracker.py` 新增 `update_from_fill(fill: Fill, *, reduce_only: bool)`。
- **职责（B-6 裁决，重新定义）**：保留既有 `on_fill_confirmed(symbol, *, reduce_only)` 作为生命周期跃迁单点；`update_from_fill` **委派** `on_fill_confirmed`，不得另起一套逻辑（逻辑单点）。
- **投影不变（C2 保持）**：`update_from_fill` 只驱动生命周期跃迁（opening/closing → open/flat），**不触碰持仓投影**（投影真相源仍为 `AccountPort`）。
- **transition-gated 通信（B-INVARIANT-07）**：`update_from_fill` **必须**内部完成生命周期跃迁，并向 engine 通信"本次是否发生了实际的 `opened` / `closed` 转换"（推荐实现：返回冻结结果值对象，如 `PositionTransition(symbol, side, kind)`，`kind ∈ {opened, closed, none}`）。engine 据此**仅在实际跃迁时** emit `PositionOpened`/`PositionClosed`。返回类型的精确命名属实现细节，但"转换门控 + 单一真相源"是冻结要求。
- **现有测试兼容**：`tests/unit/use_cases/trading/test_position_tracker.py:24,32` 直接调 `on_fill_confirmed`，因 `update_from_fill` 委派之，这些测试保持有效（不破坏）。

---

## §7 Bootstrap 生命周期顺序（B-4 裁决，冻结启动/关闭对称）

固定 `bootstrap.start()` 中 private WS 的装配顺序（A 已持有 `private_ws` 句柄与 `_dispose_resources` 优雅关闭）：

```text
bootstrap.start()
    ├── build adapters（含 private_ws，默认 noop 回调）
    ├── build engine
    ├── inject fill handler：private_ws.set_fill_handler(_on_fill)   # 单一 handler
    ├── if okx_config.has_credentials():                              # B-5 守卫
    │       await private_ws.connect()
    │       await private_ws.subscribe_execution_events()
    └── （既有）engine.start() / strategy_runner.start()
```

- **先注入后连接（B-4 核心）**：handler 注入完成后再 `connect()` + `subscribe_execution_events()`，杜绝"连接/订阅后才注入 handler"的启动窗口丢事件风险。
- **PAPER 无凭证（B-5）**：仅 `has_credentials()` 为 true 时连接订阅私有 WS；否则记录明确 `warning`（fills 流不可用），**不得导致 PAPER 启动失败**。
- **对称生命周期（B-4）**：`bootstrap._dispose_resources()`（A 已落地）在 public ws 关闭后、对 `private_ws` 非 DISCONNECTED 时 `await private_ws.disconnect()`，保证 start ↔ dispose 对称（cancel/reconnect 期间同样安全）。

---

## §8 M12.3.2-B Design Review 裁决（用户 ACCEPT，2026-08-13）

| OBS | 裁决 | 最终要求 |
|-----|------|----------|
| **B-1 reduce_only 传输** | ACCEPT，收紧 | `on_fill` 不永久冻结为裸 `(Fill, bool)`；冻结为 application-side fill receipt（携带 `Fill + reduce_only`）；`FillReceived` 为唯一应用层成交事实入口；不得修改 domain `Fill` |
| **B-2 异步处理器** | ACCEPT | `private_ws` 保持同步回调边界；由 adapter/entry seam 用 `asyncio.create_task(...)` 转入 async 应用处理 |
| **B-3 回调注入** | ACCEPT | `set_fill_handler(cb)` 单一 handler + 生命周期；禁止 `private_ws` 直接引用 `TradingEngine` |
| **B-4 connect/subscribe** | ACCEPT，增加生命周期条件 | `bootstrap.start()` 完成 handler 注入后启动 private WS；保证 shutdown/cancel/reconnect 对称 |
| **B-5 PAPER 无凭证** | ACCEPT | `has_credentials()` 为 false 时不连接私有 WS，仅记录明确 warning；不得导致 PAPER 启动失败 |
| **B-6 update_from_fill** | ACCEPT，重新定义职责 | 保留 `on_fill_confirmed` 作为兼容 seam；B 真实成交确认改由 `update_from_fill` 驱动；不再由 `place_order` 成功触发 |
| **B-7 部分成交多重性** | ACCEPT | 每个真实 fill 产生一个 `FillReceived`；`PositionOpened/Closed` 只在生命周期实际转换时产生，禁止每笔 partial fill 重复 emit |
| **B-8 reconciliation** | 不单列冻结 | reconciliation 与 fill execution 不冲突；B 不扩大到 C 的 `positions`/`PositionUpdated` 集成 |

---

## §9 B-INVARIANT-01 ～ 10（冻结不变量）

| # | 不变量 |
|---|--------|
| **B-INVARIANT-01** | `domain Fill` 不增加 `reduce_only` / `client_order_id` 或其他 B 阶段字段。 |
| **B-INVARIANT-02** | 每一个 OKX confirmed fill 必须产生一个 application-level `FillReceived`。 |
| **B-INVARIANT-03** | `reduce_only` 必须从 OKX execution event 保留到 `FillReceived`，不得在 adapter→application 边界丢失。 |
| **B-INVARIANT-04** | `place_order()` 成功不得再触发 `on_fill_confirmed()` 或等价的真实成交确认。 |
| **B-INVARIANT-05** | 只有真实 fill 才能触发成交确认及 `PositionTracker` 生命周期推进。 |
| **B-INVARIANT-06** | Partial fill 按逐笔事实处理；不得使用简单 `filled_size += xxx` 替代 `Fill` 语义。 |
| **B-INVARIANT-07** | `PositionOpened/PositionClosed` 是生命周期转换事件，而不是每笔 fill 的镜像事件。 |
| **B-INVARIANT-08** | Private WS adapter 不直接依赖 `TradingEngine`；通过注入 callback/application seam 接入。 |
| **B-INVARIANT-09** | B 阶段不修改 `xpr/domain/**` 与 `xpr/use_cases/backtest/**`。 |
| **B-INVARIANT-10** | `positions` reconciliation / `PositionUpdated` 继续留在 M12.3.2-C。 |

---

## §10 IN / EX / Forbidden / 实现顺序 / 参考

### 10.1 IN（允许改动）
```
xpr/use_cases/trading/events.py              # 新增 FillReceived 应用事件
xpr/use_cases/trading/position_tracker.py    # 新增 update_from_fill（委派 on_fill_confirmed，transition-gated）
xpr/use_cases/trading/engine.py              # 新增 _process_fill(async)；place_order 去乐观确认
xpr/adapters/okx/private_ws.py               # on_fill 签名升级 (Fill,bool)；_handle_data 提取 reduceOnly；set_fill_handler
xpr/entry/bootstrap.py                       # start() 注入 handler + 守卫下 connect/subscribe；dispose 复用 A
tests/**                                     # 单元/契约/集成时序测试
```

### 10.2 EX（继续禁止）
```
xpr/domain/**                                # G-1 / B-INVARIANT-01/09
xpr/use_cases/backtest/**                    # B-INVARIANT-09
```
延续：`git diff xpr/domain/ == empty`、`git diff xpr/use_cases/backtest/ == empty`。

### 10.3 Forbidden（M12.3.2-B 红线）
1. 禁止修改 `xpr/domain/**`（含 `Fill` 加字段 / `OrderFilled` 扩展 / `state_machine.transition` 加 `EXPIRED` 出边 / `OrderStatus` 枚举改动）。
2. 禁止修改 `xpr/use_cases/backtest/**`。
3. 禁止扩展 domain `OrderFilled`（D-02）；B 使用应用层 `FillReceived`。
4. 禁止给 `domain Fill` 增加 `reduce_only` / `client_order_id`（D-01 / B-INVARIANT-01）。
5. 禁止 `place_order` 成功即触发真实成交确认（`on_fill_confirmed` / `PositionOpened` / `PositionClosed`），须改由 `_process_fill` 经 `FillReceived` 驱动（C6 / B-INVARIANT-04/05）。
6. 禁止 `private_ws` 直接引用 `TradingEngine` 或调用 `engine.on_fill(...)`（B-INVARIANT-08 / B-3）。
7. 禁止 `private_ws` 内以 `filled_size += xxx` 数值累加替代完整 `Fill` 语义（B-INVARIANT-06 / ADR-022 Decision 5）。
8. 禁止每笔 partial fill 重复 emit `PositionOpened/PositionClosed`（须 transition-gated，B-INVARIANT-07 / B-7）。
9. 禁止在 `connect()` 之前未注入 fill handler（启动窗口丢事件，B-4）。
10. 禁止 B 阶段实现 `positions` 频道 `PositionUpdated` / REST reconciliation（属 C，B-INVARIANT-10）。
11. 禁止触发 ADR 例外 / Domain Exception Review（B-R1~5 全部以 adapter/application 层规避）。

### 10.4 M12.3.2-B 实现顺序（冻结，供 Implementation 单一真相）
```
Step 1  FillReceived 应用事件（events.py）：@dataclass(frozen=True) FillReceived(fill, reduce_only)；__all__ 登记
   ↓
Step 2  private_ws.on_fill 传输签名升级：Callable[[Fill, bool], None]；_handle_data 自 raw row 提取 reduceOnly → (Fill, bool)
   ↓
Step 3  set_fill_handler(cb) 注入 API（单一 handler + 生命周期）
   ↓
Step 4  PositionTracker.update_from_fill(fill, *, reduce_only) → 委派 on_fill_confirmed，transition-gated 通信
   ↓
Step 5  TradingEngine._process_fill(fill, reduce_only) [async]：构造 FillReceived → emit → update_from_fill → 仅实际跃迁时 emit PositionOpened/Closed
   ↓
Step 6  engine.place_order 去除乐观确认（删除 on_fill_confirmed / PositionOpened/Closed 调用，仅留 on_order_placed + OrderPlaced）
   ↓
Step 7  bootstrap.start() 注入 fill handler → has_credentials() 守卫下 connect + subscribe_execution_events；dispose 复用 A
   ↓
Step 8  DTO/事件单测 + 私有 WS 契约测试（on_fill 新签名 + 真实处理器接入）+ 新增 test_fill_flow.py 集成时序测试
   ↓
Step 9  Full Gate（ruff/mypy/import-linter/pytest/coverage/domain·backtest diff 空）
```
**暂不**：`positions` 频道 `PositionUpdated` / REST reconciliation（直至 M12.3.2-C）。

### 10.5 关联与参考
- `docs/M12_3_2_B_FILL_EXECUTION_EVIDENCE.md`（只读证据：9 seam + Domain 违规风险 B-R1~5 + OBS-B-1~8 + 测试影响）
- `docs/M12_3_2_ORDER_LIFECYCLE_BOUNDARY.md`（M12.3.2-A Contract Freeze，`7e9d6cf`）
- `docs/adr/ADR-022-execution-readiness-boundary.md`（执行就绪边界，Phase B/C 既定顺序 §8）
- `docs/adr/ADR-023-private-execution-event-boundary.md`（统领 ADR；Decision 5/6 被 B 收紧，未新增 ADR-024）
- `xpr/domain/order/entities.py:32-58`（`Fill`，禁止加字段）
- `xpr/domain/order/events.py:48-70`（`OrderFilled`，禁止扩展）
- `xpr/use_cases/trading/events.py`（B 新增 `FillReceived` 落点）
- `xpr/use_cases/trading/position_tracker.py:57-61`（`on_fill_confirmed`，B 委派源）
- `xpr/use_cases/trading/engine.py:240-271`（`place_order` 乐观确认，B 须改造）
- `xpr/adapters/okx/private_ws.py:100,418-438`（`on_fill` 回调 + `_handle_data` fills 分支，B 升级签名）
- `xpr/adapters/okx/dto.py`（`okx_ws_fill_to_domain`，A 冻结不改）
- `xpr/entry/bootstrap.py`（`start()` 注入点 + `_dispose_resources` 优雅关闭，A 已落地）
- 观察项：`OBS-12.3.2-STATE-01`（PARTIALLY_FILLED→EXPIRED 状态机出边，仍悬置，待 C 或真实 OKX 行为确认）
