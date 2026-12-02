# ADR-023: Private Execution Event Boundary

- 状态：Accepted（**被 ADR-024 部分修订**：Decision 5-B 的成交来源与 Decision 6 的 `fills` 订阅集已改；Decision 1/2/3/4 继续有效）
- 日期：2026-08-08
- 关联：ADR-017（Trading Engine 职责边界）、ADR-022（Execution Readiness Boundary，§4/§5/§8）、M12.3.2 证据（`docs/M12_3_2_ORDER_LIFECYCLE_EVIDENCE.md`）、`docs/M12_3_2_ORDER_LIFECYCLE_BOUNDARY.md`（M12.3.2-A Contract Freeze）

## 背景（Context）

M12.3.2 证据审查证实：OKX 私有执行事件路径完全缺失——`orders`/`fills`/`positions` 三个私有 WS 频道无解析、无订阅；`expired` 状态未映射（抛 `OKXInvalidResponseError`）；`Fill` 实体从不构造；domain `OrderFilled` 字段不足以驱动持仓更新。同时识别出 **3 处会触碰 domain 的契约违规风险**（D-01 `Fill` 缺 `client_order_id`、D-02 domain `OrderFilled` 字段不足、D-03 `PARTIALLY_FILLED` 状态机出边不含 `EXPIRED`）。

按 M12 治理纪律，Domain Freeze 继续有效，不得因 Fill 接入修改 `xpr/domain/**`。需在实现前以 ADR 固化：私有执行事件路径的边界、新客户端职责、`FillReceived` 应用层契约，以及对三处 domain 风险的规避方案。ADR-023 只冻结 Boundary / Contract / 风险规避 / Phase 拆分，不冻结 ws client 内部类结构、DTO 布局、coroutine 模型（属 M12.3.2-A/B/C Implementation）。

## 决策（Decision）

**冻结 M12.3.2 私有执行事件路径的边界：新建独立 `OKXPrivateWebSocketClient` 承载私有频道，以应用层 `FillReceived` 事件（非 domain `OrderFilled`）将成交事实送入交易层，并对三处 domain 风险以 adapter / application 层规避，全程保持 `xpr/domain/**` 与 `xpr/use_cases/backtest/**` 零改动。Phase B 拆为 A（Foundation：expired 映射 + Private WS 基础设施）/ B（Fill Execution Flow）/ C（Position Event Integration）。**

### Decision 1 — 独立私有 WS 客户端（单一职责）

不复用 public `OKXWebSocketClient`（其 `_queue: asyncio.Queue[Candle]` 与 `_subscriptions` 硬绑行情上下文，见 `ws_client.py:128-129`）。新增 `OKXPrivateWebSocketClient`（`xpr/adapters/okx/private_ws.py`），职责：`login`（复用 `signer` 鉴权 / `ws_client.authenticate` :176）→ `subscribe("orders"|"fills"|"positions")` → 解析 → 注入式回调。public 客户端保持 `MarketDataPort` 边界不变。

### Decision 2 — expired 映射仅改 adapter（D-03 规避）

`expired` → `OrderStatus.EXPIRED` 仅在 `adapters/okx/dto.py` 的 `_ORDER_STATE_MAP`（:168-175）加一行，并扩展 `okx_state_to_status`（:178）不再抛错。**禁止**经 `OrderStateMachine.transition` 流转（D-03），因 `PARTIALLY_FILLED` 出边不含 `EXPIRED`（`state_machine.py:57-63`）。登记 `OBS-12.3.2-STATE-01`；若真实 OKX 行为证明确需状态机出边，须走 Evidence → ADR 例外 → Domain Exception Review。

### Decision 3 — FillReceived 应用层事件（D-02 规避）

新建应用层 `FillReceived`（`xpr/use_cases/trading/events.py`，沿用 ADR-017），**禁止**扩展 domain `OrderFilled`（`order/events.py:49`）。冻结字段：

```python
@dataclass(frozen=True)
class FillReceived:
    fill: Fill
    reduce_only: bool
    exchange_order_id: ExchangeOrderId
    occurred_at: Timestamp
```

禁止 `avg_price` / `cumulative_qty` / `client_order_id`（属 adapter / reconciliation metadata，非最小应用契约）。语义：外部执行事实进入交易应用层，非 domain Order Aggregate 状态变化。

