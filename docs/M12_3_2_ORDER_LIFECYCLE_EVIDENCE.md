# M12.3.2 Order Lifecycle — 只读证据收集（Evidence Review）

> 范围：M12.3.2 Phase B（ADR-022 P1-1/P1-2/P1-3）。  
> 性质：**只读证据收集**，不修改任何源码（与 M12.1 CDC Review 同纪律）。  
> 生成日期：2026-08-08。数据全部来自全代码库只读取证，附 file:line 引用。  
> 目标：为后续 Design Review（用户 ACCEPT 后）与 Implementation 提供事实基线。

---

## 0. 取证结论速览

| # | 维度                      | 结论                                                                                                                              |
| - | ----------------------- | ------------------------------------------------------------------------------------------------------------------------------- |
| 1 | `OrderFilled` 事件模型      | ✅ 存在于 **domain**（`xpr/domain/order/events.py:49`）；**应用层无同名事件**。字段不足以驱动持仓更新（缺 `reduce_only`/`avg_price`/累计量/交易所时间戳）。             |
| 2 | `Fill` 实体               | ✅ **已存在**（`xpr/domain/order/entities.py:33-58`），9 必填、零校验，无 `client_order_id` 字段。                                                |
| 3 | OKX WS DTO 缺口           | ❌ 私有频道 `orders`/`fills`/`positions` 解析器**完全缺失**；`dto.py` 从未 import `Fill`。                                                      |
| 4 | 事件入口点                   | `OrderFilled` 存在但未发布/消费；`OrderUpdated`/`PositionUpdated` **全仓库零命中**。                                                            |
| 5 | 不触碰 domain 的接入路径        | 现有 seams 在 `ws_client._handle_data` + `bootstrap.start()` 回调注入；`EventStorePort` 只写不推，`RedisPubSub` 未装配。                         |
| 6 | `OrderStatus`/`expired` | domain 枚举**已含 `EXPIRED`**（`value_objects.py:178`）；adapter 映射 `_ORDER_STATE_MAP`（`dto.py:168-175`）**缺 `expired`**，属纯 adapter 改动。 |

---

## 1. `OrderFilled` 事件模型

- 定义：`xpr/domain/order/events.py:48-70`（子类 `@dataclass(frozen=True)`，基类 `DomainEvent` 为 `kw_only=True`，`xpr/domain/shared/events.py:36-37`）。
- 字段：`client_order_id` / `exchange_order_id` / `symbol` / `side` / `fill_price` / `fill_quantity` / `status`（全部带人造默认值，旧模式）。
- **不足以驱动持仓更新**：缺 `reduce_only`（而 `PositionTracker.on_fill_confirmed` 恰恰需要）、缺 `avg_price`（只有本次 `fill_price`）、缺累计成交量（只有本次 `fill_quantity`）、缺交易所成交时间戳（只有基类本地 `occurred_at`）、缺 `trade_id`/`fee`/`fee_currency`。
- 发布/消费：生产代码**零发布零消费**，仅定义 + 单测（`tests/unit/domain/order/test_events.py`）。
- 应用层 `xpr/use_cases/trading/events.py` **无 `OrderFilled`**（该文件按 ADR-017 承载应用层事件，见 `events.py:1-7`）。

---

## 2. `Fill` 实体

- 定义：`xpr/domain/order/entities.py:32-63`，`@dataclass`（**非 frozen**，文档称"不可变值对象"但实现可变，文档/实现不一致）。
- 字段（9 个，全必填无默认）：`trade_id` / `order_id: ExchangeOrderId` / `symbol` / `side` / `price` / `quantity` / `fee` / `fee_currency` / `timestamp`。**无 `client_order_id`**。
- 校验/不变量：**零**（无 `__post_init__`/validate）。
- 已有消费先例（可复用）：
  - `Order.add_fill(fill)`：`entities.py:152-168`（重算 `filled_size`/`average_price`）。
  - 回测侧构造范例：`xpr/adapters/backtest/matching_engine.py:109-122`（`_make_fill`）。
  - `PositionLedgerPort.apply_fill`：`xpr/ports/ledger_port.py:18,31`（端口层已依赖 `Fill`）。

---

## 3. OKX WS DTO 缺口（`xpr/adapters/okx/dto.py`）

### 3.1 现有映射函数

| 函数                               | 行      | 处理                             |
| -------------------------------- | ------ | ------------------------------ |
| `domain_order_to_okx_request`    | `:123` | REST 下单 body（出站）               |
| `okx_state_to_status`            | `:178` | 订单 `state`→枚举                  |
| `okx_order_to_domain`            | `:196` | 订单（REST/状态推送，当前仅 REST 调用）      |
| `okx_candle_channel_to_interval` | `:257` | `candle{bar}`→`CandleInterval` |
| `okx_candle_to_domain`           | `:278` | `candle*`（WS+REST）             |
| `okx_tick_to_domain`             | `:335` | `tickers`                      |
| `okx_orderbook_to_domain`        | `:357` | `books`                        |
| `okx_balance_to_domain`          | `:399` | `GET /account/balance`         |
| `okx_position_to_domain`         | `:439` | `GET /account/positions`       |

