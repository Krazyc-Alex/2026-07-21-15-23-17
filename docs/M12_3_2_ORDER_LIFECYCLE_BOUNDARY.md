# M12.3.2 Order Lifecycle — Boundary Contract Freeze (Phase A)

> 范围：**仅冻结 M12.3.2-A（Order Lifecycle Foundation）**。  
> 性质：**Contract Freeze（doc-only）**，不修改任何 `xpr/` 生产代码（与 M12.2 同纪律）。  
> 生成日期：2026-08-08。  
> 上游证据：`docs/M12_3_2_ORDER_LIFECYCLE_EVIDENCE.md`（只读取证，6 维 + Gaps Summary）。  
> 上游裁决：M12.3.2 Design Review（用户 ACCEPT，2026-08-08）。  
> 目标：为 M12.3.2-A Implementation 提供单一契约真相；B/C 在各自 Contract Freeze 阶段独立冻结。

---

## §0 Scope（本冻结覆盖什么）

M12.3.2 Phase B（ADR-022 P1-1 / P1-2 / P1-3）已被证据拆为 A / B / C 三阶段。本冻结文档**仅冻结 M12.3.2-A** 的边界与契约：

**M12.3.2-A — Order Lifecycle Foundation**
- P1-3：`expired` → `OrderStatus.EXPIRED` 映射（纯 `adapters/okx/dto.py` 改动）。
- Private WS 基础设施：新建 `OKXPrivateWebSocketClient`（login + 订阅 `orders`/`fills`/`positions` + 解析 + 注入回调），**暂不接入 `PositionTracker`**（属 M12.3.2-B）。

**不在本冻结内（前移交由各自阶段）**：
- M12.3.2-B：fills → `Fill` → `FillReceived` → `PositionTracker`。
- M12.3.2-C：`positions` → `PositionUpdated` + REST reconciliation + WS event。
- ADR-022 §8 既定顺序：Phase A Safety → Phase B Adapter Event Path → Phase C Position Consistency。

---

## §1 Domain Freeze（重申，延续 M11/M12.2）

下列目录在 M12.3.2 全阶段（含 A/B/C）**保持冻结**，本冻结不得修改：

- `xpr/domain/**`
  - `order/entities.py`（`Fill` 实体，**禁止加 `client_order_id`**，D-01）
  - `order/events.py`（`OrderFilled` domain 事件，**禁止扩展字段**，D-02）
  - `order/value_objects.py`（`OrderStatus.EXPIRED` 已存在，仅消费）
  - `order/state_machine.py`（`PARTIALLY_FILLED` 出边**禁止加 `EXPIRED`**，D-03）
- `xpr/use_cases/backtest/**`

门禁延续 G-1（`git diff xpr/domain/` 空）/ G-2（`git diff xpr/use_cases/trading/` 在 A 阶段保持空，B 阶段仅开放事件消费 seam）。

---

## §2 expired Mapping Contract（P1-3，adapter-only）

- 仅修改 `xpr/adapters/okx/dto.py` 的 `_ORDER_STATE_MAP`（:168-175）加一行 `"expired": OrderStatus.EXPIRED`。
- 同步扩展 `okx_state_to_status`（:178）使其不再对 `expired` 抛 `OKXInvalidResponseError`（:190-193）。
- 复用既有 `OrderStatus.EXPIRED`（`value_objects.py:178`，合法终态）。
- 测试：`tests/unit/adapters/okx/test_dto.py`。
- **禁止**：触碰 `domain/order/state_machine.py`、`OrderStatus` 枚举（见 §5 D-03）。

---

## §3 Private WS Infrastructure Contract（Phase A 主体）

新增独立客户端（**不复用 public `OKXWebSocketClient`**），保持单一职责：

- 新类位置：`xpr/adapters/okx/private_ws.py` → `OKXPrivateWebSocketClient`。
- 连接：`ws_private_url`（`schema.py:200`，当前零引用）。
- `login`：复用现有登录原语（`ws_client.authenticate` :176 / `_authenticate_raw` :448 / `signer` 鉴权）。
- `subscribe(channel)`：`orders` / `fills` / `positions`，订阅原语类比 `ws_client._subscribe_raw`（:453）。
- 解析（复用为主 + 仅 fills 新增）：
  - `okx_order_to_domain`（:196，可复用）→ `orders` 频道
  - **新增** `okx_ws_fill_to_domain`（OKX fill → `Fill`，复用 `Fill` 构造 `entities.py:32-63`）→ `fills` 频道
  - `okx_position_to_domain`（:439，可复用）→ `positions` 频道
