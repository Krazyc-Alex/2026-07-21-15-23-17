# domain/strategy 模块深度审查报告

- 日期：2026-07-24
- 审查范围：`xpr/domain/strategy/`（6 个源文件）+ `tests/unit/domain/strategy/`（5 个测试文件）
- 交叉核验对象：`xpr/domain/market/{candle,events}.py`、`xpr/domain/order/value_objects.py`、`xpr/domain/account/balance.py`、`xpr/ports/*.py`、`xpr/adapters/database/{mappers,repositories/signal_repository}.py`、`xpr/domain/shared/types.py`
- 审查轮次：domain 模块审查第 4 轮（shared → order → market → **strategy** → risk → account → fund_safety）
- 基线版本：v0.4.0 + 82adf63（market 落地，含 ADR-009 DomainEvent kw_only）
- **治理应用**：自本轮起，每条 finding 标注 **Cost**（S/M/L/XL）与 **Risk**（Correctness/Performance/Architecture/Maintainability/Future Evolution），结论按四级分类归档（依据 `docs/REVIEW_PROCESS.md` / ADR-010）。

---

## 一、模块概览

| 文件 | 行数 | 内容 | 被引用方 |
|---|---|---|---|
| `base.py` | 97 | `StrategyBase` 抽象基类（P0-008 `on_market_event`） | 仅模块内 + 测试（无 use_cases 消费方，M1） |
| `signal.py` | 97 | `SignalDirection` 枚举 + `Signal` 值对象（`validate()`） | mappers、signal_repository、sizing、base |
| `state.py` | 110 | `StrategyState` 枚举 + `StrategyStateMachine` | 仅模块内 + 测试 |
| `sizing.py` | 52 | `SizingRule` 抽象基类 | 仅模块内 + 测试（M11 实现） |
| `exceptions.py` | 99 | `StrategyError` 层次（3 子类） | 模块内 + 测试 |
| `__init__.py` | 1 | 聚合导出 | — |

模块定位：纯领域逻辑（STRAT-010），无 IO、无实体聚合根（除状态机外均为值对象/抽象）。依赖 shared + market + order(`OrderRequest`) + account(`Balance`)，属策略上下文编排预期内的上下文依赖。整体质量高，**无 P0**，但有两处与既有裁决准则直接冲突的同构问题。

---

## 二、逐文件审查

### 2.1 signal.py

**优点**：`Signal` frozen 值对象、`SignalDirection` 属性齐全（`is_long/is_short/is_neutral/is_actionable`）；`validate()` 显式校验模式与 order 轮裁决（保留 `validate()` 而非 `__post_init__`）一致；`strength` 用 `Decimal` 精度正确；`is_strong` 阈值 `0.7` 合理。

**问题 S-1（P1 · Correctness · Cost S）：`validate()` 抛裸 `ValueError`，而 `InvalidSignalError` 零引用。**
`signal.py:79-86` 抛 `ValueError(f"信号强度必须在 0-1 范围内：{self.strength}")`，但 `exceptions.py:42` 已定义 `InvalidSignalError("无效信号：{reason}")`——语义完全对应，却从未被使用（全源码零引用，仅测试构造过）。这与 market 轮 M-1（`InvalidIntervalError` 孤儿）**完全同构**，直接违反 order 轮已裁决的准则："domain 校验失败必须抛领域异常，不抛裸 `ValueError`"。后果：策略层若 `except StrategyError` 统一捕获校验失败，裸 `ValueError` 会逃逸——异常层次的实际价值落空。
**建议**：`validate()` 改抛 `InvalidSignalError(reason)`，更新 docstring Raises 与 `test_validate_*` 断言。

**观察（非问题）**：`Signal.interval: Interval`（str）——交叉核验 `mappers.py:182` 以 `Interval(model.interval)` 往返持久化，`signal_repository` 用 `RepositoryPort[Signal]`。这与 market M-9 决策（"Interval 留守 signal/常量/DB 字符串边界"）**一致**，不应改为 `CandleInterval`。**S-5** 记录其转换边界。

### 2.2 state.py

**优点**：`StrategyState` 三属性（`has_position/is_active/allows_new_position`）语义正确；`StrategyStateMachine` 无状态（不持有策略引用，可共享），`_TRANSITIONS` 用 `frozenset` 不可变；`InvalidStrategyStateError` **被正确引用**（state.py:104），与 `InvalidSignalError` 的孤儿状态形成对照。