### 3.2 私有频道解析器 —— 完全缺失（GAP）

- 无任何函数/注释涉及 `orders`/`fills`/`positions` 频道。
- `dto.py:36` 仅 import `Order`，**从未 import `Fill`** → 不存在 OKX fill→`Fill` 的映射函数。
- `okx_order_to_domain`（`:196`）文档串称"状态推送"，**可复用**于 `orders` 频道；`okx_position_to_domain`（`:439`）字段与 `positions` 推送体同构，**可复用**。

### 3.3 `expired` 处理 —— **否**

`_ORDER_STATE_MAP`（`dto.py:168-175`）：

```python
"live": SUBMITTED, "partially_filled": PARTIALLY_FILLED, "filled": FILLED,
"canceled": CANCELLED, "mmp_canceled": CANCELLED, "rejected": REJECTED
```

`"expired"` 不在表 → `okx_state_to_status` 抛 `OKXInvalidResponseError`（`dto.py:190-193`）。影响 `get_order_status`/`okx_order_to_domain`/`get_order`/`get_active_orders`。domain 侧 `EXPIRED` 已在 `value_objects.py:178` 定义。

---

## 4. 事件入口点：`OrderUpdated` / `OrderFilled` / `PositionUpdated`

| 事件                | 存在 | 定义                              | 发布 | 消费 |
| ----------------- | -- | ------------------------------- | -- | -- |
| `OrderFilled`     | ✅  | `xpr/domain/order/events.py:49` | 无  | 无  |
| `OrderUpdated`    | ❌  | —                               | —  | —  |
| `PositionUpdated` | ❌  | —                               | —  | —  |

- domain 已有相邻事件（均未生产发布）：`OrderSubmitted`(:24)/`OrderFilled`(:49)/`OrderCancelled`(:74)/`OrderRejected`(:91)。
- 应用层事件（`xpr/use_cases/trading/events.py`，经 `TradingEngine._emit_event`→`EventStorePort.append_event`）：`SignalReceived`(:29)/`OrderIntentCreated`(:38)/`RiskGateRejected`(:48)/`OrderPlaced`(:57)/`OrderRejected`(:67)/`PositionOpened`(:76)/`PositionClosed`(:85)/`EngineStopped`(:93)。**消费端无**（EventStorePort 只写不推）。

---

## 5. 不触碰 domain 的集成路径（现有 seams）

### 5.1 `ws_client.py` 现状

- 仅订阅公有 `candle{interval}`（`_subscribe_raw`，`:453-456`）；`_subscriptions: set[tuple[Symbol, CandleInterval]]`（`:128`）硬绑 K 线；`_queue: asyncio.Queue[Candle]`（`:129`）硬绑 Candle。
- 连 **public 端点**（`:308` `ws_public_url`）；`ws_private_url` 配置已存在（`schema.py:200`）但**零引用**。
- 登录能力已就绪（`authenticate` :176 / `_authenticate_raw` :448 / `_open_once` :318-319），因连 public 端点当前实质无用。
- 新增落点：分派点 `_handle_data`（`:429-437`，当前仅 `if channel.startswith("candle")`）；私有订阅原语（`:453` 旁）；`_open_once` 重连恢复循环（`:320-322`）。

### 5.2 `OrderPort`/`AccountPort` 实现

- `xpr/adapters/okx/order.py` 不存在；两端口由 `OKXRestClient(OrderPort, AccountPort)`（`rest_client.py:126`）实现，全为 **pull 式**（无回调/流/订阅）。
- `OKXRestClient` 与 `OKXWebSocketClient` **互不引用**；仅 `OKXMarketDataAdapter` 组合二者（仅行情）。
- `factory.build_okx_adapters` 暴露 `ws` 句柄仅为 C9 优雅关闭（`factory.py:12-13,50`）。

### 5.3 `PositionTracker` —— `on_fill_confirmed` 已存在

`xpr/use_cases/trading/position_tracker.py`：

- `on_order_placed(symbol, *, reduce_only)`（`:51`）
- `on_fill_confirmed(symbol, *, reduce_only)`（**:57**，`opening/closing -> open/flat`）
- `reconcile_position`/`reconcile`（`:63-82`）

**关键**：`TradingEngine.on_signal` 在 `place_order` 返回即"乐观"调用 `on_fill_confirmed`（`engine.py:261,264`），**不等真实成交回报**——这正是 M12.3.2 要用 WS `fills` 替换的位置。签名只吃 `symbol`+`reduce_only`，**不吃 `Fill`**；若要携带量/价需新增应用层方法（如 `update_from_fill(fill)`），属应用层改动。

### 5.4 事件总线 / 分发器

