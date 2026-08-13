# M12.3.2-C Position Event Integration — Boundary Contract Freeze

> 范围：**仅冻结 M12.3.2-C（Position Event Integration）**。  
> 性质：**Contract Freeze（doc-only）**，不修改任何 `xpr/` 生产代码（与 M12.2 / M12.3.2-A / M12.3.2-B 同纪律）。  
> 生成日期：2026-08-13。  
> 上游证据：`docs/M12_3_2_C_POSITION_EVENT_EVIDENCE.md`（只读取证，C-1~C-8 提交裁决）。  
> 上游裁决：M12.3.2-C Design Review（用户 ACCEPT，2026-08-13）。  
> 统领 ADR：`docs/adr/ADR-023-private-execution-event-boundary.md`（Private Execution Event Boundary，Decision 5 / Decision 6）。  
> **本冻结不新增 ADR-024**：C 阶段全部裁决均为 ADR-023 Decision 5（Phase C 明确 `positions → PositionUpdated + REST reconciliation + WS event`）与 Decision 6（IN/EX 边界）的契约级收紧，无新架构决策，依用户指示"不要为了形式重复 ADR-023"。  
> 目标：为 M12.3.2-C Implementation 提供单一契约真相；C 与 B 共享同一 ADR-023 统领。

---

## §0 Scope（本冻结覆盖什么）

M12.3.2 整体被证据拆为 A / B / C 三阶段（ADR-022 §8、ADR-023 Decision 5）。本冻结**仅冻结 M12.3.2-C** 的边界与契约：

**M12.3.2-C — Position Event Integration**
- `private WS positions` → 解析为 `Position`（`dto.okx_position_to_domain`，A 已落地，冻结不改）→ `PositionUpdated`（**本冻结新增应用层事件**）→ `PositionTracker.update_projection`（**本冻结新增方法，仅写 `_projections`**）→ `TradingEngine._process_position`（**本冻结新增 async 方法**）。
- 核心目标：闭环私有执行事件路径的最后一环——把 **OKX `positions` 快照**接入应用层，但**仅作为投影（projection）更新**，**绝不**驱动持仓生命周期（那属于 B 的 fill 语义）。

**不在本冻结内（前移交由 B / 既有实现）**：
- B 的 fill 流（`FillReceived` → `update_from_fill` → `PositionOpened/Closed`）：已落地并 CLOSED（m12-step12.3.2b-fill-execution-implementation-v1.0），C 不得改动（C-8）。
- REST reconciliation（`_reconcile_positions` / `_reconcile_position`）：M8 早已存在，C 仅复用、不扩张（C-6）。

---

## §1 Domain Freeze（重申，延续 M11 / M12.2 / M12.3.2-A / M12.3.2-B）

下列目录在 M12.3.2 全阶段（含 A/B/C）**保持冻结**，本冻结不得修改：

- `xpr/domain/**`
  - `account/position.py`（`Position` 实体，**只读零改**，C-7 / C-R1）。
  - `order/entities.py`（`Fill` 实体，B 已冻结不增字段）。
  - `order/events.py`（`OrderFilled` domain 事件，禁止扩展）。
  - `order/value_objects.py` / `order/state_machine.py`（B 已冻结）。
- `xpr/use_cases/backtest/**`

门禁延续 G-1（`git diff xpr/domain/` 空）/ C-INVARIANT-01/10（`use_cases/backtest/**` 空）。

---

## §2 PositionUpdated Application Event Contract（C 阶段新增）

- 定义位置：`xpr/use_cases/trading/events.py`（应用层，沿用 ADR-017 模式，与 `FillReceived` 同文件）。
- **禁止**扩展 `xpr/domain/account/position.py` 的 `Position` 实体（C-7 / C-R1），也**禁止**扩展 domain `OrderFilled` / `OrderPlaced` 等。
- **C 定稿冻结字段**（C-R7，最小契约）：

```python
@dataclass(frozen=True)
class PositionUpdated(DomainEvent):
    """持仓快照已接收（M12.3.2-C / ADR-023 Decision 5）。

    这是 OKX ``positions`` 私有频道推送的**快照事件**（snapshot），不是持仓
    生命周期事件（lifecycle event）。它仅把交易所当前持仓投影传入应用层，
    由 ``TradingEngine._process_position`` 驱动 ``PositionTracker.update_projection``，
    **绝不**触发 ``PositionOpened`` / ``PositionClosed``（C-INVARIANT-05 / C-R3）。

    注意：这是外部执行事实的"当前状态快照"进入交易应用层的事件，
    非 domain Position Aggregate 状态变化事件，故为 application event 而非
    domain event（ADR-017）。
    """

    position: Position      # domain Position：symbol/side/size/entry_price/margin/...
                            #   position.timestamp 已承载快照发生时间
```

