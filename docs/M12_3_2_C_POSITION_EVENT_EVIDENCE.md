# M12.3.2-C Position Event Integration — Evidence Review（只读）

- 阶段：M12.3.2-C（Phase C，ADR-023 Decision 5）
- 类型：**只读证据收集**（doc-only，未改动任何代码）
- 基线 tag：`m12-step12.3.2b-fill-execution-implementation-v1.0`（`005fd94`）
- 关联：`docs/adr/ADR-023-private-execution-event-boundary.md`（Decision 5 / Decision 6）、`docs/M12_3_2_B_FILL_EXECUTION_BOUNDARY.md`、`docs/M12_3_2_B_FILL_EXECUTION_EVIDENCE.md`

> 本文件仅取证，不得作为实现依据。实现前须走 **Design Review（用户裁决）→ Contract Freeze**。

---

## §0 范围与目的

M12.3.2-C 承接 B（Fill Execution Flow），闭环私有执行事件路径的最后一环：**`positions` 私有频道 → `PositionUpdated` 应用事件 + `PositionTracker` 投影更新 + REST reconciliation 接入**。

依据 ADR-023 Decision 5：

> **C（Position Event Integration）**：`positions` → `PositionUpdated` + REST reconciliation + WS event。

本阶段**严禁**：

1. 修改 `xpr/domain/**`（含 `Position` 实体加字段、`OrderFilled` 扩字段、状态机）；
2. 修改 `xpr/use_cases/backtest/**`；
3. 重新改造 B 的成交流（`_process_fill` / `update_from_fill` / `FillReceived` / `PositionTransition`）；
4. 把 `positions` 频道用于驱动 `PositionOpened` / `PositionClosed`（那属于 B 的 fill 语义，B-INVARIANT-07）。

---

## §1 当前真实代码状态（逐 seam，file:line 取自本回合实际读取）

### 1.1 适配器：`xpr/adapters/okx/private_ws.py`

- `:114` 构造参数 `on_position_update: Callable[[Position], None] = _noop`（A 阶段占位 noop）。
- `:452-454` `_handle_data` 已对 `positions` 频道分发：
  ```python
  elif channel == "positions":
      for row in rows:
          self._on_position_update(okx_position_to_domain(row))
  ```
- `:458-468` **仅有 `set_fill_handler`**，**没有 `set_position_handler`**（`on_position_update` 只能通过构造参数注入，不能在 `connect()` 前由 bootstrap 后续注入，与 B-4「先注入后连接」模式不对称）。
- 其余生命周期/重连/登录/订阅原语与 B 完全一致（C9 同构），**不改动**。

### 1.2 应用事件：`xpr/use_cases/trading/events.py`

- `:80-97` 已有 `FillReceived(fill, reduce_only)`（B 落地）。
- **无 `PositionUpdated` 应用事件**（C 新增点）。
- `PositionOpened` / `PositionClosed` 已存在（B 驱动，C 不得新增触发路径）。

### 1.3 持仓跟踪：`xpr/use_cases/trading/position_tracker.py`

- `:69-71` 持有 `_lifecycle: dict[Symbol, PositionLifecycle]` 与 `_projections: dict[Symbol, Position | None]`。
- `:77-79` `get_projection(symbol)` 返回 `Position | None`（投影查询）。
- `:128-135` `reconcile_position(symbol, position)` —— **关键**：此方法**同时改写 `_lifecycle` 与 `_projections`**：
  ```python
  if position is None or not position.is_open:
      self._lifecycle[symbol] = PositionLifecycle.FLAT
      self._projections[symbol] = position if (position is not None and position.size > 0) else None
  else:
      self._lifecycle[symbol] = PositionLifecycle.OPEN
      self._projections[symbol] = position
  ```
- `:137-147` `reconcile(positions)`（全量对账，清掉真相源中已不存在的持仓）。
- **B 的 `update_from_fill`（:93-126）改写的也是 `_lifecycle`**（经 `on_fill_confirmed`）。

> ⚠️ **核心张力（见 §3 C-R2）**：`_lifecycle` 当前被两条路径共同写入——B 的 fill 流 + 既有的 `reconcile_position`（REST 对账）。WS `positions` 频道若直接调用 `reconcile_position`，其快照会**覆盖** B 由 fill 推导的 `_lifecycle`（如 OPENING 等待首笔 fill 时，一条 flat 快照会把 `_lifecycle` 强制打回 FLAT，丢失开仓意图）。此即 C 必须裁决的设计点。