- `EventStorePort`（`ports/repository_port.py:61-113`）：只 `append_event`/`get_events*`，**无订阅语义**。实现 `InMemoryEventStoreAdapter`（`adapters/persistence/in_memory_event_store.py:18`）。
- `RedisPubSub`（`adapters/redis/pubsub.py:22`）：有 pub/sub，但**从未在 bootstrap 装配**；传 JSON dict 非 `DomainEvent`，跨进程不保证送达。
- `DomainEvent` 无 emitter（`domain/shared/events.py`）。

**最可行无侵入接线点**（全在 adapter/entry/use_case 层）：  
`OKXWebSocketClient._handle_data`（`:429`）新增私有频道分支 → 调用注入回调 → 由 `bootstrap.start()`（`:293-336`，同作用域已持有 `adapters.ws`:294、`position_tracker`:307、`event_store_adapter`:276）装配回调。`bootstrap.py:294` 与 `:307` 已同作用域，接线成本最低。

---

## 6. `OrderStatus` 枚举 + 映射

- domain 枚举已含 `EXPIRED`（`value_objects.py:178`），状态机支持 `SUBMITTED→EXPIRED`（`state_machine.py:48-56`），`EXPIRED` 为终态（`state_machine.py:67,119`）。
- ⚠️ 但 `PARTIALLY_FILLED` 出边不含 `EXPIRED`（`state_machine.py:57-63`）：若 OKX 对部分成交单推 `expired` 并经 `OrderStateMachine.transition` 流转会抛 `OrderStateTransitionError`（`:97`）。
- adapter 映射 `_ORDER_STATE_MAP`（`dto.py:168-175`）缺 `expired`，需加一行 `"expired": OrderStatus.EXPIRED`（目标枚举已存在，**纯 adapter 改动**）。测试：`tests/unit/adapters/okx/test_dto.py`。

---

## Gaps Summary

### A. 仅需 adapter / use_case / entry 层（不碰 domain，安全）

1. `expired`→`EXPIRED` 映射（`dto.py:168-175` 加一行）+ `test_dto.py`。
2. OKX 私有 WS `orders`/`fills`/`positions` 解析器缺失：新增 `okx_ws_fill_to_domain`（OKX fill→`Fill`），`okx_order_to_domain`/`okx_position_to_domain` 可复用。
3. `ws_client.py` 仅连 public、仅订阅 `candle*`；需新增私有连接（`ws_private_url` 已存在未引用）、分派点 `_handle_data`、订阅集合/队列类型扩展、重连恢复。
4. `OrderPort`/`AccountPort` 全 pull 式，`RestClient` 与 `WsClient` 互不引用；WS→用例层无现成通道，需 `bootstrap.start()` 回调注入。
5. 事件总线缺：`EventStorePort` 只写不推，`RedisPubSub` 未装配，`DomainEvent` 无 emitter。
6. `OrderUpdated`/`PositionUpdated` 零命中，若需应在应用层 `xpr/use_cases/trading/events.py` 新建（ADR-017 既定模式）。
7. `PositionTracker.on_fill_confirmed`（`:57`）已存但只吃 `symbol`+`reduce_only` 且被"乐观"调用；需新增应用层 `update_from_fill(fill)` 并改造 engine 调用时序。

### B. 会要求 domain 改动 —— **契约违规风险，须升级 ADR / 用户审批**

1. `Fill` 无 `client_order_id`（仅 `order_id: ExchangeOrderId`，`entities.py:51`）；若 WS fills 需按 `clOrdId` 关联本地订单，给 `Fill` 加字段即 domain 变更。→ **规避**：适配器层用 `ExchangeOrderId` 关联，或 use_case 层维护 `clOrdId↔ordId` 映射。
2. `OrderFilled`（domain）信息不足以驱动持仓更新（缺 `reduce_only`/`avg_price`/累计量/交易所时间戳/`trade_id`/`fee`）。补字段即 domain 变更。→ **规避**：在 `xpr/use_cases/trading/events.py` 新建应用层 `FillReceived`/`OrderFilled` 事件（沿用 ADR-017），与 domain 同名事件共存或另起名。
3. `OrderStateMachine._TRANSITIONS` 中 `PARTIALLY_FILLED` 出边不含 `EXPIRED`（`state_machine.py:57-63`）；若部分成交单推 `expired` 经状态机流转会抛错。→ **规避**：Phase B 仅在 DTO 层做字符串→枚举映射、不经 `OrderStateMachine.transition` 落地部分成交单的过期态。

---

## 待用户裁决（Design Review 输入）

1. 是否采纳 B 类全部「规避方案」（严格保持 domain 冻结）？还是对其中某项需升级 ADR 例外？
2. Phase B 是否一次性实现 ①②③（expired 映射 + WS 私有频道 + Fill 实体 + OrderFilled 应用层事件 + PositionTracker 接线），还是分阶段？
3. 应用层 `FillReceived` 事件命名与字段约定（需承载 `reduce_only` 以驱动 `on_fill_confirmed`）。
4. WS 私有连接与 `ws_client` 现有单连接/单队列模型如何共存（新增 private 连接 vs 复用）。
