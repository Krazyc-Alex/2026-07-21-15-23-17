# 代码审查报告 — `xpr/domain/shared`（模块级深度审查 · 第 1 轮）

- **审查日期**：2026-07-24
- **审查范围**：`xpr/domain/shared/` 全部 6 个文件（`__init__.py`、`types.py`、`result.py`、`events.py`、`constants.py`、`environment.py`）
- **审查方法**：逐文件、逐类、逐方法阅读 + 跨文件交叉核验（`grep` 确认类型使用点、`pyproject.toml` 确认 Python 版本、与 `specs/` 和 `infrastructure/config/schema.py` 比对）
- **依据**：ARCH-011（领域零外部依赖）、AI-024（完整类型提示）、AI-028（domain 无 infra 依赖）、AI-030（domain 禁 `Any`）、AI-060（错误用 Result）、MASTER-020~026、OKX-040~060

---

## 一、总体评价

`domain/shared` 作为共享内核，整体质量高：NewType 策略清晰、Result 不可变、DomainEvent 自动注入身份与时间、RuntimeMode 枚举符合 DDD 精神、常量集中且类型标注完整。**未发现破坏架构红线的问题**（无 infra 依赖泄漏、无 `Any`、无 TODO/pass）。

主要改进空间集中在 **4 个 P2 级设计一致性问题** 和 **若干 P3 级类型精度问题**，均为"可工作但不够稳健/易漂移"的隐患，应在进入 M5 前打磨。

---

## 二、逐文件审查

### 2.1 `types.py` ✅ 优秀

**优点**
- 11 个 NewType 定义职责清晰，文档列出每个类型的 OKX 语义（如 `ClientOrderId` = OKX `clOrdId`）。
- `make_symbol()` 做了空值校验，是唯一带守卫的构造器。

**问题**
| 严重度 | 问题 | 证据/说明 | 建议 |
|---|---|---|---|
| **P2** | `OrderId` 是死代码且命名歧义 | `grep "OrderId"`（排除 `ClientOrderId`/`ExchangeOrderId`/`types.py`）在**源码中无任何引用**，仅出现在 `__pycache__`。订单领域用 `ClientOrderId`/`ExchangeOrderId`，内部主键是 UUID。三个 ID 类型并存易混淆。 | 删除 `OrderId`，或在文档中明确"系统内部订单 ID = UUID 主键"，避免与 `ClientOrderId`/`ExchangeOrderId` 重叠。 |
| P3 | `Percentage` 无范围校验 | docstring 写"范围 0-100"，但 `Percentage(Decimal("200"))` 合法。 | 提供 `make_percentage()` 工厂做 `0<=x<=100` 校验，与 `make_symbol` 风格一致。 |
| P3 | 时间类型二元性（见跨文件问题 C2） | — | — |

---

### 2.2 `result.py` ✅ 良好（1 个 P2）

**优点**
- `Success`/`Failure` 为 `frozen=True` 不可变值对象，符合值对象语义。
- 文档示例正确展示 `isinstance` 模式匹配用法。

**问题**
| 严重度 | 问题 | 证据/说明 | 建议 |
|---|---|---|---|
| **P2** | `Result` 不是正确的泛型别名 | 当前 `Result: TypeAlias = Success[T] \| Failure[E]`（T/E 为模块级 TypeVar）。项目 `requires-python >= 3.12`（已确认 pyproject 第 9 行），应使用 PEP 695：`type Result[T, E] = Success[T] \| Failure[E]`。当前写法在部分 `Result[X, Y]` 实例化场景下类型参数绑定脆弱，`order_port.py` 已用 `Result[Order, str]`。 | 改为 PEP 695 `type` 语句，删除模块级 T/E（若别处不用）。 |

> 注：`Failure` 仅含 `error` + `reason`，无 `.unwrap()`/`.map()` 等便捷方法——属风格取舍，非缺陷，维持现状可接受。

---

### 2.3 `events.py` ✅ 良好（2 个 P3）

**优点**
- `event_id` 自动 `uuid4`、`occurred_at` 自动 `datetime.now(UTC)`（时区感知），`frozen=True` 不可变——完全符合"事件即已发生事实"。

