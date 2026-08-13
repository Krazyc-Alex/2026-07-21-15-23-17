# M12.4.2 Paper Trading — Validation Plan Contract Freeze

> **性质**：doc-only 契约/准入冻结（No network · No production-code change · No new feature）
> **输入基线**：`M12_4_1_PAPER_TRADING_SCOPED_EVIDENCE.md`（commit `f3d068a`）
> **下游**：M12.4.3 Real OKX Demo Validation（首个允许真实网络的阶段）
> **治理纪律**：Validation → Evidence → Readiness Decision（**非** M12.3.2 的 Implementation 模式）
> **硬门禁（冻结级）**：M12.4.2 与 M12.4.1 一样，**零真实 OKX 网络请求**。真实 Demo 仅允许进入 M12.4.3。

---

## §0 本冻结文档的目标与边界

M12.4.2 **只冻结"怎么验证、什么算通过、什么算失败"**，不开始真实 Demo 网络调用，不修改生产代码，不新增功能，不新增架构 ADR。

本阶段把 M12.4.1 §5–§7 的草案与待决项（OBS-1~8）转化为**可执行的冻结契约**：

- 冻结 **Validation Boundary**（验证边界）
- 冻结 **OKX Demo 接入姿势**
- 冻结 **Credential Boundary**（凭证边界）
- 冻结 **Real-Demo Harness Boundary**（真实验证工具边界）
- 冻结 **AC-1 ~ AC-11** 与判定状态分类
- 冻结 **P0/P1 准入裁决规则**
- 冻结 **OBS-6 三路径职责验证原则**（禁止预先重构）
- 冻结 **M12.4.3 验证顺序**（最小闭环优先）
- 冻结 **M12.4.4 进入条件**（证据驱动分类）
- 冻结 **PAPER 准入结论形态**（`PAPER READY` / `PAPER NOT READY`）

引用既有治理资产（不新建 ADR）：

- **ADR-022**：模拟盘路由隔离（`x-simulated-trading:1`，P0-2）——Demo 接入姿势的架构依据。
- **ADR-012**：Evidence-driven Refactoring——OBS-7 / OBS-6 一律"先证据、后判定、再修复"，禁止预测型设计。
- **M12.3.1 Safety Gate**（代码 + tag `m12-step12.3.1-safety-gate-v1.0`）：LIVE C3 硬阻断 + 模拟盘路由头。作为 PAPER 准入的**前置硬约束**被本冻结文档引用（OBS-2：其 `docs/` 文档缺失，但代码与 tag 有效性已被 M12.4.1 确认）。

---

## §1 Validation Boundary（验证边界）

```text
M12.4.2
    │
    ├── Freeze Validation Plan
    ├── Freeze Demo Access Method
    ├── Freeze Credential Boundary
    ├── Freeze Real-Demo Harness Boundary
    ├── Freeze AC-1 ~ AC-11
    └── Freeze OBS Classification Rules
             │
             ▼
M12.4.3 Real OKX Demo Validation   ← 唯一允许真实网络的阶段
```

**M12.4.2 明确不做什么**：

- 不发起任何真实 OKX REST / WebSocket 请求。
- 不修改 `xpr/**` 生产代码（domain / use_cases / adapters / entry 一律零改）。
- 不新增功能、不扩展契约、不引入去重/重试等新机制。
- 不新增 ADR。

M12.4.2 的产物**仅是本冻结文档**（+ CHANGELOG / 日志），经 commit + tag 后，真实网络验证才被授权启动。

---

## §2 OKX Demo 接入姿势（冻结）

基于 M12.4.1 OBS-1（signer.py:109-111、factory.py:63-74）冻结：

```text
OKX Production API Host
        │
        ├── REST          (rest_url = 生产 host)
        │
        └── Private WS    (ws_private_url = 生产 host)
                 │
                 ▼
        x-simulated-trading: 1   ← ADR-022 P0-2，由 OKXSigner 在 simulated=1 时附加
```

**冻结规则**：

