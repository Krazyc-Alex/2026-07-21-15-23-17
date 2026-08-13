# M12.4.1 Paper Trading — Scoped Evidence Review

> **性质**：只读盘点（No network · No code change · doc-only）
> **输入基线**：`m12-step12.3.2c-position-event-implementation-v1.0`（commit `f4ee792`）
> **下游**：M12.4.2 Paper Validation Plan Freeze（doc-only）
> **治理纪律**：Evidence（本轮）→ Design Review → Contract Freeze → Implementation（M12.4.3 起才允许真实 Demo 网络）
> **日期**：2026-08-13

---

## §0 目的与范围

M12.4 是一个 **Validation → Evidence → Readiness Decision** 里程碑，**不是功能开发里程碑**。本阶段（M12.4.1）仅做本地只读证据收集，目标是确认：

1. M12.3.1–C 已建立的执行链（`REST → Private WS → Fill → Position → Reconciliation → RuntimeMode/PAPER Gate`）在**代码层面**已具备在 OKX Demo 上闭环的条件；
2. 两个已冻结核心不变量在代码中真实成立：
   - **不变量 A**：`Order accepted ≠ Order filled`
   - **不变量 B**：`Fill → lifecycle` 与 `Position snapshot → projection` 双轴隔离
3. 为 M12.4.2 冻结提供**证据索引**与**待决问题清单**，而非直接动手。

**本轮边界（硬约束）**：
- 不发起任何真实网络请求（不连 OKX REST/WS）；
- 不修改任何源代码（含 `domain/**`、`use_cases/backtest/**`）；
- 不新增/修改测试；
- 仅产出本文档 + M12.4 DP/AC 草案（§5–§6）。

---

## §1 主闭环地图（真实 file:line）

```text
XPR (PAPER, simulated=1)
  │
  ├─ REST 下单/撤单 ─────────────── OKXRestClient (OrderPort+AccountPort)
  │     place_order / cancel_order / get_order*   [rest_client.py:278/318/383]
  │
  ├─ Private WS orders ──────────── OKXPrivateWebSocketClient
  │     subscribe_execution_events(orders,fills,positions) [private_ws.py:236]
  │
  ├─ Private WS fills ───────────── _handle_data → _on_fill(fill, reduce_only) [private_ws.py:451]
  │     → set_fill_handler (bootstrap.py:340)
  │     → asyncio.create_task(engine._process_fill) [bootstrap.py:335]
  │     → FillReceived → update_from_fill → PositionOpened/Closed [engine.py:274/290]
  │
  ├─ Private WS positions ───────── _handle_data → _on_position_update [private_ws.py:452]
  │     → set_position_handler (bootstrap.py:341)
  │     → asyncio.create_task(engine._process_position) [bootstrap.py:338]
  │     → PositionUpdated → update_projection (仅 _projections) [engine.py:307]
  │
  ├─ REST reconciliation ────────── _reconcile_positions (启动后台) [engine.py:132/382]
  │     → _reconcile_position → reconcile_position(写 _lifecycle+_projections) [engine.py:390 / position_tracker.py:146]
  │
  └─ RuntimeMode / PAPER Gate ──── RuntimeMode.PAPER → simulated=1
        → x-simulated-trading:1 头 [signer.py:109] ；LIVE C3 硬阻断 [bootstrap.py:119]
```

---

## §2 组件级证据

### §2.1 REST 下单 / 撤单（OrderPort）
- `OKXRestClient.place_order` [rest_client.py:278]：`asyncio.Lock` 串行化；构造请求体含 `clOrdId`/`reduceOnly`；响应经 `sCode` 分类。
- **关键**：下单成功返回 **`OrderStatus.SUBMITTED`**（由 `_build_order_from_request` 构造，[rest_client.py:108-123]，状态在 `:117` 固定为 `SUBMITTED`）——**不返回 FILLED**。下单接受 ≠ 成交，不变量 A 在 REST 层成立。
- `cancel_order` [rest_client.py:318]：撤单后回填 `CANCELLED`；`get_order` 失败静默降级。
- `get_order` / `get_active_orders` [rest_client.py:383/395]：`okx_order_to_domain` 解析（供对账/状态查询）。
- 错误统一经 `Result[T, AdapterError]`（C8）；网络/5xx/429 走指数退避重试（≤3，[rest_client.py:79/182/223]）。

