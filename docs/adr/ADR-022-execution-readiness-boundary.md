# ADR-022: Execution Readiness Boundary

- 状态：Accepted
- 日期：2026-08-07
- 关联：ADR-015（Runtime Mode 解析与 Paper 失败安全默认）、ADR-016（Runtime Mode 组件装配门控）、ADR-021（Position Quantity Unit Contract）、M12.1 CDC Review（`docs/M12_EXECUTION_READINESS.md`）、`docs/M12_EXECUTION_READINESS_BOUNDARY.md`

## 背景（Context）

M12.1 证据审查（ADR-012 证据驱动）证实：XPR 已具备真实的 OKX V5 REST 执行代码与 WS 行情代码，但"执行就绪度"结构失衡——P0（LIVE C3 红线仅日志不阻断、模拟盘 `x-simulated-trading` 头缺失且 `simulated` 未注入签名）、P1（WS 私有频道 fills 完全未实现、OKX `expired` 状态未映射、`Fill` 实体从不构造）等关键缺口，使 OKX 路径尚不具备接实盘/模拟盘验收条件。

若不先冻结"BACKTEST → PAPER → SMALL LIVE"的执行边界与适配器职责，M12.3 实现将滑向按 OKX 细节逐个修补、范围失控。需在实现前以契约固化边界、隔离规则与安全门禁。

## 决策（Decision）

**冻结 XPR 从 BACKTEST → PAPER → SMALL LIVE 的执行边界（Boundary）、适配器职责与契约（Contract）、模拟盘隔离（Demo Isolation）、安全准入规则（Safety Rule）。ADR-022 只冻结 Boundary / Contract / Safety Rule / Ownership，不冻结 websocket 类结构、DTO 字段设计、REST 方法实现方式（属 M12.3）。**

### Decision 1 — Runtime Mode Boundary

`RuntimeMode`（BACKTEST/PAPER/LIVE）决定装配的适配器集合与 `simulated` 标志：`BACKTEST` 跳过 OKX 装配（ADR-016）；`PAPER` 为默认故障安全模式（ADR-015），连 OKX demo；`LIVE` 仅接受生产适配器。组合根不得为任意模式静默降级。

### Decision 2 — OKX Demo Isolation Contract（P0-2）

`PAPER` 模式须令 `OKXConfig.simulated == 1` 且发出的请求携带 `x-simulated-trading: 1`。数据链 `RuntimeMode → OKXConfig.simulated → Factory → OKXRestClient/WS → Signer/Request Header → OKX API` 必须在 M12.3 Phase A 打通（当前 `simulated` 派生后成为死端，未进入签名/请求头）。

### Decision 3 — Live Safety Gate（P0-1）

`RuntimeMode.LIVE` 下，若 `RiskAdapter` / `Repository` / `EventStore` / `Notification` 任一生产适配器缺位，组合根**必须启动失败（raise / 非零退出）**，需人工干预，绝不继续启动。禁止当前 `bootstrap.py:272-276` 的"critical 日志后继续"行为。

### Decision 4 — Private Execution Event Contract（P1-1）

OKX 私有频道推送须经适配器以领域事件 `OrderUpdated` / `OrderFilled` / `PositionUpdated` 抵达交易层（非仅 REST 快照轮询）。不冻结 ws client 内部类结构 / callback / queue / coroutine 模型。

### Decision 5 — Fill Lifecycle Contract（P1-2）

外部成交必须构造完整 `Fill` 实体并经 `OrderFilled` 事件进入 `PositionTracker.on_fill_confirmed`。禁止以 `filled_size += xxx` 数值累加替代完整 `Fill` 语义。

### Decision 6 — Order State Mapping Contract（P1-3）

OKX `expired` 状态须映射为 `OrderStatus.EXPIRED`（合法终态，不抛 `OKXInvalidResponseError`）。仅修改 `adapters/okx/dto.py` 的 `_ORDER_STATE_MAP` + 单测；**禁止触碰** `domain/order/state_machine.py` 与 `OrderStatus` 枚举。

### Decision 7 — 范围边界（M12.3 实现约束 + 禁止变更）

M12.3 仅允许修改 `xpr/adapters/okx/`、`xpr/entry/bootstrap.py`、`xpr/infrastructure/config/`、`tests/`；禁止修改 `xpr/domain/**`、`xpr/use_cases/trading/**`、`xpr/use_cases/backtest/**`（除非 CDC + ADR 例外）。`G1-1`（Result 纯洁性）与 Position Reconciliation 保持 P2，不纳入 M12.3 首阶段，登记为 `OBS-12.x`。

## 后果（Consequences）

**正向**：
- 执行边界、模拟盘隔离、安全门禁以契约固化，M12.3 实现有单一真相，范围可控。
- P0 安全边界（LIVE 硬阻断 + 模拟盘头隔离）优先于功能补全，符合机构级风控偏好。
- 不冻结实现细节，适配器内部设计仍留给工程判断。

**约束 / 负向**：
- M12.3 须严格满足 §2~§6 契约并受 §7/§8 边界约束，domain 与 trading 层零改动（G-1/G-2 延伸）。
- `G1-1` 与 reconciliation 延后，意味着 M12.3 首阶段 OKX 路径在"端口错误模型一致性"与"持仓对账健壮性"上仍非生产级——属有意识的 P2 递延，非遗漏。

**与既有 ADR 关系**：
- ADR-015 / ADR-016：运行模式解析与装配门控已是 M12.2 契约的基础，本 ADR 在其上增加 PAPER/LIVE 执行边界细化。
- ADR-021：数量单位契约已冻结，M12.2 不触及数量维度。
- ADR-012：全部结论基于 M12.1 已证实的 P0/P1 缺口，无预测型设计。

## 参考（References）

- `docs/M12_EXECUTION_READINESS.md`（M12.1 CDC Review 只读证据：7 区域 file:line + 仿真对照 + GAP/OBS）
- `docs/M12_EXECUTION_READINESS_BOUNDARY.md`（§0 Scope / §1 Runtime Mode / §2 Demo Isolation / §3 Live Safety Gate / §4 Private Event / §5 Fill Lifecycle / §6 State Mapping / §7 Forbidden / §8 M12.3 Boundary）
- `xpr/domain/shared/environment.py`（`RuntimeMode` 枚举）
- `xpr/adapters/okx/factory.py:59-70,98`（`_derive_simulated` / `simulated` 死端）
- `xpr/adapters/okx/signer.py`（仅签 REST/登录，无 `x-simulated-trading` 头）
- `xpr/entry/bootstrap.py:207-209,225-232,272-276`（ADR-016 回测拦截 / 占位适配器 / LIVE C3 仅日志）
- `xpr/adapters/okx/dto.py:168-175,196-251`（`_ORDER_STATE_MAP` 缺 expired / `okx_order_to_domain` 不构造 Fill）
- `xpr/use_cases/trading/position_tracker.py`（`on_fill_confirmed` 在 OKX 路径从未调用）