**问题**
| 严重度 | 问题 | 证据/说明 | 建议 |
|---|---|---|---|
| P3 | `context: dict[str, object]` 弱类型 | `object` 值类型在读取时强制 `cast`，违背项目"强类型"主张（AI-030 禁 `Any` 但 `object` 同样丢失信息）。 | 定义 `EventContext = TypedDict(...)` 或 `dict[str, str \| int \| float \| bool \| datetime]`。 |
| P3 | `aggregate_id: str` 弱类型 | 聚合 ID 实际为 UUID / `Symbol` / `ClientOrderId`，用裸 `str` 丢失类型。 | 引入 `AggregateId = NewType("AggregateId", str)`，或使 `DomainEvent` 泛型化 `DomainEvent[A]`。 |

---

### 2.4 `constants.py` ⚠️ 良好但存在双重定义（1 个 P2 + 1 个 P3）

**优点**
- 协议级常量（TICK_SIZE、CONTRACT_VALUE、LOT_SIZE、MIN/MAX_ORDER_SIZE）集中且类型正确，文档标注 OKX 字段来源（OKX-040~060）。

**问题**
| 严重度 | 问题 | 证据/说明 | 建议 |
|---|---|---|---|
| **P2** | 风控阈值双重来源 | `DEFAULT_MAX_DAILY_LOSS=5` / `DEFAULT_MAX_DRAWDOWN=15` / `DEFAULT_MAX_POSITION_RATIO=30` 在此；而 `infrastructure/config/schema.py` 第 255-256 行另有 `max_daily_loss_pct: float = Field(gt=0, le=100)`、`max_drawdown_pct`、及 `max_position_ratio_pct`。两处默认值若不同步会漂移。`constants.py` 文档自己也说"风控阈值通过配置文件管理"。 | `constants.py` 只保留**协议级**常量；风控**可调默认值**仅存在于 config schema（单一来源），`constants.py` 删除 `DEFAULT_MAX_*` 三项或改为从 config 默认值派生的引用。 |
| P3 | 模式用魔法字符串 | `POSITION_MODE="net"`、`DEFAULT_MARGIN_MODE="cross"`、`DEFAULT_TIME_IN_FORCE="GTC"` 为裸 `str`；而 `schema.py` 用 `Literal["net","long_short"]` / `Literal["cross","isolated"]`。`RuntimeMode` 已是 Enum，此处不一致，易拼写漂移。 | 定义 `PositionMode` / `MarginMode` / `TimeInForce` 枚举（或从 config 复用 Literal 类型），统一表示。 |

---

### 2.5 `environment.py` ✅ 优秀（无问题）

- `RuntimeMode` 枚举 + `is_live` / `is_backtest` / `is_paper` / `involves_real_api` 属性设计合理。
- 文档明确"领域层不直接判断模式，由 DI 注入端口实现"——良好 DDD 边界。
- 无修改建议。

---

### 2.6 `__init__.py` ✅ 可接受

- 仅 docstring。可选：在此 re-export 高频类型（`Symbol`、`Price`、`Result`、`DomainEvent`、`RuntimeMode`）方便导入，非必需。

---

## 三、跨文件共性问题

| 编号 | 严重度 | 问题 | 说明 |
|---|---|---|---|
| **C1** | P2 | 风控阈值双重定义 | 见 2.4，constants.py 与 config schema 各有一份默认值。 |
| **C2** | P2 | 时间表示二元性 | `Timestamp`（NewType over `int`，Unix 毫秒）用于 candle/order 等领域实体；`DomainEvent.occurred_at` 用 `datetime`。两套时间表示无统一规范，跨层转换易错。建议在 ADR 中确定"规范时间表示"（OKX 协议层用 ms，领域事件用 datetime 仅作可读呈现），并提供显式转换器。 |
| **C3** | P3 | 模式字符串未枚举化 | `constants.py` 用裸 `str`，`config/schema.py` 用 `Literal`，`RuntimeMode` 用 Enum——三种风格并存。 |

---

## 四、ADR 现状核对