- **禁止字段**：`avg_price` / `cumulative_qty` / `client_order_id` / `exchange_order_id`（属 OKX adapter / reconciliation metadata，非最小应用契约，C-R7）。
- 语义边界：**`PositionUpdated` 是快照事件，不是生命周期事件**（用户裁决明示）。因此 `positions` WS 路径**不得**出现 `PositionUpdated → PositionOpened / PositionClosed` 的推导链（见 §3 红线图、C-INVARIANT-05）。
- `__all__` 须登记 `"PositionUpdated"`。

---

## §3 PositionUpdated → Projection 调用边界（冻结，双轴隔离）

固定链路（adapter 同步 → 应用异步，与 B 同构）：

```text
OKXPrivateWebSocketClient (adapter)
   │
   │ on_position_update(Position)        # 同步回调（A 已冻结同步契约）
   ▼
injected single handler                  # 由 application/entry 层注入，private_ws 不知 TradingEngine
   │
   │ asyncio.create_task(engine._process_position(position))
   ▼
TradingEngine._process_position(position)   # [async]
   ├── PositionUpdated(position)         # 构造应用层快照事件
   ├── await _emit_event(PositionUpdated)# 经 EventStorePort 落地 + NotificationPort 推送
   └── position_tracker.update_projection(symbol, position)  # 仅写 _projections
```

**两条轴不可互相覆盖（C-2 核心边界，用户冻结级决策）**：

```text
B：真实 Fill
    ↓
PositionTracker._lifecycle
    ↓
PositionTransition
    ↓
PositionOpened / PositionClosed
```

```text
C：OKX positions snapshot
    ↓
PositionUpdated
    ↓
PositionTracker._projections
```

- WS `positions` 频道**只**更新投影（`_projections`），**绝不**改写 `_lifecycle`（C-2 方案 A / C-INVARIANT-04 否定项）。这避免证据 §3 C-R2 指出的实际问题：WS `flat` 快照不能把 B 阶段 `OPENING` 生命周期误重置成 `FLAT`。
- **adapter → application 单向**：`private_ws` 仅通过注入回调向外传递 `Position`；**禁止** `private_ws` 直接引用 `TradingEngine`（C-INVARIANT-07 / C-3 / C-R4）。
- **同步 → 异步桥接**：`private_ws` 保持 A 冻结的同步回调模型；由注入的 handler 用 `asyncio.create_task(...)` 转入 async 应用处理（`engine._process_position` 为 async，因 `_emit_event` 为 async），类比 B-2。

---

## §4 private_ws Position 传输与 Handler 注入（冻结 API）

基于 A 阶段已落地的 `OKXPrivateWebSocketClient`（`positions` 频道 A 已分发至 `on_position_update`，但当前为 noop）：

- **传输签名**：`on_position_update: Callable[[Position], None]`（A 阶段占位 `_noop`，C 阶段由 bootstrap 经 `set_position_handler` 注入真实处理器）。
  - `Position` 由 `okx_position_to_domain(row)` 产出（`dto.py`，A 冻结，完备不动）。
- **Handler 注入**：`OKXPrivateWebSocketClient.set_position_handler(cb: Callable[[Position], None])`（单一 handler + 生命周期）。注入点位于 `bootstrap.start()` 在 `engine` 构造之后（§7），禁止在 `connect()` 之前未注入即收消息导致丢事件（C-INVARIANT-08 / C-4 / C-R5）。
- **语义契约说明（C-3 收紧）**：`(Position,)` 是 C 阶段的 adapter→application 传输边界；**应用侧的权威契约是 `PositionUpdated`**。未来若需扩展字段，应扩展 `PositionUpdated` 而非追加 tuple 参数；本 Contract 冻结"不得为绕过而把 reconciliation metadata 塞进 domain `Position`"（C-INVARIANT-01）。
- 与 B 对称：`set_fill_handler` 已存在（B 落地）；C 新增 `set_position_handler`，二者互不干扰，均遵循"注入后 connect"与"不引用 TradingEngine"原则。

---

## §5 TradingEngine._process_position 契约（C 新增，快照≠生命周期）

- **新增 `TradingEngine._process_position(position: Position)`（async）**：
  - 构造 `PositionUpdated(position)` 并 `await _emit_event(...)`；
  - 调用 `position_tracker.update_projection(position.symbol, position)`；
  - **不得**调用 `update_from_fill` / `on_fill_confirmed`，**不得** emit `PositionOpened` / `PositionClosed`（C-5 / C-INVARIANT-05 / C-R3）。