1. M12.4.3 **禁止自行假设或切换到所谓"独立 Demo Host"**。OKX 模拟盘 = 生产 API host + `x-simulated-trading:1` 请求头，不存在独立 demo 子域。
2. `simulated` 必须由配置显式置 1；`OKXSigner._simulated == 1` 时（signer.py:110-111）才附加模拟盘头。
3. **Harness 启动前必须打印/记录（审计四要素，不得打印 secret）**：
   - `RuntimeMode = PAPER`
   - `simulated trading = 1`
   - `REST endpoint`（host，不含凭证）
   - `Private WS endpoint`（host，不含凭证）
   - `API credential presence = YES/NO`（**仅记录存在性，绝不打印 key/secret/passphrase**）

---

## §3 Credential Boundary（凭证边界）

基于 M12.4.1 OBS-3（bootstrap.py:345、signer）冻结：

```text
Environment / secure runtime injection
        │
        ▼
XPR_OKX__API_*   (API_KEY / SECRET / PASSPHRASE)
        │
        ▼
Config / SecretProvider
        │
        ▼
OKX Adapter (signer / rest_client / private_ws)
```

**冻结规则（硬性禁止）**：

- ❌ `.env` 提交到 Git。
- ❌ 凭证写入测试 fixture / harness 源码。
- ❌ 凭证写入日志 / 证据文档。
- ❌ 凭证硬编码于任何源码。
- ❌ 使用 **LIVE 权限**凭证执行 M12.4.3。
- ❌ 凭证在磁盘持久化（仅环境变量 / 安全运行时注入，进程退出即失效）。

**授权规则**：

- M12.4.3 的真实网络测试**只能使用具备 simulated 交易权限的 OKX API 凭证**。
- 验证结束**必须失效 / 撤销 / 移除**该凭证（轮换或删除环境变量），不留可重用凭据。
- 凭证注入路径：`XPR_OKX__API_KEY` / `XPR_OKX__API_SECRET` / `XPR_OKX__API_PASSPHRASE`（与现有 bootstrap 注入一致）。

---

## §4 Real-Demo Harness Boundary（真实验证工具边界）

基于 M12.4.1 OBS-4 冻结。核心原则：

> **M12.4.3 Harness 是验证工具，不是生产架构的一部分。**

**允许新增**（隔离目录）：

```text
tests/integration/paper_real/     ← 或等价隔离目录
```

**必须满足的冻结约束**：

1. 默认 `pytest` **不执行**该目录。
2. 必须**显式 opt-in**（如 `--paper-real` 标记 / 环境变量开关）。
3. **无凭证时直接 SKIP / 拒绝执行**（BLOCKED，不报错退出非零）。
4. `RuntimeMode` 必须是 `PAPER`。
5. `simulated` header 必须为 `1`。
6. **禁止 LIVE**（任何 LIVE 路径触发即硬失败）。
7. 测试结束执行**订单/持仓清理**（撤单 + 平掉验证产生的持仓）。
8. 超时必须 **fail-safe**（超时即判定该 AC 为 `ENV ISSUE` 或 `BLOCKED`，不挂起）。
9. WS 必须**正常关闭**（C9 生命周期统一释放）。
10. **不修改**现有 unit / integration mock 测试。
11. **不污染 CI 默认 Gate**（默认 `pytest` 仍为零网络、全绿）。

**关键红线**：不得为真实 Demo 测试把默认 `pytest` 变成联网测试。默认门禁保持纯本地、零网络。

---

## §5 AC-1 ~ AC-11 与判定状态分类（冻结）

M12.4.1 §6 的 AC 草案直接作为主体冻结。每项 AC 的**结果状态**限定为以下五种之一：

| 状态           | 含义                                        |
| ------------ | ----------------------------------------- |
| `PASS`       | 验证成功，行为符合冻结契约                            |
| `CODE DEFECT`| 代码行为违反冻结契约（须进入 M12.4.4 修复）                |
| `ENV ISSUE`  | OKX Demo / 网络 / 凭证 / 外部环境导致无法完成（不改代码，仅记录） |
| `P2 GAP`     | 当前契约未要求的能力缺失（记录，不阻断准入）                  |
| `BLOCKED`    | 前置条件不足，无法安全验证（如缺凭证、LIVE 被拒）            |

### §5.1 AC 清单（冻结）