- 回调（注入式，**A 阶段不调用 `PositionTracker`**）：
  - `on_order_update` / `on_fill` / `on_position_update`（callable），由 `bootstrap.start()` 装配（同作用域已持有 `adapters.ws` :294 等）。
  - A 阶段回调可暂存/记录，不触发持仓状态变更（属 B）。
- 重连恢复：登录态须在重连后恢复（类比 `ws_client._open_once` :318-319）。
- 生命周期暴露：`factory.build_okx_adapters` 暴露 private ws 句柄（类比 `ws` 句柄 :12-13,50），供 `bootstrap` 装配回调 + C9 优雅关闭。

**禁止**：在 public `OKXWebSocketClient` 的 `asyncio.Queue[Candle]`（:129）承载私有频道消息（违反单一职责）。

---

## §4 FillReceived Application Event（设计契约，冻结供 M12.3.2-B）

- 定义位置：`xpr/use_cases/trading/events.py`（应用层，沿用 ADR-017 模式）。
- **禁止**扩展 `xpr/domain/order/events.py` 的 `OrderFilled`（D-02 裁决）。
- 冻结字段（M12.3.2-B 实现须严格遵循）：

```python
@dataclass(frozen=True)
class FillReceived:
    fill: Fill                     # domain Fill：price/quantity/fee/timestamp/trade_id
    reduce_only: bool             # 驱动 PositionTracker.on_fill_confirmed(symbol, *, reduce_only)
    exchange_order_id: ExchangeOrderId
    occurred_at: Timestamp
```

- **禁止字段**：`avg_price` / `cumulative_qty` / `client_order_id`（属 OKX adapter / reconciliation metadata，非最小应用契约）。
- 语义边界：这是「外部执行事实进入交易应用层」事件，**不是** domain Order Aggregate 状态变化事件，故为 application event 而非 domain event。
- A 阶段：**仅冻结设计**（本 §4）；实际代码创建属于 M12.3.2-B（见 §6 实现顺序「暂不 FillReceived」）。

---

## §5 三处 Domain 风险裁决（D-01 / D-02 / D-03）

保持 Domain Freeze，全部以 adapter / application 层规避，**不触发 ADR 例外**：

### D-01 — `Fill` 缺 `client_order_id`
- 保持 `Fill` 冻结（核心语义 `trade_id/order_id/symbol/side/price/quantity/fee/fee_currency/timestamp` 已闭合）。
- 规避：适配器层用 `ExchangeOrderId`（`Fill.order_id`）关联；应用层维护 `clOrdId ↔ ordId` 关联表（`OrderCorrelationStore`）。
- **禁止**：给 `domain/order/entities.py` 的 `Fill` 加字段。

### D-02 — domain `OrderFilled` 信息不足
- 规避：新建应用层 `FillReceived`（§4），不修改 `domain/order/events.py`。
- **禁止**：扩展 domain `OrderFilled` 字段。

### D-03 — `PARTIALLY_FILLED` 出边不含 `EXPIRED`
- `state_machine.py:57-63` 不含该出边；若经 `OrderStateMachine.transition` 流转会抛 `OrderStateTransitionError`（:97）。
- 规避：A 阶段仅在 DTO 层做 `expired`→`EXPIRED` 字符串映射，**不经状态机**落地部分成交单过期态。
- 登记观察项：**`OBS-12.3.2-STATE-01`**。
- 升级路径：若真实 OKX 行为证明确需状态机出边，须走 `Evidence → ADR 例外 → Domain Exception Review → 用户审批`。

---

## §6 Phase 拆分（A / B / C）

| 阶段 | 范围 | 触碰层 |
|------|------|--------|
| **A（本冻结）** | expired 映射 + Private WS 基础设施（不接 PositionTracker） | adapters/okx + entry/bootstrap + 测试 |
| **B（后续）** | fills → `Fill` → `FillReceived` → `PositionTracker`（新增 `update_from_fill` + 改造 engine 调用时序） | + use_cases/trading/events.py（FillReceived）+ position_tracker |
| **C（后续）** | `positions` → `PositionUpdated` + REST reconciliation + WS event | + PositionUpdated 事件 + reconciliation |