- **既有的 REST reconciliation 不动（C-6 / C-9 / C-R8）**：
  - `engine._reconcile_positions()`（`engine.py:360-366`，启动后台对账，调 `account.get_all_positions()` → `position_tracker.reconcile(positions)`）保持原样。
  - `engine._reconcile_position(symbol)`（`engine.py:368-374`，per-signal 对账，调 `account.get_position(symbol)` → `position_tracker.reconcile_position(symbol, pos)`）保持原样。
  - C **不新增**周期性 REST 轮询，也不改造上述两个方法的语义。
- **`from xpr.domain.account.position import Position`** 在 `engine.py` 顶部新增（仅类型注解，不碰 domain）。

---

## §6 PositionTracker.update_projection 契约（C 新增，C-2 方案 A 落点）

- `xpr/use_cases/trading/position_tracker.py` 新增 `update_projection(symbol: Symbol, position: Position | None)`。
- **职责（C-2 方案 A / C-INVARIANT-03/04）**：仅更新 `_projections[symbol]`，**绝不**改写 `_lifecycle`。
  ```python
  def update_projection(
      self,
      symbol: Symbol,
      position: Position | None,
  ) -> None:
      self._projections[symbol] = position
  ```
- **核心约束（用户冻结级）**：**不得修改 `_lifecycle`**。WS `positions` 快照经此方法进入投影，与 B 由 fill 驱动的 `_lifecycle` 完全隔离，互不污染（C-R2 方案 A）。
- **投影查询不变**：既有 `get_projection(symbol)`（`position_tracker.py:77-79`）仍返回 `_projections[symbol]`，供应用层读取最新快照。
- **既有 `reconcile_position` / `reconcile` 不动**（C-9）：它们兼写 `_lifecycle` + `_projections`（真相源重置语义，属 REST reconciliation），C 不改造其实现，仅在 WS 路径改用 `update_projection` 以避免覆盖 B 的 `_lifecycle`。
- **`update_from_fill`（B 落地）不动**（C-8）：继续支配 `_lifecycle`，C 的 `update_projection` 与其职责分离。

---

## §7 Bootstrap 生命周期顺序（C-4 裁决，冻结启动/关闭对称）

在 B 已落地的 `bootstrap.start()` 私有 WS 装配之后，新增 position handler 注入（复用同一 `_on_private_fill` 模式）：

```text
bootstrap.start()
    ├── build adapters（含 private_ws，默认 noop 回调）
    ├── build engine
    ├── inject fill handler：private_ws.set_fill_handler(_on_private_fill)        # B 已落地
    ├── inject position handler：private_ws.set_position_handler(_on_private_position)  # C 新增
    ├── if okx_config.has_credentials():                                          # B-5/C-R6 守卫
    │       await private_ws.connect()
    │       await private_ws.subscribe_execution_events()
    └── （既有）engine.start() / strategy_runner.start()
```

- `_on_private_position` 包装：`asyncio.create_task(engine._process_position(position))`（同步回调 → async 应用处理，类比 B-2）。
- **先注入后连接（C-4 / C-INVARIANT-08）**：position handler 注入完成后再 `connect()` + `subscribe_execution_events()`（B 已对同一 `private_ws` 实例注入 fill handler，二者顺序一致），杜绝启动窗口丢事件。
- **PAPER 无凭证（C-R6）**：仅 `has_credentials()` 为 true 时连接订阅私有 WS；否则仅记录 warning（positions 流不可用），**不得导致 PAPER 启动失败**（与 B-5 同）。
- **对称生命周期**：`bootstrap._dispose_resources()`（A 已落地）统一关闭私有 WS，C 无需改动（position handler 随连接关闭自然失效）。

---

## §8 M12.3.2-C Design Review 裁决（用户 ACCEPT，2026-08-13）

| OBS | 裁决 | 最终要求 |
|-----|------|----------|
| **C-1 `PositionUpdated` 字段** | ACCEPT | `PositionUpdated(position: Position)`，最小应用层事件 |
| **C-2 WS 是否改写 `_lifecycle`** | ACCEPT（**方案 A**） | WS `positions` **不得改写 `_lifecycle`**；新增 `update_projection()`，仅更新 `_projections` |
| **C-3 `set_position_handler`** | ACCEPT | 单一注入点，private WS 不引用 `TradingEngine` |
| **C-4 bootstrap 接线顺序** | ACCEPT | 先注入 handler 再 `connect()` / `subscribe_execution_events()` |
| **C-5 `_process_position` 行为** | ACCEPT | `PositionUpdated` → `update_projection()`；**不得产生** `PositionOpened/Closed` |
| **C-6 REST reconciliation** | ACCEPT | 不扩张，复用既有 `_reconcile_positions` / `_reconcile_position` |
| **C-7 `Position` 实体** | ACCEPT | 只读，零修改 |
| **C-8 B 成交流** | ACCEPT | `_process_fill` / `FillReceived` / `update_from_fill` 不动 |