### §2.2 Private WS（orders / fills / positions）
- 订阅：`subscribe_execution_events` 订阅 `orders`/`fills`/`positions` 三频道 [private_ws.py:236-242]（`positions` 带 `instType=SWAP`）。
- **fills 分发**：`_handle_data` → `self._on_fill(fill, reduce_only)` [private_ws.py:451]（reduce_only 来自 OKX raw fill）。
- **positions 分发**：`self._on_position_update(okx_position_to_domain(row))` [private_ws.py:452-454]。
- **注入式回调**：`set_fill_handler` [private_ws.py:458] / `set_position_handler` [private_ws.py:470]，均要求 **connect 前注入**，避免启动窗口丢事件（C-4）。
- **登录**：`_open_once` → `has_credentials()` 时 `_authenticate_raw()` [private_ws.py:323-324]（Demo 私有 WS 登录已实现）。
- **断线重连**：`_lifecycle` supervisor 循环，指数退避（基数 1.0s，上限 `_RECONNECT_CAP`，最多 5 次）[private_ws.py:272-306]；重连后**恢复既有订阅** `_subscriptions` [private_ws.py:326-327]。

### §2.3 Position / 双轴
- `PositionTracker` 双存储：`_lifecycle`（生命周期）[position_tracker.py:70] / `_projections`（快照投影）[position_tracker.py:71]。
- `update_projection` [position_tracker.py:81-97]：**仅写 `_projections`，绝不改写 `_lifecycle`**（C-2 方案 A，C-INVARIANT-03/04 落点）。
- `reconcile_position` [position_tracker.py:146-153]：REST 对账**双写** `_lifecycle`+`_projections`（属 B 的 reconciliation 路径，不在 WS positions 轴）。
- `get_state` / `get_projection` [position_tracker.py:73/77]：分别读两轴。

### §2.4 Engine（Fill→lifecycle / Position→projection）
- `_process_fill` [engine.py:274]：构造 `FillReceived`（emit）→ `update_from_fill` → **仅真实跃迁** emit `PositionOpened`/`PositionClosed`（三态 `PositionTransition`，B-INVARIANT-07：非每笔 partial 镜像）。
- `_process_position` [engine.py:307-318]：**绝不** `update_from_fill`、**绝不** emit `PositionOpened/Closed`（C-5 / C-INVARIANT-05）。
- `_reconcile_positions` 启动后台任务 [engine.py:132]，逐标的 `_reconcile_position` [engine.py:390]。
- `on_signal` 下单意图后 `await self._reconcile_position(intent.symbol)` [engine.py:248]（REST 对账兜底）。

### §2.5 RuntimeMode / PAPER Gate（资金安全）
- `RuntimeMode.PAPER` [environment.py:32]：模拟盘。
- `factory._derive_simulated`：仅 `LIVE→0`，其余（含 `PAPER`）→`1` [factory.py:63-74]；经 `model_copy` 派生，**不污染** 入参。
- `signer` 模拟盘下附加 `x-simulated-trading: 1` 头 [signer.py:109-111]（ADR-022 P0-2，M12.3.1 打通 dead end）。
- **LIVE C3 安全门禁**：`RuntimeMode.LIVE` 下若任一支撑端口为占位适配器则启动前即拒绝 [bootstrap.py:86-135]（无网络副作用、无资源泄漏）。
- `PAPER` 不受 LIVE 门禁约束（门禁仅针对 LIVE）。

### §2.6 启动接线 / 凭证缺失安全行为
- `bootstrap.start()` 在 `connect()` **之前**注入 `set_fill_handler`+`set_position_handler` [bootstrap.py:340-341]。
- `has_credentials()` 守卫 [bootstrap.py:345]：
  - 有凭证 → `connect()` + `subscribe_execution_events()` [bootstrap.py:347-348]，失败仅 `warning` 不阻断（B-5 韧性）。
  - **无凭证 → 仅 warning，不连接私有 WS，绝不阻断 PAPER 启动** [bootstrap.py:354-357]。
- → 满足 "Paper 凭证缺失时的安全行为" AC（fail-safe，不联网、不崩）。

### §2.7 现有测试覆盖
- `tests/integration/test_paper_e2e.py`：**mock 网络**下验证 PAPER 三端口注册 + `simulated==1` + 启动唯一网络握手=私有 WS（`brokerId=okxpaper`）+ 无真实下单。
- `tests/integration/test_live_dry_run.py`：LIVE dry-run 凭证门（不进入 `start()`）。
- `tests/unit/.../test_fill_flow.py`、`test_position_event.py`：B/C 单元契约（mock 事件流）。
- **缺口**：**无任何真实联网验证**（REST/WS 均为 mock 或隔离）。M12.4.3 将填补此缺口（首个真实 Demo 网络验证）。

---

## §3 两个已冻结不变量的代码级确认