| AC     | 验证项                          | 来源              | 冻结判定要点                                              |
| ------ | ----------------------------- | --------------- | --------------------------------------------------- |
| AC-1   | REST 下单 / 撤单                 | §2.1 / OBS-3    | 模拟盘成功下单（返回 `SUBMITTED`）+ 撤单；不变量 A 成立               |
| AC-2   | Demo 私有 WS 登录                | §2.2 / OBS-2    | `_authenticate_raw` 成功，登录后收到推送                         |
| AC-3   | orders / fills / positions 接收 | §2.2 / OBS-4    | 三频道均收到真实推送                                         |
| AC-4   | Fill 生命周期闭环                 | §2.4 / OBS-6    | WS fill → `PositionOpened`/`PositionClosed` 正确跃迁           |
| AC-5   | Position projection 更新         | §2.3 / OBS-6    | `positions` 快照 → `_projections` 更新，**不触 `_lifecycle`**         |
| AC-6   | REST ↔ WS 一致性                | §2.4 / OBS-6    | WS 持仓与 REST 对账无矛盾                                     |
| AC-7   | 断线重连                        | §2.2 / OBS-5    | 断开后指数退避重连 + 重订阅成功                                  |
| AC-8   | 重复 Fill / 重复事件              | OBS-7 / OBS-5   | **特例**（见 §6），不要求预实现去重，按决策树分类                         |
| AC-9   | 超时 / 网络异常                  | §2.1 / §2.2     | 重试 / 退避 / 韧性不崩                                       |
| AC-10  | 进程启动 / 关闭                  | §2.6 / OBS-2    | 启停干净，C9 统一释放；无凭证仅 warning 不联网                      |
| AC-11  | Paper 凭证缺失安全行为             | §2.6 / OBS-3    | 无凭证仅 warning，不联网不崩（与 AC-10 安全行为一致）                    |

### §5.2 P0 / P1 准入裁决（冻结）

**P0/P1 = AC-1、AC-2、AC-3、AC-4、AC-5、AC-6、AC-7、AC-9、AC-10、AC-11**（即除 AC-8 外的全部）。

裁决规则（冻结）：

- 上述 **10 项必须全部达到 `PASS`**，**或**每一项明确证明为 `ENV ISSUE` 且**不属于代码缺陷**（即非 `CODE DEFECT`）。
- 任一 P0/P1 项为 `CODE DEFECT` → 直接 `PAPER NOT READY`，进入 M12.4.4 Gap Fix。
- 任一 P0/P1 项为 `BLOCKED` → 视为未达成，须先解除阻塞（如补凭证）再判定，不得直接判定 READY。

---

## §6 AC-8 重复事件（冻结决策树，禁止预先实现去重）

基于 M12.4.1 OBS-5 / OBS-7（engine.py:274、`_process_fill` 未显式按 `billId` 去重）。遵循 **ADR-012 Evidence-driven Refactoring**：

> **不在 M12.4.2 / M12.4.3 预先实现去重逻辑。** 先观测真实 Demo 行为，再分类。

```text
观察真实 Demo 行为（AC-8）
        │
        ├── 正常推送，无重复                       → PASS
        │
        ├── 重复推送但系统幂等（无错误 lifecycle）     → PASS
        │
        ├── 重复推送导致错误 lifecycle 跃迁          → CODE DEFECT（进入 M12.4.4）
        │
        └── 外部异常导致无法判断                     → ENV ISSUE（记录，不改码）
```

AC-8 **不计入 P0/P1 的"必须 PASS"硬约束**（因其性质待定），但**必须给出明确分类**（PASS / CODE DEFECT / ENV ISSUE）。若分类为 `CODE DEFECT`，则整体 `PAPER NOT READY`。

---

## §7 OBS-6 三路径职责验证原则（冻结，禁止预先重构）

M12.4.1 OBS-6 指出三条路径并存：

```text
WS fills        → update_from_fill   → _lifecycle        （成交生命周期主来源）
REST reconcile  → reconcile_position → _lifecycle + _projections（既有校正/兜底）
WS positions    → update_projection  → _projections      （交易所持仓快照投影）
```

**冻结验证原则**：