### Decision 4 — Fill 关联经 ExchangeOrderId / 应用层映射（D-01 规避）

`Fill`（`order/entities.py:32-63`）缺 `client_order_id`，核心语义已闭合（9 必填）。保持 domain 冻结；关联通过 `Fill.order_id: ExchangeOrderId` 在适配器层完成，或应用层维护 `clOrdId ↔ ordId` 关联表（`OrderCorrelationStore`）。**禁止**给 `Fill` 加字段。

### Decision 5 — Phase 拆分（A / B / C）

- **A（Foundation）**：expired 映射 + Private WS 基础设施（login / 订阅 / 解析 / 注入回调），**不接 `PositionTracker`**。
- **B（Fill Execution Flow）**：`fills` → `Fill` → `FillReceived` → `PositionTracker`（含新增 `update_from_fill` + 改造 `TradingEngine` 调用时序，替换当前 `on_fill_confirmed` 乐观调用 `engine.py:261,264`）。
- **C（Position Event Integration）**：`positions` → `PositionUpdated` + REST reconciliation + WS event。

与 ADR-022 §8 一致：Phase A Safety → Phase B Adapter Event Path → Phase C Position Consistency。

### Decision 6 — M12.3.2-A IN / EX 边界

IN：`xpr/adapters/okx/**`、`xpr/entry/bootstrap.py`、`xpr/use_cases/trading/events.py`、`xpr/use_cases/trading/**`（限事件消费 seam，禁改 `TradingEngine` 核心逻辑）、`tests/**`。  
EX（继续禁止）：`xpr/domain/**`、`xpr/use_cases/backtest/**`。  
延续 G-1（`git diff xpr/domain/` 空）/ G-2（`trading` 在 A 阶段保持空）。

## 后果（Consequences）

**正向**：
- 私有执行事件路径边界以 ADR 固化，B/C 实现有单一真相，范围可控。
- 三处 domain 风险全部以 adapter / application 层规避，严格保持 Domain Freeze，无需 ADR 例外。
- 独立私有 WS 客户端避免污染 public `MarketDataPort` 队列，符合单一职责。

**约束 / 负向**：
- M12.3.2-A 不接入 `PositionTracker`，意味着 A 阶段私有 WS 仅建立通道与解析，**未产生持仓状态变更**——属有意识的阶段拆分，非遗漏。
- `OBS-12.3.2-STATE-01` 悬而未决：若真实 OKX 对部分成交单推 `expired`，当前规避（仅 DTO 映射不经过状态机）可能使 `Order` 聚合状态与交易所不一致，待 B/C 结合 reconciliation 评估。

**与既有 ADR 关系**：
- ADR-022：本 ADR 在其 P1-1 / P1-2 / P1-3 与 §8 之上细化私有执行事件路径实现边界。
- ADR-017：应用层事件模式（含 `FillReceived` 落点）已既定。
- ADR-012：全部结论基于 M12.3.2 已证实缺口，无预测型设计。

## 参考（References）

- `docs/M12_3_2_ORDER_LIFECYCLE_EVIDENCE.md`（6 维只读证据 + Gaps Summary）
- `docs/M12_3_2_ORDER_LIFECYCLE_BOUNDARY.md`（M12.3.2-A Contract Freeze：§0~§10）
- `xpr/adapters/okx/dto.py:168-175,178,196,439`（`_ORDER_STATE_MAP` 缺 expired / 可复用解析函数）
- `xpr/adapters/okx/ws_client.py:128-129,176,318-319,429,448,453`（public WS 现状；private 须独立类）
- `xpr/domain/order/entities.py:32-63`（`Fill`，禁止加字段）
- `xpr/domain/order/events.py:49`（`OrderFilled`，禁止扩展）
- `xpr/domain/order/state_machine.py:57-63,97`（状态机出边，禁止改）
- `xpr/domain/order/value_objects.py:178`（`EXPIRED`，仅消费）
- `xpr/use_cases/trading/position_tracker.py:57`（`on_fill_confirmed`，B 阶段接 `FillReceived`）
- `xpr/use_cases/trading/engine.py:261,264`（当前乐观调用 `on_fill_confirmed`，B 阶段改造）
- `xpr/entry/bootstrap.py:294,307`（同作用域装配点）
- `xpr/infrastructure/config/schema.py:200`（`ws_private_url` 已存在未引用）