### 1.4 引擎：`xpr/use_cases/trading/engine.py`

- `:272-303` `_process_fill(fill, reduce_only)`（B 落地，emit `FillReceived` → `update_from_fill` → 仅真实跃迁 emit 生命周期事件）。**C 不改动**。
- `:360-366` `_reconcile_positions()`：启动异步对账，调 `account.get_all_positions()` → `position_tracker.reconcile(positions)`（**已有 REST reconciliation**）。
- `:368-374` `_reconcile_position(symbol)`：per-signal 对账，调 `account.get_position(symbol)` → `position_tracker.reconcile_position(symbol, pos)`（**已有 REST reconciliation**）。
- **无 `_process_position(position)` 方法**（C 新增点，类比 `_process_fill`）。
- `:17` 当前 `from xpr.domain.order.entities import Fill, Order` —— C 需额外 `from xpr.domain.account.position import Position`（仅类型注解，不碰 domain）。

### 1.5 入口：`xpr/entry/bootstrap.py`

- `:330-352` B 已注入 fill handler 并经 `set_fill_handler` 注册，随后 `has_credentials()` 守卫下 `connect()` + `subscribe_execution_events()`（B-4/B-5）。
- **无 position handler 注入**（C 新增点，复用同一 `set_*` + 连接守卫模式）。
- `:393-401` `_dispose_resources` 已统一关闭私有 WS（A 阶段），C 无需改动。

### 1.6 DTO：`xpr/adapters/okx/dto.py`

- `:488-537` `okx_position_to_domain(pos)` **已存在**，返回 `Position`，字段覆盖 `instId/pos/avgPx/lever/margin/upl/liqPx` 等（MAP-001 §4.2）。**C 不改动**（domain `Position` 只读，DTO 已完备）。

### 1.7 端口：`xpr/ports/account_port.py`

- `:33-50` `get_position` / `get_all_positions` / `get_account_summary` 已定义（REST reconciliation 真相源接口）。C 复用，不改动。

### 1.8 领域实体：`xpr/domain/account/position.py`（只读，禁止改）

- `:25-56` `Position` dataclass：`symbol/side/size/entry_price/margin/leverage/unrealized_pnl/liquidation_price/timestamp`，含 `is_open` 属性。
- C 仅将其作为 `PositionUpdated.position` 与投影值，**绝不新增字段**。

---

## §2 缺口分析（GAP）

| #   | 缺口                                    | 落点                                | 现状                                               |
| --- | ------------------------------------- | --------------------------------- | ------------------------------------------------ |
| G-1 | `PositionUpdated` 应用事件缺失              | `events.py`                       | 仅 `FillReceived` 存在                              |
| G-2 | `private_ws` 无 `set_position_handler` | `private_ws.py`                   | 仅 `set_fill_handler`；`on_position_update` 只能构造注入 |
| G-3 | `engine` 无 `_process_position`        | `engine.py`                       | 仅有 `_process_fill` 与 REST `_reconcile_*`         |
| G-4 | `bootstrap` 未注入 position handler      | `bootstrap.py`                    | 仅注入 fill handler                                 |
| G-5 | WS `positions` 频道未接入应用层               | `private_ws`+`engine`+`bootstrap` | 回调为 noop（A 阶段遗留）                                 |
| G-6 | `PositionTracker` 缺「仅更新投影」方法          | `position_tracker.py`             | 仅有 `reconcile_position`（兼写 `_lifecycle`）         |

---

## §3 Domain 违规风险与规避（C-R1~R8）

**C-R1（domain 边界）**：`PositionUpdated` 为应用层事件（`events.py`），`Position` 实体不改动。→ **零 domain 修改**，规避 D 类风险。

**C-R2（lifecycle vs projection 冲突 — 核心）**：`reconcile_position` 兼写 `_lifecycle`。若 WS `positions` 快照直接调它，会覆盖 B 的 fill 驱动 `_lifecycle`。

- 规避方案 **A（推荐）**：新增 `PositionTracker.update_projection(symbol, position)`，仅写 `_projections`、不动 `_lifecycle`。WS 频道走此方法；REST 对账（`reconcile`/`reconcile_position`）保持「真相源重置」语义不变。这样 `_lifecycle` 始终由 B 的 fill/order 事件驱动，`_projections` 由 position 快照驱动，职责分离、互不污染。
- 规避方案 B（简单但有风险）：WS 频道直接调 `reconcile_position`，兼写 `_lifecycle`。可能导致开仓窗口被 flat 快照打回，**不推荐**。