**问题 S-2（P1 · Maintainability · Cost S）：`transition(strategy: object)` 依赖 `# type: ignore[attr-defined]`。**
`state.py:92-105` 签名 `transition(self, strategy: object, to_state)`，`strategy._state` 两处读取/写入均带 `# type: ignore[attr-defined]`。这与 order 轮修过的 `state_machine.transition(order: Order)` **同构**——order 轮裁决"参数具体化"已采纳。本模块因 `base.py:17` 已 `from ...state import StrategyState`，若 state.py 反向 import `StrategyBase` 会循环依赖。故建议用 **`Protocol`**（定义 `_StrategyLike: Protocol { _state: StrategyState }`）替代 `object`，既去除 `type: ignore` 又保持与 `StrategyBase` 解耦、零循环导入。测试 `FakeStrategy` 含 `_state` 属性，结构满足 Protocol，无需改动。

**问题 S-4（P3 · Maintainability · Cost S）：docstring 称"6 态"但仅 4 个枚举。**
模块 docstring（state.py:4 "策略状态机 6 态"、:6 同）与类 docstring（:24 "依据 STRAT-040：策略状态机 6 态"）均写"6 态"，实际枚举仅 `WAIT_SIGNAL / POSITION_OPEN / MANAGING / CLOSING` 4 个。状态转换图本身正确（4 态 + 6 条转移边），文字误写。纯文档失真，Cost S。

### 2.3 base.py

**优点**：`StrategyBase` 抽象方法 `on_signal/on_tick` 标注 `async abstractmethod`；`on_market_event` 作为 P0-008 统一扩展点存在（测试已验收）；`_state` 初始化为 `WAIT_SIGNAL` 正确。

**问题 S-3（P2 · Maintainability · Cost S）：`on_market_event` docstring 与实现不符。**
docstring（base.py:84-85）写"默认实现：如果是 CANDLE_CLOSED 类型，委托到 on_tick"，但实现（:96）无条件 `return None`。当前 `MarketEvent` 不携带 candle payload（ADR-009 已解除默认值约束，但 payload 字段尚未加），默认实现无法真正委托 `on_tick(candle)`——故 docstring **过度承诺**。M11 实现具体策略时若照 docstring 理解，会误以为基类已处理分发。
**建议**：修正 docstring 为"默认返回 None；子类（M11）应覆盖此方法以处理具体行情事件（如 CANDLE_CLOSED 委托 `on_tick`）"。待 M7 给 `MarketEvent` 加 `candle` payload 后，可再考虑默认分发实现（列为 S-3b 演进项，本轮不实现）。

**观察**：`StrategyBase` 在 M1 阶段无 use_cases 消费方（grep 仅模块内 + 测试引用），故 S-2/S-3 改动零爆炸半径。

### 2.4 sizing.py

无实质问题。`SizingRule` 抽象基类、`calculate_size` 返回 `Decimal` 并 `Raises: SizingError`，docstring 完整。属 M11 占位接口，符合规范。

### 2.5 exceptions.py

层次清晰：`StrategyError(message, *, detail)` + 3 子类（`InvalidSignalError` / `InvalidStrategyStateError` / `SizingError`），`message/detail` 模式与 `order/exceptions.py`、`market/exceptions.py` **一致**（ADR-007 各上下文独立异常基类）。`InvalidSignalError` 为孤儿（见 S-1），另两者被正常引用。

### 2.6 交叉核验

- `adapters/database/mappers.py:182` `signal_from_model` 以 `Interval(model.interval)` 重建 `Signal.interval`，确认 `Interval` 是 signal/DB 字符串边界，与 M-9 决策一致 → **S-1 修复不影响持久化**；S-5 仅记录转换边界。
- 无 `SignalPort`（`ports/` 下仅有 market/account/order/risk/repository/notification/notification）：signal 由策略内部产生、非外部行情拉取，无端口不一致风险。
- `StrategyStateMachine` 仅 state.py + tests 引用 → S-2 改动零爆炸半径。
- `MarketEvent`（post ADR-009 `kw_only`）目前 `on_market_event` 默认返回 None；未来携带 payload 后的默认分发属 M7/M11，本轮不触碰。
- import-linter：strategy 依赖 shared/market/order/account，无违规（上下文间依赖当前契约允许）；优于早期 order→account 的 `PositionSide` 硬依赖（已消除）。

### 2.7 测试审查

- 5 文件覆盖全部源文件，用例质量良好（含 ABC 不可实例化、状态机全转移边、frozen、异常层次/属性）。
- **T-1（P3）**：`test_is_frozen` 手写 `try/except AttributeError + raise AssertionError`（market/order 同模式，全局一致）→ 维持。
- **T-2（P2）**：S-1 采纳后 `test_validate_*` 需改断言 `InvalidSignalError`（2 处）；S-2 采纳后测试 `FakeStrategy` 结构满足 Protocol，无需改；S-3/S-4 为文档修正，无测试改动。

