# M12 — Execution Readiness Boundary（冻结契约）

> 里程碑：**M12.2 Contract Freeze**
> 日期：2026-08-07
> 性质：**DOC-ONLY 冻结契约**。本文档冻结"从 BACKTEST → PAPER → SMALL LIVE"的执行边界、适配器职责、模拟盘隔离与安全准入规则。
> 关联证据：`docs/M12_EXECUTION_READINESS.md`（M12.1 CDC Review 只读证据 + DP 草案，已 ACCEPT）。
> 关联 ADR：`ADR-022-execution-readiness-boundary.md`。
> 纪律：Evidence → Contract → Freeze → Implementation → Gate → Tag。本文件为冻结契约，不含任何实现。

---

## §0 Scope（冻结范围）

本契约冻结以下四类内容，**不冻结实现细节**：

| 冻结（Frozen） | 不冻结（留给 M12.3 Implementation） |
| --- | --- |
| Boundary（执行边界） | websocket 类结构 |
| Contract（端口/事件/状态/隔离契约） | DTO 字段设计 |
| Safety Rule（安全准入规则） | REST 方法实现方式 |
| Ownership（适配器职责归属） | 内部 callback / queue / coroutine 模型 |

**有效性前提**：`git diff xpr/` 在冻结与实现阶段均须保持 `domain/`、`use_cases/trading/`、`use_cases/backtest/` 零改动，除非触发 CDC Review + ADR 例外流程。

---

## §1 Runtime Mode Boundary（运行模式边界）

- `RuntimeMode` 三态：`BACKTEST` / `PAPER` / `LIVE`（定义在 `xpr/domain/shared/environment.py`）。
- `BACKTEST`：**跳过** OKX 适配器装配（ADR-016），仅用 `SimulationBroker`。
- `PAPER`：默认故障安全模式（ADR-015 `resolve_runtime_mode` 默认 `"paper"`）；连接 OKX **demo / simulated** 环境，不接触真实资金。
- `LIVE`：仅接受生产适配器装配；强制 C3 红线（§3）。

**契约**：运行模式决定装配的适配器集合与 `simulated` 标志，组合根不得为任意模式静默降级。

---

## §2 OKX Demo Isolation Contract（模拟盘隔离契约 — P0-2）

**数据链（冻结）**：

```
RuntimeMode
   │
   ▼
OKXConfig.simulated          (1 = 模拟盘 / demo, 0 = 实盘)
   │
   ▼
Factory (_derive_simulated)  (LIVE→0, 其余→1)
   │
   ▼
OKXRestClient / OKXWebSocketClient
   │
   ▼
Signer / Request Header
   │
   ▼
OKX API
```

**契约（强制）**：

```
PAPER mode  ⇒  OKXConfig.simulated == 1
           ⇒  HTTP Request Header:  x-simulated-trading: 1
```

**当前缺陷（须 M12.3 Phase A 打通）**：`factory.py` 仅 `model_copy(update={"simulated": ...})` 改配置副本（`rest_client` 收 `base_url` 而非 `okx_config`，`signer` 仅收 `secrets`）—— `simulated` 在派生后成为**死端**，未进入任何请求头/签名。M12.3 必须将其透传至 `OKXSigner` 与 REST 请求头。

**契约断言（M12.3 测试须证明）**：PAPER 模式下发出的请求携带 `x-simulated-trading: 1`；LIVE 模式（`simulated=0`）不携带该头（或携带 `: 0`，按 OKX V5 语义）。

---

## §3 Live Safety Gate Contract（实盘安全门禁 — P0-1）

**规则（强制，硬阻断）**：

```
IF  RuntimeMode == LIVE
AND (
        RiskAdapter    missing
     OR Repository     missing
     OR EventStore     missing
     OR Notification   missing
    )
THEN
    bootstrap MUST FAIL (raise / startup rejection)
    ⇒ 需人工干预，绝不继续启动
```

**禁止**：当前 `bootstrap.py:272-276` 仅 `_logger.critical` 后继续启动的"warning-only"行为。

**契约**：LIVE 模式下任何生产级依赖适配器缺位 → 进程启动失败（非零退出），不进入交易循环。

---

## §4 Private Execution Event Contract（私有执行事件契约 — P1-1）

**Private Event Flow Contract（冻结流向）**：

```
OKX WS (private channel)
   │
   ▼
Adapter (dispatch)
   │
   ▼
Domain Event
   │
   ▼
Trading Layer (engine / position_tracker)
```

**至少须存在的领域事件（契约）**：

- `OrderUpdated`（订单状态变更推送）
- `OrderFilled`（成交推送）
- `PositionUpdated`（持仓/余额变更推送）