**C-R3（PositionUpdated ≠ 生命周期事件）**：`PositionUpdated` 为纯快照记录，**绝不** emit `PositionOpened`/`PositionClosed`（B-INVARIANT-07 已冻结）。生命周期事件仅由 B 的 fill 流驱动。

**C-R4（private_ws 不引用引擎）**：类比 B-INVARIANT-08 / B-3，新增 `set_position_handler(cb)`，单一处理器 + 生命周期，注入前不引用 `TradingEngine`。

**C-R5（先注入后连接）**：类比 B-4，bootstrap 须**先** `set_position_handler` **再** `connect()`，避免启动窗口丢事件。

**C-R6（has_credentials 守卫）**：类比 B-5，无凭证不连私有 WS（仅 warning），不阻断 PAPER 启动；连接失败须 try/except 韧性包裹。

**C-R7（`PositionUpdated` 字段）**：类比 ADR-023 Decision 3（应用事件最小字段），定稿 `PositionUpdated(position: Position)`。不增 `avg_price`/`client_order_id` 等（非最小契约）。`position.timestamp` 已承载发生时间。

**C-R8（不扩张 REST 对账范围）**：引擎已具备启动 `_reconcile_positions` + per-signal `_reconcile_position`（REST）。C 仅把 WS `positions` 频道接到**投影更新**，不新增周期性 REST 轮询（超出 B-INVARIANT-10 既定 C 边界，留待后续 Milestone）。

---

## §4 提交 Design Review 的 OBS

| OBS     | 议题                               | 推荐方案                                                                 |
| ------- | -------------------------------- | -------------------------------------------------------------------- |
| **C-1** | `PositionUpdated` 事件字段           | `{position: Position}`（最小契约，C-R7）                                    |
| **C-2** | WS `positions` 是否改写 `_lifecycle` | **否**：新增 `update_projection` 仅写 `_projections`（C-R2 方案 A）            |
| **C-3** | `set_position_handler` 是否存在      | 是，单一处理器、不引用引擎（C-R4）                                                  |
| **C-4** | bootstrap 接线顺序                   | 先注入 position handler 后 connect + `has_credentials` 守卫（C-R5/R6）       |
| **C-5** | `_process_position` 行为           | emit `PositionUpdated` → `update_projection`（**不** emit 生命周期事件，C-R3） |
| **C-6** | REST reconciliation 是否扩张         | 否，复用既有 `_reconcile_positions`/`_reconcile_position`（C-R8）            |
| **C-7** | `Position` 实体                    | 只读，零改动（C-R1）                                                         |
| **C-8** | B 成交流是否受影响                       | 否，`_process_fill`/`update_from_fill`/`FillReceived` 全不改（用户明示）        |

---

## §5 下一步

1. 用户就 **C-2（核心张力）** 与 C-1/C-3~C-8 裁决（采纳推荐 / 提出替代）。
2. 裁决后进入 **M12.3.2-C Contract Freeze**（doc-only）：产出 `M12_3_2_C_POSITION_EVENT_BOUNDARY.md`，冻结 `PositionUpdated` 字段、`update_projection` 契约、调用边界、B/C 衔接（不重复 ADR-023，除非需要 ADR-024），更新 CHANGELOG / MEMORY / 当日日志，tag `m12-step12.3.2c-position-event-contract-v1.0`。
3. 再进入 **M12.3.2-C Implementation**（严格按冻结顺序），tag `m12-step12.3.2c-position-event-implementation-v1.0`。

---

## §6 受影响的既有测试（实现期须同步）

- `tests/unit/adapters/okx/test_private_ws.py`：`:317-355` 已有 `positions` 分发测试（直接覆写 `client._on_position_update`）；实现期需补充 `set_position_handler` 契约测试 + `positions` → 注入处理器路由测试。
- `tests/unit/use_cases/trading/test_position_tracker.py`：`:36-70` 已有 `reconcile_*` 测试；实现期新增 `update_projection` 仅写投影、不动 `_lifecycle` 的测试。
- `tests/unit/use_cases/trading/test_engine.py`：`:306`/`:358-365` 已有 reconcile 相关测试（不受影响，C 不改 `_reconcile_*`）。
- `tests/unit/entry/conftest.py` / `tests/integration/test_paper_e2e.py`：B 已隔离私有 WS，C 复用同一隔离（如新增 position handler 注入，须确保 `network_isolated_okx` 不触发真实外网）。