> **C-2 是本阶段最重要的边界（冻结级决策）**：用户明确"不应在 Implementation 阶段重新设计"。两条轴（B `_lifecycle` / C `_projections`）不可互相覆盖。

---

## §9 C-INVARIANT-01 ～ 10（冻结不变量）

| # | 不变量 |
|----|--------|
| **C-INVARIANT-01** | `domain Position` 实体零 diff（只读，C-7）。 |
| **C-INVARIANT-02** | OKX `positions` 私有频道必须产生一个 application-level `PositionUpdated`。 |
| **C-INVARIANT-03** | `PositionUpdated` 必须驱动 `PositionTracker.update_projection`（投影更新）。 |
| **C-INVARIANT-04** | `update_projection` **永不**改写 `_lifecycle`（C-2 方案 A 核心）。 |
| **C-INVARIANT-05** | `positions` 事件**绝不** emit `PositionOpened` / `PositionClosed`（快照 ≠ 生命周期）。 |
| **C-INVARIANT-06** | B 的 fill 流（`_process_fill` / `FillReceived` / `update_from_fill`）保持不变（C-8）。 |
| **C-INVARIANT-07** | Private WS adapter 不直接依赖 `TradingEngine`；经注入 callback/application seam 接入（C-3）。 |
| **C-INVARIANT-08** | position handler 必须在私有 WS `connect()` 之前注入（C-4）。 |
| **C-INVARIANT-09** | REST reconciliation 保持既有来源/重置路径，不新增轮询/机制（C-6 / C-9）。 |
| **C-INVARIANT-10** | `domain/**` 与 `use_cases/backtest/**` 保持零 diff（C-R1 / 延续 G-1）。 |

---

## §10 IN / EX / Forbidden / 实现顺序 / 验收标准

### 10.1 IN（允许改动）
```
xpr/use_cases/trading/events.py              # 新增 PositionUpdated 应用事件 + __all__ 登记
xpr/use_cases/trading/position_tracker.py    # 新增 update_projection（仅写 _projections）
xpr/use_cases/trading/engine.py              # 新增 _process_position(async)；顶部 import Position；_reconcile_* 不动
xpr/adapters/okx/private_ws.py               # 新增 set_position_handler；on_position_update 注入点（_handle_data 已分发，不动）
xpr/entry/bootstrap.py                       # start() 注入 position handler → 守卫下 connect/subscribe；dispose 复用 A
tests/**                                     # 单元/契约/集成测试
```

### 10.2 EX（继续禁止）
```
xpr/domain/**                                # G-1 / C-INVARIANT-01/10
xpr/use_cases/backtest/**                    # C-INVARIANT-10
```
延续：`git diff xpr/domain/ == empty`、`git diff xpr/use_cases/backtest/ == empty`。

### 10.3 Forbidden（M12.3.2-C 红线）
1. 禁止修改 `xpr/domain/**`（含 `Position` 加字段 / `OrderFilled` 扩展 / 状态机改动）。
2. 禁止修改 `xpr/use_cases/backtest/**`。
3. 禁止 WS `positions` 频道改写 `_lifecycle`（C-2 / C-INVARIANT-04）——**必须**经 `update_projection` 仅写 `_projections`。
4. 禁止 `positions` 事件 emit `PositionOpened` / `PositionClosed`（C-5 / C-INVARIANT-05）。
5. 禁止 `private_ws` 直接引用 `TradingEngine` 或调用 `engine.on_position_update(...)`（C-INVARIANT-07 / C-3）。
6. 禁止改造 B 的 fill 流（`_process_fill` / `FillReceived` / `update_from_fill`）（C-8 / C-INVARIANT-06）。
7. 禁止在 `connect()` 之前未注入 position handler（启动窗口丢事件，C-4 / C-INVARIANT-08）。
8. 禁止扩张 REST reconciliation（新增周期性轮询等，C-6 / C-INVARIANT-09）。
9. 禁止 `PositionUpdated` 携带 `avg_price` / `client_order_id` 等非最小契约字段（C-R7）。
10. 禁止触发 ADR 例外 / Domain Exception Review（C-R1~R8 全部以 adapter/application 层规避）。