---

## 三、问题汇总与建议裁决（含 Cost × Risk）

| 编号 | 级别 | 问题 | 建议 | Risk | Cost | 预估改动 |
|---|---|---|---|---|---|---|
| S-1 | P1 | `validate()` 抛裸 ValueError，`InvalidSignalError` 零引用 | 改抛 `InvalidSignalError` | Correctness | S | 源 1 + 测试 2 |
| S-2 | P1 | `transition(strategy: object)` 带 `# type: ignore` | `Protocol` 具体化（去 ignore，无循环依赖） | Maintainability | S | 源 1 + 测试 0 |
| S-3 | P2 | `on_market_event` docstring 声称委托 `on_tick` 但返回 None | 修正 docstring 反映实际默认行为 | Maintainability | S | 源 1 |
| S-4 | P3 | state docstring"6 态"误写（仅 4 态） | 改"4 态" | Maintainability | S | 源 1 |
| S-5 | P3 | `Interval`↔`CandleInterval` 转换边界在策略层 | 记 ADR/落 M11 时集中 helper | Architecture / Future Evolution | M | 0（记录） |

**无 P0。** S-1/S-2 均为 M1 零破坏窗口（无消费方 / 仅模块内引用）；S-1 与 market M-1 同构，建议一并采纳以维持 domain 异常一致性。

---

## 四、模块评分（自评）

- 异常层次完整性：8.5/10（S-1 孤儿）
- 状态机类型安全：8/10（S-2 type:ignore）
- 文档准确性：7.5/10（S-3/S-4 失真）
- 交叉一致性（mapper/port/兄弟上下文）：9/10（S-5 已记录，无缺陷）
- 测试质量：8.5/10（T-1 风格、T-2 待同步）

**综合：8.3/10**（略低于 market 8.4，主要失分在文档失真 S-3/S-4 与孤儿异常 S-1；无阻断性缺陷，建议在进入 M5 前落地 S-1/S-2）。

---

## 五、待用户裁决事项

1. **S-1**：`validate()` 改抛 `InvalidSignalError`？（建议：采纳，对齐 order/market 裁决准则）
2. **S-2**：`transition` 改用 `Protocol` 具体化、去除 `# type: ignore`？（建议：采纳，对齐 order 轮 state_machine 具体化裁决；用 Protocol 规避循环依赖）
3. **S-3**：修正 `on_market_event` docstring？（建议：采纳，避免误导 M11 实现）
4. **S-4**：state docstring "6 态"→"4 态"？（建议：采纳，纯文档）
5. **S-5**：`Interval`↔`CandleInterval` 转换边界是否需本轮建集中 helper，或仅记 ADR 留待 M11？（建议：本轮仅记 ADR/技术债，不改动）

---

## 六、用户裁决与落地（2026-07-24）

用户裁决严格遵循四级结论 + Cost/Risk 维度（见 `docs/REVIEW_PROCESS.md`）。逐项结论：

| 编号 | 级别 | Risk | Cost | 裁决 | 落地动作 |
| --- | --- | --- | --- | --- | --- |
| S-1 | P1 | Correctness | S | ✅ 立即修复 | `Signal.validate()` 抛 `InvalidSignalError`（替换裸 `ValueError`）；测试断言同步更新 |
| S-2 | P1 | Maintainability | S | ✅ 立即修复 | `state.transition` 引入 `_StrategyStateHolder` Protocol，移除两处 `# type: ignore[attr-defined]`；无行为变化、无运行期开销 |
| S-3 | P2 | Maintainability | S | ✅ 顺手修 | `on_market_event` docstring 去除"委托到 on_tick"的过度承诺（M1 默认返回 None，M11 覆盖） |
| S-4 | P2 | Maintainability | S | ✅ 顺手修 | state docstring "6 态"→"4 态" |
| S-5 | P3 | Architecture | M | ADR / 技术债 | 不建 `Interval` 转换 helper；等 Market/Strategy/Execution 三层均出现转换后再抽（单一转换点不构成重复） |

### 落地验证（commit 待提交）
- ruff 0 / mypy --strict 90 文件 0 / import-linter 4 契约 KEPT / pytest 724 passed / 覆盖率 TOTAL 99%
- 红线 AI-021（无 TODO/pass）、AI-030（domain 无 Any/cast/type:ignore）通过：S-2 消除 type:ignore 后 domain 审计更完整

### 一致性确认
S-1 与 market M-1 形成统一先例：**Domain Validation 必须抛领域异常**，孤儿异常（`InvalidSignalError`）正式闭环。S-5 与 market M-9（Interval 留守 signal/DB 边界）决策一致，仅记录转换边界待 M11 集中。