| 不变量 | 代码落点 | 结论 |
| --- | --- | --- |
| **A：Order accepted ≠ Order filled** | `place_order`→`SUBMITTED`（[rest_client.py:117]）；成交仅由 WS fills→`_process_fill`→`update_from_fill` 驱动（[engine.py:274]） | ✅ 代码层面成立 |
| **B：Fill→lifecycle / Position snapshot→projection** | `update_from_fill` 写 `_lifecycle`（B）；`update_projection` 仅写 `_projections`（C，[position_tracker.py:81-97]）；`_process_position` 不 emit 生命周期（[engine.py:317]） | ✅ 代码层面成立（双轴隔离） |

---

## §4 现有覆盖缺口（待 M12.4.3 真实验证）

| # | 缺口 | 现状 | M12.4.3 验证方式 |
| --- | --- | --- | --- |
| G-1 | 真实 REST 下单/撤单 | 仅 mock | Demo 实单（simulated） |
| G-2 | Demo 私有 WS 登录 | 代码实现 `_authenticate_raw`，未联网验证 | 观察登录成功 |
| G-3 | orders/fills/positions 真实接收 | 仅单元测试 | 观测三频道推送 |
| G-4 | Fill 生命周期闭环 | 单元契约通过 | 观测 PositionOpened/Closed |
| G-5 | Position projection 更新 | 单元契约通过 | 观测 `_projections` 变化 |
| G-6 | REST ↔ WS 一致性 | reconcile 路径存在，未跨源比对 | 比对 WS 持仓 vs REST 对账 |
| G-7 | 断线重连 | 代码逻辑存在（[private_ws.py:272]） | 主动断开验证重订阅 |
| G-8 | 重复 Fill/重复事件 | **未显式去重**（见 OBS-7） | 观测重复推送处理 |
| G-9 | 超时/网络异常 | 重试/退避逻辑存在 | 模拟弱网 |
| G-10 | 进程启动/关闭 | e2e 启动验证；关闭 C9 统一释放 | 启停循环 |
| G-11 | Paper 凭证缺失安全行为 | 代码守卫存在（[bootstrap.py:354]） | 无凭证启动观测 warning |

---

## §5 M12.4 定义目的（DP 草案）

**M12.4 — Paper Trading Validation / Readiness Review**

> 在 OKX Demo（simulated）环境上，**端到端验证** M12.3.1–C 已建立的私有执行事件闭环（orders / fills / positions → application layer → trading layer），并基于证据产出 **PAPER READY / PAPER NOT READY** 准入裁决，作为是否进入 Small Live（M12 后续 / D6 决策）的前置条件。

**非目标**：
- 不新增交易功能 / 策略逻辑；
- 不修改 Domain；
- 不因非阻断观察项误判整体准入。

---

## §6 M12.4 验收标准（AC 草案）

> 每条 AC 须区分结果性质：**CODE DEFECT（代码缺陷）** / **ENV ISSUE（Demo 环境问题）** / **P2 GAP（尚未实现的 P2 能力）**，避免误判。

| AC | 验收项 | 证据来源（本文档） | 预期结果 |
| --- | --- | --- | --- |
| AC-1 | REST 下单/撤单验证 | §2.1 / G-1 | Demo 模拟盘成功下单+撤单，返回 `SUBMITTED`→状态流转 |
| AC-2 | Demo 私有 WS 登录 | §2.2 / G-2 | `_authenticate_raw` 成功，登录后收到推送 |
| AC-3 | orders/fills/positions 接收 | §2.2 / G-3 | 三频道均收到真实推送 |
| AC-4 | Fill 生命周期闭环 | §2.4 / G-4 | WS fill → `PositionOpened`/`PositionClosed` 正确跃迁 |
| AC-5 | Position projection 更新 | §2.3 / G-5 | `positions` 快照 → `_projections` 更新，不触 `_lifecycle` |
| AC-6 | REST ↔ WS 一致性 | §2.4 / G-6 | WS 持仓与 REST 对账无矛盾 |
| AC-7 | 断线重连 | §2.2 / G-7 | 断开后指数退避重连 + 重订阅成功 |
| AC-8 | 重复 Fill/重复事件 | OBS-7 / G-8 | 观测重复推送；若存在重复跃迁→**待判定缺陷/环境** |
| AC-9 | 超时/网络异常 | §2.1/§2.2 / G-9 | 重试/退避/韧性不崩 |
| AC-10 | 进程启动/关闭 | §2.6 / G-10 | 启停干净，C9 统一释放 |
| AC-11 | Paper 凭证缺失安全行为 | §2.6 / G-11 | 无凭证仅 warning，不联网不崩 |