**不冻结**：websocket client 内部类结构、callback 设计、queue 实现、coroutine 模型 —— 属 M12.3 实现细节。

**契约断言**：OKX 私有频道推送经适配器后，须以**领域事件**形式抵达交易层（而非仅 REST 快照轮询）。

---

## §5 Fill Lifecycle Contract（成交生命周期契约 — P1-2）

**流向（冻结）**：

```
External Fill (OKX accFillSz / fill push)
   │
   ▼
Fill Entity (xpr/domain/order/entities.py::Fill)
   │
   ▼
OrderFilled Event
   │
   ▼
PositionTracker.on_fill_confirmed
```

**契约（强制）**：

- 外部成交必须构造完整 `Fill` 实体并经 `OrderFilled` 事件进入 `PositionTracker`。
- **禁止**：以 `filled_size += xxx` 这类数值累加替代完整 `Fill` 语义。

**当前缺陷（须 M12.3 Phase B 消除）**：`okx_order_to_domain` 仅填充 `filled_size` 数值，从不构造 `Fill`；`PositionTracker.on_fill_confirmed` 在 OKX 路径从未被调用（见证据 §4/§5）。

---

## §6 Order State Mapping Contract（订单状态映射契约 — P1-3）

**映射（冻结）**：

```
OKX state:  expired
        ↓
Domain:     OrderStatus.EXPIRED
```

**范围（严格最小）**：

- 仅修改 `xpr/adapters/okx/dto.py` 的 `_ORDER_STATE_MAP` + 补充单测。
- **禁止**触碰 `xpr/domain/order/state_machine.py` 与 `OrderStatus` 枚举（已存在且闭合）。

**契约断言**：OKX 返回 `expired` 的订单须映射为 `OrderStatus.EXPIRED`（合法终态），不得抛 `OKXInvalidResponseError`。

---

## §7 Forbidden Changes（禁止变更 — 冻结红线）

1. **`xpr/domain/**` 零改动**：状态机、`OrderStatus`、`Fill`、`Quantity` 等已存在且闭合；M12.3 仅改适配器层映射（§6）。
2. **`xpr/use_cases/trading/**` 零改动**：`TradingEngine` / `OrderIntent` / `RiskGate` / `PositionTracker` 接口不变；私有事件以既有端口/事件机制接入。
3. **`xpr/use_cases/backtest/**` 零改动**：回测路径与 M12 正交。
4. **不引入新 Domain 类型**：不新增 `Money` / `PositionValue` 等（与 ADR-012/021 一致）。
5. **`G1-1`（Result 纯洁性）保持 P2**：`get_order` / `AccountPort.*` 失败路径抛异常问题**不纳入** M12.3 Phase A/B，避免首阶段扩大范围；延后至 M12.x。
6. **Position Reconciliation 保持 P2**：drift engine / restart recovery / reconciliation scheduler 暂不冻结，登记为 `OBS-12.x` 进入后续 M12.x。
7. **不静默降级**：任何 P0 安全门禁缺失不得仅以日志绕过（§3）。

---

## §8 M12.3 Implementation Boundary（实现边界 — 供 M12.3 执行）

**允许修改（IN）**：

```
xpr/adapters/okx/            WS 私有频道 / DTO 映射 / signer 头注入
xpr/entry/bootstrap.py       LIVE C3 硬阻断 / simulated 透传装配
xpr/infrastructure/config/   simulated 标志透传链路
tests/                        P0/P1 契约断言
```

**禁止修改（EX）**：

```
xpr/domain/**
xpr/use_cases/trading/**
xpr/use_cases/backtest/**
```

（除非触发 CDC Review + ADR 例外流程）

**实现顺序（冻结）**：

- **Phase A — Safety Gate（先做）**：① C3 LIVE 硬阻断（§3）② `simulated` 头注入（§2）。理由：paper/live 安全边界优先。
- **Phase B — Order Lifecycle**：① `expired` 映射（§6）② WS 私有 orders ③ WS fills ④ Fill 实体转换（§5）⑤ `OrderFilled` 事件（§4）。
- **Phase C — Reconciliation（最后）**：① REST/WS 对账 ② position drift detection（P2，可置于 M12.x）。

**门禁（沿用 M11）**：ruff 0 / mypy `--strict xpr` 0 / import-linter 4 KEPT / pytest 全绿 / 覆盖率≥90% / `git diff xpr/domain/` 空。

---

> 本文档与 `ADR-022` 互为权威来源。M12.3 实现须逐条满足 §2~§6 契约，并受 §7/§8 边界约束。