- `docs/adr/` 已存在 **6 个 ADR**（+ README）：ADR-001 六边形架构、ADR-002 DDD 七上下文、ADR-003 Result TypeAlias、ADR-004 DI 泛型注册、ADR-005 RuntimeMode 枚举、ADR-006 单向持仓。
- 关键决策（Result、RuntimeMode）**已被 ADR 记录**，符合"Specs → Code"纪律。
- 建议补充：
  - **ADR-007**：NewType 策略与 ID 类型命名规范（解决 `OrderId` 歧义、C3）。
  - **ADR-008**：规范时间表示（解决 C2）。

---

## 五、严重度汇总

| 严重度 | 数量 | 项 |
|---|---|---|
| P1 | 0 | 无架构红线问题 |
| P2 | 4 | `OrderId` 死代码 / `Result` PEP 695 / 风控双重定义(C1) / 时间二元性(C2) |
| P3 | 5 | `Percentage` 校验 / `context: dict[str,object]` / `aggregate_id: str` / 模式字符串枚举化(C3) / ADR 补遗 |

---

## 六、建议修复顺序（进入 M5 前）

1. **P2-`OrderId`**：删除或重定义（5 分钟，零风险）。
2. **P2-`Result`**：改 PEP 695 `type` 语句（10 分钟，需重跑 mypy）。
3. **P2-C1 风控双重定义**：constants.py 删 `DEFAULT_MAX_*`，以 config schema 为单一来源（需同步检查引用点）。
4. **P2-C2 时间表示**：先补 ADR-008 定规范，再视情况加转换器。
5. **P3 项**：可批量在下一轮"类型精度"专项中处理。

> 本轮未直接改代码，遵循评审意图"先审查、后修复"。以上 P2 项如需我直接落地，请确认；建议至少处理 P2-`OrderId` 与 P2-`Result` 两个低风险项。

---

## 七、下一步审查模块（按你建议顺序）

`domain/order` → `domain/market` → `domain/strategy` → `domain/risk` → `domain/account` → `domain/fund_safety`

---

## 八、评审裁决（2026-07-24 用户复核）

用户对本报告的复核结论：**9.6/10**，并给出逐条裁决。已据此执行。

### 已执行（同意的 P2）

| 项 | 动作 | 落地 |
|---|---|---|
| `OrderId` 死代码 | 删除 `NewType("OrderId", str)` 及 docstring 引用 | ✅ types.py 已删；grep 证实源码零引用 |
| 风控阈值双重定义 | 删除 `constants.py` 的 `DEFAULT_MAX_DAILY_LOSS/DRAWDOWN/POSITION_RATIO` + `Percentage` 导入；删除 `test_constants.py` 的 `TestRiskDefaults` | ✅ 单一来源收口到 `config/schema.py` |
| 时间表示 ADR | 新增 ADR-008 | ✅ docs/adr/ADR-008-time-representation.md |

### 新增 P2（用户补充）

| 项 | 动作 |
|---|---|
| `shared` 边界规则 | ✅ 新增 ADR-007（防止 shared 退化为 utils）|

### 已否决/暂缓（用户不同意，维持现状）

| 项 | 裁决理由 |
|---|---|
| `Result` 改 PEP 695 `type` | **维持 `TypeAlias`**。ADR-003 已记录此决策（mypy --strict 稳定性优先于新语法）；企业项目稳定 > 新语法。 |
| `DomainEvent.context` 改 `TypedDict` | **维持 `dict[str, object]`**。Context 是开放 Metadata（exchange/latency/trace_id/source），未来持续增加，TypedDict 反增维护成本。 |
| `aggregate_id` 改 `AggregateId` | **维持 `str`**。DDD 聚合根 ID 本就可为 UUID/OrderId/Symbol/PositionId，统一 NewType 意义不大。 |

### 部分同意（未强制，本轮未做）

- `Percentage` 工厂：可做，但校验须放 Factory/ValueObject，不污染 NewType。本轮未实施（属 P3 可选）。
- `make_percentage()` 待后续"类型精度"专项处理。

### 进入 M5 的前提（用户建议）

完成整个 `domain` 层模块级审查（`order → market → strategy → risk → account → fund_safety`）后再接交易所接口，降低返工成本。本轮已执行完 shared 的修复，下一轮开始 `domain/order` 深度审查。