> **WS Fill 是成交生命周期的主要事件来源；REST reconciliation 是既有校正/兜底路径；WS positions 是交易所持仓快照投影路径。**

M12.4.3 **不是要重新设计这三条路径**，而是验证现有职责在真实 Demo 下是否产生冲突（尤其 `reconcile_position` 双写 `_lifecycle` 与 WS fills 单写 `_lifecycle` 是否冲突、WS positions 是否误触 `_lifecycle`）。

**冻结红线**：

- **不能因为"现在看起来可能冲突"就在 M12.4.2 / M12.4.3 预先重构。**
- 仅当 M12.4.3 **真实 Demo 证明三者存在实际冲突** → 才进入 M12.4.4（证据驱动修复）。
- 这直接对应 AC-4 / AC-5 / AC-6 的验证，是 OBS-6 的落地判据。

---

## §8 M12.4.3 验证顺序（冻结，最小闭环优先）

基于 M12.4.1 §2 组件级证据，冻结为 17 步。**先完成最小订单闭环，再做异常场景**——基础认证/下单失败会使后续失败失去诊断价值。

```text
1.  Preflight Safety Gate        （LIVE C3 硬阻断在生效；RuntimeMode=PAPER；simulated=1）[OBS-2]
2.  PAPER + simulated=1 确认      （审计四要素打印，无 secret）                  [§2]
3.  Credential validation        （XPR_OKX__API_* 存在性 + simulated 权限）       [§3]
4.  Private WS login             （_authenticate_raw 成功）                    [AC-2]
5.  Subscribe orders/fills/positions                                      [AC-3]
6.  REST place order             （返回 SUBMITTED，不变量 A）                   [AC-1]
7.  orders observation           （订单状态推送）                              [AC-3]
8.  fill observation             （成交推送）                                 [AC-3]
9.  Position lifecycle observation（PositionOpened/Closed 正确跃迁）          [AC-4]
10. positions projection observation（_projections 更新，不触 _lifecycle）      [AC-5]
11. REST reconciliation comparison（WS 持仓 vs REST 对账）                  [AC-6]
12. cancel / cleanup             （撤单 + 平掉验证持仓）                        [AC-1/§4.7]
13. WS reconnect validation      （断线重连 + 重订阅）                         [AC-7]
14. duplicate-event observation  （重复推送观测，按 §6 决策树分类）              [AC-8]
15. shutdown                     （C9 统一释放，干净退出）                      [AC-10]
16. Evidence package            （原始推送日志 / 状态快照 / 判定表）             [§9]
17. AC classification           （AC-1~11 五项状态分类 + P0/P1 裁决）           [§5]
```

**治理要点**：步骤 1–12 为最小闭环（必须先行通过，才有诊断价值做 13–15 异常场景）。步骤 13–15 任一 `ENV ISSUE` 不影响最小闭环的 `PASS` 判定，但须记录。

---

## §9 M12.4.4 进入条件（冻结，证据驱动分类）

```text
M12.4.3
   │
   ▼
Evidence Package（步骤 16）
   │
   ▼
AC Classification（步骤 17）
   │
   ├── 全部 P0/P1 PASS（或证明 ENV ISSUE 非 CODE DEFECT）
   │      + AC-8 非 CODE DEFECT
   │      ↓
   │   PAPER READY
   │
   ├── 任一 P0/P1 = CODE DEFECT
   │      ↓
   │   PAPER NOT READY → M12.4.4 Gap Fix
   │
   ├── AC-8 = CODE DEFECT
   │      ↓
   │   PAPER NOT READY → M12.4.4 Gap Fix
   │
   ├── ENV ISSUE（仅环境/网络/凭证导致）
   │      ↓
   │   记录，不改代码；不阻断整体准入但须显式标注
   │
   └── P2 GAP（当前契约未要求的能力缺失）
          ↓
       记录，不阻断准入
```

该流程对应 **ADR-012**：避免"Demo 网络波动 → 改代码 → 再测试 → 又改代码"的循环。只有 `CODE DEFECT` 才进入 M12.4.4 修复；`ENV ISSUE` / `P2 GAP` 仅记录。