**准入裁决**：AC-1~11 **全部 PASS（且无非阻断 CODE DEFECT）** → **PAPER READY**；任一 CODE DEFECT 阻断 → **PAPER NOT READY**（进入 M12.4.4 Gap Fix）；ENV ISSUE / P2 GAP 单列，不阻塞整体准入但须记录。

---

## §7 待 M12.4.2 冻结解决的待决问题

1. **OBS-1（OKX Demo 端点）**：OKX 模拟盘**非独立 host**，而是生产 host + `x-simulated-trading:1` 头（[signer.py:109]）。验证 M12.4.3 须确认 `rest_url`/`ws_private_url` 配置指向生产 host 且 simulated=1——**需在 Freeze 文档明确 Demo 接入姿势**（避免误配成独立 demo 子域）。
2. **OBS-2（M12.3.1 Safety Gate 文档缺失）**：`docs/` 下无 `M12_3_1_*` 文档（仅代码 + tag `m12-step12.3.1-safety-gate-v1.0`）。M12.4.2 应引用该安全门为 PAPER 准入的**前置硬约束**（LIVE 永不可达）。
3. **OBS-3（认证/密钥）**：M12.4.3 需真实 OKX Demo API Key/Secret/Passphrase（经 `XPR_OKX__API_*` 注入，不落盘）。Freeze 须明确凭证来源与最小权限（仅 simulated 交易权限）。
4. **OBS-4（验证编排）**：现有测试全为 mock。M12.4.3 需要一个**可重复、可隔离、可回滚**的真实 Demo 验证 harness（建议 integration 标记 + 真实凭证 fixture + 明确超时与清理），不应污染单元/CI 默认门禁。
5. **OBS-5（重复事件去重）**：`_process_fill` 未显式按 `billId`/订单去重（OBS-7）。Freeze 须决定：M12.4.3 观测后，若确认重复跃迁为 CODE DEFECT 则纳入 M12.4.4；否则记录为 ENV/P2。
6. **OBS-6（对账 vs WS 权威）**：`reconcile_position` 双写 `_lifecycle`（§2.3）与 WS fills 驱动 `_lifecycle` 并存。须确认二者在 Demo 下不冲突（Freeze 明确"WS 为成交权威、REST 为兜底/校正"职责划分）。
7. **OBS-7（重复 Fill 处理）**：见 OBS-5。当前代码层面**未实现去重**，属潜在 GAP，须在 M12.4.3 实测判定性质。
8. **OBS-8（P2 能力识别）**：如需要"部分成交聚合视图""持仓 PnL 实时刷新"等，若 Demo 验证暴露则归类为 P2 GAP，不阻塞 PAPER READY。

---

## §8 证据索引（OBS）

| OBS | 主题 | 位置 |
| --- | --- | --- |
| OBS-1 | OKX Demo = 生产 host + simulated 头 | signer.py:109-111 / factory.py:63-74 |
| OBS-2 | M12.3.1 Safety Gate 文档缺失（代码+tag 在） | bootstrap.py:86-135 / tag `m12-step12.3.1-safety-gate-v1.0` |
| OBS-3 | 凭证经 `XPR_OKX__API_*` 注入 | bootstrap.py:345 / signer |
| OBS-4 | 现有验证全 mock，无真实联网 harness | test_paper_e2e.py / test_live_dry_run.py |
| OBS-5 | 重连恢复订阅逻辑存在 | private_ws.py:272-327 |
| OBS-6 | reconcile 双写 vs WS 单写职责并存 | position_tracker.py:81-97 / 146-153 |
| OBS-7 | 重复 Fill 未显式去重 | engine.py:274 / position_tracker.update_from_fill |
| OBS-8 | P2 能力识别框架 | §7 OBS-8 |

---

## §9 结论（M12.4.1）

- M12.3.1–C 执行链在**代码层面已完整具备** OKX Demo 闭环条件；两个核心不变量（A/B）在代码中真实成立。
- **无任何阻断性代码缺陷**在只读盘点中被发现；发现 1 个潜在 GAP（OBS-7 重复 Fill 去重）与若干待 Freeze 澄清项（OBS-1~6,8）。
- 本轮**未联网、未改码、未改测**，严格遵守 M12.4.1 边界。
- **下一步**：M12.4.2 Paper Validation Plan Freeze（doc-only）——基于本文档 §5–§7 冻结 DP/AC、Demo 接入姿势、凭证策略、验证 harness 形态、OBS-1~8 处置口径，再进入 M12.4.3 真实 Demo 验证。

> **冻结级纪律提醒**：M12.4.3 之前**不得**发起任何真实 OKX 网络请求；M12.4.4 仅处理 M12.4.3 **已证实**的问题（证据驱动，ADR-012），禁止预测型设计。