### 10.4 M12.3.2-C 实现顺序（冻结，供 Implementation 单一真相）
```
Step 1  PositionUpdated 应用事件（events.py）：@dataclass(frozen=True) PositionUpdated(position)；__all__ 登记
   ↓
Step 2  private_ws.set_position_handler(cb) 注入 API（单一 handler + 生命周期，不引用 TradingEngine）；on_position_update 由构造 noop 改为可注入
   ↓
Step 3  PositionTracker.update_projection(symbol, position|None) → 仅写 _projections，不动 _lifecycle
   ↓
Step 4  TradingEngine._process_position(position) [async]：构造 PositionUpdated → emit → update_projection（绝不 emit 生命周期事件）
   ↓
Step 5  bootstrap.start() 注入 position handler → has_credentials() 守卫下 connect + subscribe_execution_events（与 fill handler 同序）；dispose 复用 A
   ↓
Step 6  单元/契约测试：PositionUpdated 契约 / set_position_handler / update_projection 仅写投影不动 _lifecycle / _process_position 不 emit 生命周期 / private_ws positions→注入处理器路由
   ↓
Step 7  Full Gate（ruff/mypy/import-linter/pytest/coverage/domain·backtest diff 空）
```
**暂不**：改造 B fill 流（C-INVARIANT-06）、扩张 REST reconciliation（C-INVARIANT-09）、扩展 domain `Position`（C-INVARIANT-01）。

### 10.5 验收标准（Implementation 完成门禁）
- `ruff check` = 0；`mypy --strict xpr` = 0；import-linter **4 KEPT**（Domain 无外依赖 / UseCases 仅依赖 domain+ports / Adapters 禁止 use_cases+entry / Ports 无技术依赖）。
- `pytest` 全量全绿（0 failure / 0 error）。
- 覆盖率 ≥ 90%。
- `git diff xpr/domain/` 空；`git diff xpr/use_cases/backtest/` 空（C-INVARIANT-01/10）。
- 新增测试证明：① `update_projection` 写入 `_projections` 且 `_lifecycle` 不变；② `_process_position` emit `PositionUpdated` 但**不** emit `PositionOpened/Closed`；③ WS `positions` 经 `set_position_handler` 路由到 `_process_position`。

### 10.6 关联与参考
- `docs/M12_3_2_C_POSITION_EVENT_EVIDENCE.md`（只读证据：8 seam + Domain 违规风险 C-R1~8 + OBS-C-1~8 + 测试影响）
- `docs/M12_3_2_B_FILL_EXECUTION_BOUNDARY.md`（M12.3.2-B Contract Freeze，`m12-step12.3.2b-fill-execution-contract-v1.0`）
- `docs/M12_3_2_ORDER_LIFECYCLE_BOUNDARY.md`（M12.3.2-A Contract Freeze）
- `docs/adr/ADR-022-execution-readiness-boundary.md`（执行就绪边界，Phase C 既定顺序 §8）
- `docs/adr/ADR-023-private-execution-event-boundary.md`（统领 ADR；Decision 5/6 被 C 收紧，未新增 ADR-024）
- `xpr/domain/account/position.py:25-56`（`Position`，只读零改，C-INVARIANT-01）
- `xpr/use_cases/trading/events.py:20-30,80-114`（`__all__` / `FillReceived` / `PositionOpened` / `PositionClosed`；C 新增 `PositionUpdated`）
- `xpr/use_cases/trading/position_tracker.py:69-71,77-79,93-126,128-147`（`_lifecycle` / `_projections` / `get_projection` / `update_from_fill` / `reconcile_position` / `reconcile`；C 新增 `update_projection`）
- `xpr/use_cases/trading/engine.py:272-303,360-374`（`_process_fill` B 落地不动 / `_reconcile_positions` / `_reconcile_position`；C 新增 `_process_position`）
- `xpr/adapters/okx/private_ws.py:114,452-454,458-468`（`on_position_update` noop / `_handle_data` positions 分支 / `set_fill_handler`；C 新增 `set_position_handler`）
- `xpr/entry/bootstrap.py:330-352`（`start()` fill handler 注入点；C 同序注入 position handler）
- `xpr/adapters/okx/dto.py:488-537`（`okx_position_to_domain`，A 冻结不改）
- 观察项：`OBS-12.3.2-STATE-01`（PARTIALLY_FILLED→EXPIRED 状态机出边，仍悬置）