**M12.4.4 Gap Fix 范围约束**：仅处理 M12.4.3 中**已证实**的 `CODE DEFECT`；不扩展、不预测、不引入 M12.4.2 契约外的设计。修复后须回到 M12.4.3 复验对应 AC。

---

## §10 OBS-1~8 在冻结中的处置（逐项映射）

| OBS  | 内容                         | M12.4.2 冻结处置                                          |
| ---- | -------------------------- | ----------------------------------------------------- |
| OBS-1| OKX Demo = 生产 host + 头        | §2 冻结接入姿势；禁止独立 demo 子域                                 |
| OBS-2| M12.3.1 Safety Gate 文档缺失     | §0/§8 引用 tag `m12-step12.3.1-safety-gate-v1.0` 为 PAPER 前置硬约束         |
| OBS-3| 凭证经 `XPR_OKX__API_*` 注入    | §3 冻结凭证边界；simulated 权限 + 结束失效                           |
| OBS-4| 现有验证全 mock，无真实 harness    | §4 冻结 `tests/integration/paper_real/` 隔离 + opt-in + 不污染 CI     |
| OBS-5| 重连恢复订阅逻辑存在               | §8 步骤 13 验证；§5 AC-7                                    |
| OBS-6| reconcile 双写 vs WS 单写职责并存 | §7 冻结三路径职责原则；禁止预先重构；冲突须 M12.4.3 实证                  |
| OBS-7| 重复 Fill 未显式去重             | §6 冻结 AC-8 决策树；禁止预先实现去重                                 |
| OBS-8| P2 能力识别框架                 | §9 P2 GAP 分类；不阻断准入                                    |

---

## §11 不变量回归（冻结，M12.4.3 必须复核）

M12.4.1 §3 已代码级确认的两个核心不变量，M12.4.3 **必须在真实 Demo 上复验**，作为准入的隐式硬约束：

- **不变量 A**：`Order accepted ≠ Order filled`（`place_order` 成功返回 `SUBMITTED`，成交仅由 WS fills 驱动）。
- **不变量 B**：`Fill → lifecycle` 与 `Position snapshot → projection` 双轴隔离（`update_projection` 仅写 `_projections`；`_process_position` 绝不 emit `PositionOpened/Closed`）。

任一不变量在真实 Demo 上被破坏 → 对应 AC 判 `CODE DEFECT` → `PAPER NOT READY`。

---

## §12 验收标准（M12.4.2 自身）

M12.4.2 作为 doc-only 冻结，其"完成"判定：

1. ✅ 本冻结文档存在且覆盖 §1–§11。
2. ✅ Demo 接入姿势、凭证边界、Harness 边界、AC-1~11、分类状态、P0/P1 裁决、AC-8 决策树、OBS-6 原则、M12.4.3 顺序、M12.4.4 条件全部冻结。
3. ✅ 不新增 ADR；引用 ADR-022 / ADR-012 / M12.3.1 Safety Gate。
4. ✅ `xpr/**` 零 diff；工作树干净；commit + tag `m12-step12.4.2-paper-validation-contract-v1.0`。
5. ✅ **零真实 OKX 网络请求**（本阶段硬门禁）。

---

## §13 结论（M12.4.2）

M12.4.2 **PASS**。本冻结文档将 M12.4.1 的证据与草案转化为可执行的验证计划契约，明确了：

- 真实 Demo 仅在 M12.4.3 被授权（本阶段零网络）。
- Demo 接入 = 生产 host + `x-simulated-trading:1`，无独立子域。
- 凭证仅 simulated 权限、环境注入、结束失效、零落盘。
- Harness 隔离、opt-in、不污染 CI 默认门禁。
- AC-1~11 + 五项状态分类 + P0/P1 准入裁决。
- AC-8 重复事件按证据决策树分类，禁止预先去重。
- OBS-6 三路径职责验证原则，禁止预先重构。
- M12.4.3 最小闭环优先的 17 步顺序。
- M12.4.4 证据驱动分类（CODE DEFECT 才修复）。

**下一步**：M12.4.3 Real OKX Demo Validation（首个真实网络阶段，须严守 §2–§8 冻结边界与 §12.5 硬门禁）。