与 ADR-022 §8 一致：Phase A Safety → Phase B Adapter Event Path → Phase C Position Consistency。

---

## §7 M12.3.2-A IN / EX 边界

### IN（允许）
```
xpr/adapters/okx/**                         # dto.py expired 映射 + private_ws.py 新建
xpr/entry/bootstrap.py                       # 装配 private ws 回调 + 优雅关闭
xpr/use_cases/trading/events.py              # B 阶段 FillReceived 落点（A 仅冻结设计，不创建）
xpr/use_cases/trading/**                     # 限「事件消费 seam」；禁止改 TradingEngine 核心逻辑
tests/**                                     # 单元/契约测试
```
> 注：`events.py` 与 `trading/**` 列入 IN 表示 M12.3.2 全阶段（A→B→C）在其治理下**可触碰**；A 自身实现顺序（§8）明确 defer `FillReceived`/`PositionTracker`/`TradingEngine` 至 B。

### EX（继续禁止）
```
xpr/domain/**
xpr/use_cases/backtest/**
```
延续：`git diff xpr/domain/ == empty`（M12.2 §5）。

---

## §8 Forbidden（M12.3.2-A 红线）

1. 禁止修改 `xpr/domain/**`（含 `Fill` 加字段 / `OrderFilled` 扩展 / `state_machine.transition` 加 `EXPIRED` 出边 / `OrderStatus` 枚举改动）。
2. 禁止修改 `xpr/use_cases/backtest/**`。
3. A 阶段禁止接入 `PositionTracker`、禁止创建 `FillReceived`、禁止修改 `TradingEngine` 核心逻辑（属 B）。
4. 禁止复用 `OKXWebSocketClient` 的 public `Queue[Candle]` 承载私有频道消息（单一职责）。
5. 禁止以 `filled_size += xxx` 数值累加替代完整 `Fill` 语义（ADR-022 Decision 5）。
6. 禁止 `expired` 经 `OrderStateMachine.transition` 流转（D-03）。
7. 禁止触发 ADR 例外 / Domain Exception Review（D-01/D-02/D-03 均以 adapter/application 层规避）。

---

## §9 M12.3.2-A 实现顺序（冻结）

```
Step 1  expired mapping（dto.py + test_dto.py）
   ↓
Step 2  Private WS client skeleton（private_ws.py: OKXPrivateWebSocketClient 类 + 连接）
   ↓
Step 3  OKX private login（复用 signer 鉴权）
   ↓
Step 4  orders/fills/positions channel subscribe（含 okx_ws_fill_to_domain 新增）
   ↓
Step 5  DTO parser tests（okx_ws_fill_to_domain / order / position 解析单测）
   ↓
Step 6  callback contract test（注入回调契约，不接 PositionTracker）
```
**暂不**：`PositionTracker` / `FillReceived` / `TradingEngine` —— 直至 M12.3.2-B。

---

## §10 关联与参考

- `docs/M12_3_2_ORDER_LIFECYCLE_EVIDENCE.md`（只读证据：6 维取证 + Gaps Summary）
- `docs/adr/ADR-022-execution-readiness-boundary.md`（执行就绪边界，Phase B/C 既定顺序 §8）
- `docs/adr/ADR-023-private-execution-event-boundary.md`（本阶段决策 ADR）
- `docs/adr/ADR-017-trading-engine-responsibility-boundary.md`（应用层事件模式）
- `xpr/adapters/okx/dto.py:168-175,178,196,439`（映射函数与缺口）
- `xpr/adapters/okx/ws_client.py:128-129,176,318-319,429,448,453`（public WS 现状，private 须新建独立类）
- `xpr/domain/order/entities.py:32-63`（`Fill`，禁止加字段）
- `xpr/domain/order/events.py:49`（`OrderFilled`，禁止扩展）
- `xpr/domain/order/state_machine.py:57-63,97`（状态机出边，禁止改）
- `xpr/domain/order/value_objects.py:178`（`EXPIRED`，仅消费）
- `xpr/entry/bootstrap.py:294,307`（同作用域装配点）
- 观察项：`OBS-12.3.2-STATE-01`（PARTIALLY_FILLED→EXPIRED 状态机出边，待真实 OKX 行为确认）
