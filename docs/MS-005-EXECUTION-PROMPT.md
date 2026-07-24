# MS-005 WorkBuddy Execution Prompt v1.0
# XPR 量化交易系统 — OKX 交易所适配器与执行层

> **状态**：Approved with Contract Freeze Amendments（C1–C9 全过）
>
> **审批日期**：2026-07-24
>
> **审批结论**：M5 Implementation Plan 方向正确，Adapter/Secret/Paper-first 边界符合 Domain Freeze v1.0 原则。批准进入编码阶段，但必须先落实 3 个 P1 修正案（Result 错误类型、MarketDataPort 拆分、WS 生命周期）+ 2 个 MAP-001 修订，并锁定 M5 Contract Freeze Checklist（C1–C9）。
>
> **本文件是 WorkBuddy 的唯一执行指令**。禁止偏离本文件定义的修正方案和执行步骤。
>
> **前置条件**：`domain-frozen-v1.0` 已批准；本文件与 `M5_IMPLEMENTATION_PLAN.md`、`mapping/okx-domain-mapping.md` 共同构成 M5 施工依据。打 `m5-start-v1.0` 后方可开始。

---

## 0. 执行总则

### 0.1 规范读取顺序

```
specs/XPR_MASTER_SPEC.md          ← 唯一入口
    ↓
specs/00_AI_DEVELOPMENT_SPEC.md   ← AI 行为宪法（13 条红线）
    ↓
specs/02_TECHNICAL_DESIGN.md      ← 技术设计（延迟预算、异步架构）
    ↓
specs/03_SYSTEM_ARCHITECTURE.md   ← 系统架构（端口/适配器/依赖矩阵）
    ↓
specs/05_DIRECTORY_STANDARD.md    ← 目录规范
    ↓
specs/04_CODING_STANDARD.md       ← 编码规范
    ↓
specs/08_OKX_API_STANDARD.md      ← OKX V5 API 标准（OKX-001~189）
    ↓
specs/16_MILESTONE.md (MS-005)    ← Milestone 定义
    ↓
docs/M5_IMPLEMENTATION_PLAN.md    ← 实施计划（C1–C9 冻结）
    ↓
docs/mapping/okx-domain-mapping.md (MAP-001, Frozen)  ← DTO 映射唯一来源
    ↓
本文件 (MS-005 WorkBuddy Execution Prompt v1.0)  ← 施工指令
```

### 0.2 绝对禁止事项

| # | 禁止项 | 依据 |
|---|--------|------|
| B1 | 禁止生成 Demo / 占位 / 示例代码 | `AI-020` |
| B2 | 禁止留 TODO / FIXME / HACK 标记 | `AI-021` |
| C3 | 禁止修改 `xpr/domain/` 任何文件 | G-1（Domain Freeze） |
| B4 | 禁止跳过类型提示（任何 public 函数） | `AI-024` |
| B5 | 禁止跳过异常处理 | `AI-026`、`C7` |
| B6 | 禁止跳过日志（关键路径必须有 structlog 日志） | `AI-025` |
| B7 | 禁止跳过测试（每个模块必须有对应单元测试） | `AI-026` |
| B8 | 禁止领域层 import 第三方库或基础设施层 | `AI-028`、`ARCH-011` |
| B9 | 禁止硬编码常量（交易对/周期/阈值/URL/密钥放配置） | `AI-029` |
| B10 | 禁止增加规范未定义的功能模块 | 用户指令 |
| B11 | 禁止跳跃执行步骤（Step N 必须验证通过后才能进入 Step N+1） | 本文件 |
| B12 | 禁止使用 `Any` 类型（除 DI 容器内部存储外） | `AI-024`、P0-005 |
| B13 | 禁止 `OKXAdapterError` 继承任何 Domain 异常 | C7（G-1） |
| B14 | 禁止 `Result[T, str]` 形式的下单/查单错误返回 | C8 |
| B15 | 禁止 `OKXRestClient` 直接实现 `MarketDataPort` | C9 |
| B16 | 禁止 `confirm=0` 的 K 线进入信号引擎 | MAP-001 Issue 02 |

### 0.3 执行规则

```
Step N 执行
    ↓
Step N 全量验证（ruff + mypy + pytest + lint-imports）
    ↓
验证通过 → 进入 Step N+1
验证失败 → 修复 → 重新验证 → 直到通过
    ↓
禁止跳跃
禁止创造额外模块
禁止修改 Domain（G-1）
```

---

## 1. M5 Contract Freeze 修订（必须全部落实）

### 1.1 C7 — Adapter Exception Boundary（P1）

新增 `adapters/okx/errors.py`：

```python
class OKXAdapterError(Exception):
    code: str = "OKX_ERROR"
    retryable: bool = False


class OKXAuthenticationError(OKXAdapterError):
    code = "OKX_AUTH"
    retryable = False


class OKXRateLimitError(OKXAdapterError):
    code = "OKX_RATE_LIMIT"
    retryable = True


class OKXNetworkError(OKXAdapterError):
    code = "OKX_NETWORK"
    retryable = True


class OKXInvalidResponseError(OKXAdapterError):
    code = "OKX_INVALID_RESPONSE"
    retryable = False
```

- 异常**只**在适配器层构造与抛出；不继承 Domain 异常（B13）。
- 携带 `code` + `retryable` + `message`，供 Application Layer 机器化处理。

### 1.2 C8 — Result 错误类型冻结（P1）

新增 `xpr/ports/errors.py`：

```python
class AdapterError(Exception):
    """端口层适配器错误基类。Result[T, AdapterError] 的 E 类型。"""
```

- 同步修改 `OrderPort` / `AccountPort` 中返回 `Result[T, str]` 的方法签名为 `Result[T, AdapterError]`。
- 适配器返回 `Failure(error=concrete_okx_err, reason=str)`，其中 `concrete_okx_err` 为 `OKXAdapterError` 实例（满足 `Result` 不变性，mypy 通过）。
- `AccountPort` 直接返回领域实体的方法（无 `Result`），失败时**上抛** `OKXAdapterError` 子类。
- 验证：`grep -rn "Result\[.*, str\]" xpr/adapters/ xpr/ports/` → 零匹配（AC8）。

### 1.3 C9 — WebSocket 生命周期冻结（P1）

`OKXWebSocketClient` 实现 `WSConnectionState` 状态机（DISCONNECTED→CONNECTING→CONNECTED→SUBSCRIBED→STREAMING→RECONNECTING）与 `connect/authenticate/subscribe/stream_candles/disconnect/_reconnect` 方法。
- `bootstrap.shutdown()` 必须调用 `ws_client.disconnect()`（幂等关闭）。
- 断线自动 `RECONNECTING` → 指数退避 → 恢复订阅 + 重新登录 + REST 对账。

### 1.4 MAP-001 Issue 01 — 模式 ≠ 方向

- OKX `posSide`（恒 `net`）= 账户模式，仅作参数/校验（`PositionSide.NET`）。
- 持仓方向由 `pos` 正负推导 → 冻结域 `Position.side: PositionSide`（LONG/SHORT/NONE）。
- **禁止**用 `PositionSide.LONG/SHORT` 表达 OKX `posSide` 模式（反例表）。
- 引入独立 `Direction` VO 属冻结域变更，走 C6，**M5 不做**。

### 1.5 MAP-001 Issue 02 — 未闭合 K 线不进信号

- `confirm=0` K 线仅缓存/展示；`stream_candles()` 只产出 `confirm=1`。
- 禁止 `confirm=0` 进入 `StrategyEngine` / `SignalGenerator`（B16）。

---

## 2. 端口实现映射（最终冻结）

| 端口 | 实现类 | 组合 |
|------|--------|------|
| `OrderPort` | `OKXRestClient` | REST |
| `AccountPort` | `OKXRestClient` | REST |
| `MarketDataPort` | `OKXMarketDataAdapter` | `OKXRestClient`（历史）+ `OKXWebSocketClient`（流式） |

> `OKXRestClient` 仅实现 `OrderPort + AccountPort`；`fetch_historical_candles` / `get_orderbook` 为助手方法，供 `OKXMarketDataAdapter` 委托（B15 禁止它直接实现 `MarketDataPort`）。

---

## 3. 缺失组件与目录

```
xpr/ports/errors.py              # AdapterError（C8，NEW）

adapters/okx/
├── __init__.py
├── errors.py                    # OKXAdapterError 层次（C7，NEW）
├── signer.py                    # OKXSigner(SecretProvider)（C10）
├── time_sync.py
├── rate_limiter.py
├── error_codes.py               # OKXErrorCode / classify() → OKXAdapterError
├── dto.py                       # OKX ↔ 领域映射（集中，MAP-001）
├── rest_client.py               # OKXRestClient（OrderPort + AccountPort）
├── ws_client.py                 # OKXWebSocketClient（C9 状态机）
├── market_data.py               # OKXMarketDataAdapter（MarketDataPort，NEW）
└── factory.py                   # build_okx_adapters()

xpr/entry/bootstrap.py           # configure() 注册 3 端口 + shutdown() 关闭 WS
```

---

## 4. 七步执行流程

### Step 1：基础设施件（无 IO，纯逻辑）

**操作**：
1. `xpr/ports/errors.py`：`AdapterError(Exception)`。
2. `adapters/okx/errors.py`：`OKXAdapterError` 层次（C7）。
3. `signer.py`：`OKXSigner(SecretProvider)`（C10），REST + WS 签名，测试向量对照 OKX 官方（`OKX-025`）。
4. `time_sync.py`：`TimeSync`。
5. `rate_limiter.py`：`TokenBucketRateLimiter`（按端点组分桶）。
6. `error_codes.py`：`classify(code) -> OKXAdapterError 子类`。

**验证**：`mypy --strict` + 单测（签名向量 / 限频并发 / 错误码全覆盖 / 异常层次）。

---

### Step 2：DTO 映射层

**操作**：`dto.py` 按 `MAP-001` 实现全部映射函数（`okx_order_to_domain` / `domain_order_to_okx` / `okx_candle_to_domain` / `okx_balance_to_domain` / `okx_position_to_domain` / `okx_state_to_status`）。

**关键点**：
- `Decimal` 精度、`NewType` 构造、`CandleInterval` 枚举收敛（M-2）。
- `pos` 正负 → `Position.side`；`posSide` 恒 `net`（Issue 01）。
- `confirm=0` 过滤（Issue 02）。

**验证**：单测覆盖每个 OKX 响应字段 + 边界（`OKX-182`）。

---

### Step 3：OKXRestClient（OrderPort + AccountPort）

**操作**：
1. 基于 `aiohttp.ClientSession`，注入 `OKXSigner(SecretProvider)` + `TimeSync` + `RateLimiter` + `Session`。
2. 同步修改 `OrderPort` / `AccountPort` 的 `Result[T, str]` → `Result[T, AdapterError]`（C8）。
3. `place_order` / `cancel_order` / `get_order_status` 返回 `Result[Order, AdapterError]`（`Failure(error=OKXXxxError(...), reason=...)`，禁止 `str`）。
4. 可重试错误指数退避 ≤3 次；不可重试绝不重试。
5. `asyncio.Lock` 订单串行化。
6. `fetch_historical_candles` / `get_orderbook` 作为助手方法。

**验证**：`aiohttp` mock 单测，覆盖成功 / `Failure[AdapterError]` 形态 / 限频重试 / 认证失败不重试 / 订单串行化（AC7/AC8）。

---

### Step 4：OKXWebSocketClient（WS 引擎 + 生命周期）

**操作**：
1. 基于 `websockets`，公有频道 + 私有频道登录（`OKX-027`）。
2. 实现 C9 状态机 `WSConnectionState` 与 `connect/authenticate/subscribe/stream_candles/disconnect/_reconnect`。
3. `stream_candles()` 仅产出 `confirm=1`；`confirm=0` 由 `dto.okx_candle_to_domain()` 返回 `None`，必须在 Adapter 内过滤，禁止 `AsyncIterator[Candle | None]` 跨端口边界（AC10-ADD）。
4. 心跳 30s 无 pong → `RECONNECTING` → 指数退避 → 恢复订阅 + 重新登录 + REST 对账。
5. 序号/时间戳连续性校验，缺口触发 REST 补单。

**验证**：WS mock 单测，覆盖状态机流转 / 推送解析 / 双周期订阅 / 重连全链路（AC10/AC11）。

---

### Step 4b：OKXMarketDataAdapter（组合 rest + ws）

**操作**：`class OKXMarketDataAdapter(MarketDataPort)`，持有 `OKXRestClient` + `OKXWebSocketClient`。
- `subscribe_candles` / `unsubscribe_candles`：委托 `ws_client` 管理 `15m`+`1H`。
- `fetch_historical_candles`：委托 `rest_client`。
- `get_latest_tick` / `get_orderbook`：优先 WS 缓存，缺失回退 `rest_client`。
- `stream_candles()`：委托 `ws_client.stream_candles()`。

**验证**：单测（mock rest+ws）确认委托正确、双周期订阅一致（AC2）。

---

### Step 5：适配器装配 + DI 注册

**操作**：
1. `factory.py`：`build_okx_adapters(config, secrets, mode) -> tuple[OrderPort, MarketDataPort, AccountPort]`。
2. `paper` 模式：demo URL + `x-simulated-trading: 1`；`live` 模式：实盘 URL。
3. `bootstrap.py`：`configure()` 按 `mode` 注册 3 端口；`shutdown()` 调用 `ws_client.disconnect()`。

**验证**：单测 factory 返回三端口实例；bootstrap paper 注册 + shutdown 关闭成功（AC12）。

---

### Step 6：配置与密钥接线确认

**操作**：确认 `OKXConfig` 字段满足 M5；`SecretProvider` 命名 `XPR_OKX__API_KEY/SECRET_KEY/PASSPHRASE`。

**验证**：`paper.yaml` / `live.yaml` 加载 + `has_credentials()` 校验。

---

### Step 7：集成测试（demo 环境冒烟）

**操作**：`tests/integration/okx/` 下单→查→撤 全链路 + 行情流式 + 断线重连，标记 `@pytest.mark.integration`；实盘标记 `@pytest.mark.live`（默认跳过）。

**验证**：`pytest -m integration`（需 demo 凭证，CI 按需触发，AC13）。

---

## 5. 每步完成后的全量验证

每个 Step 完成后运行（任一失败则修复后重新验证，不可跳过）：

```bash
# 1. 代码格式
ruff format --check xpr/ tests/

# 2. 代码检查
ruff check xpr/ tests/

# 3. 类型检查
mypy --strict xpr/

# 4. 架构依赖检查
lint-imports

# 5. 单元测试 + 覆盖率
pytest -m "unit and not slow" --cov=xpr --cov-report=term-missing --cov-fail-under=90
```

---

## 6. 验收清单

### 6.1 M5 验收标准（MS-005）

| # | 验收项 | 验证方式 | 通过条件 |
|---|--------|---------|---------|
| AC1 | 3 端口实现 | `isinstance` 检查 | `OrderPort`+`MarketDataPort`+`AccountPort` |
| AC2 | `OKXMarketDataAdapter` 实现 `MarketDataPort` | 类型 + 单测 | 非 `OKXRestClient`（B15） |
| AC3 | 签名器官方向量 | `test_signer.py` | 全绿（`OKX-025`） |
| AC4 | DTO 全字段覆盖 | `test_dto.py` | 全绿（`OKX-062`） |
| AC5 | 错误码全分类 | `test_error_codes.py` | 全绿（`OKX-150`） |
| AC6 | 限频并发正确 | `test_rate_limiter.py` | 全绿（`OKX-181`） |
| AC7 | 重试 ≤3 + 不可重试不重试 | `test_rest_client.py` | 全绿（`OKX-151/156`） |
| AC8 | `Result[T, AdapterError]` 无 `str` | `grep "Result\[.*, str\]"` | 零匹配（C8） |
| AC9 | `OKXAdapterError` 层次 + `retryable` | `test_errors.py` | 全绿（C7） |
| AC10 | WS 状态机 + `disconnect()` 被 bootstrap 调用 | 单测 + bootstrap 单测 | 全绿（C9） |
| AC10-ADD | `stream_candles()` 类型纯净：仅 `AsyncIterator[Candle]`；`None` 过滤在 Adapter 内，禁止跨端口边界 | 单测 + grep | 全绿（C9/Issue 02） |
| AC11 | WS 重连+对账+补单 | `test_ws_client.py` + integration | 全绿（`OKX-160~177`） |
| AC12 | Bootstrap 注册 + shutdown | 单测 | 全绿（`ARCH-066`） |
| AC13 | paper demo 冒烟 | `pytest -m integration` | 全绿（`OKX-188`） |
| AC14 | Domain 零改动 | `git diff --stat xpr/domain/` | 空（G-1） |
| AC15 | import-linter 4 契约 KEPT | `lint-imports` | 全绿 |
| AC16 | 覆盖率 ≥ 90% | `pytest --cov-fail-under=90` | 通过 |

### 6.2 Contract Freeze 修订验收

| 项 | 验收方式 |
|----|---------|
| C7 | `adapters/okx/errors.py` 存在；`OKXAdapterError` 不继承 Domain 异常 |
| C8 | `xpr/ports/errors.py` 存在；`grep "Result\[.*, str\]"` 零匹配 |
| C9 | `ws_client.py` 含 `WSConnectionState` 六态 + `disconnect()`；bootstrap 调用 |
| Issue 01 | `dto.py` `pos` 正负 → `Position.side`；`posSide` 恒 `net` |
| Issue 02 | `stream_candles()` 过滤 `confirm=0`；单测覆盖 |

---

## 7. 红线检查表

| 红线 | 检查方式 | 通过条件 |
|------|---------|---------|
| `AI-020` 不生成 demo 代码 | 全文件扫描 | 无 demo/placeholder/example |
| `AI-021` 不留 TODO | `grep -rn "TODO\|FIXME\|HACK" xpr/` | 零匹配 |
| `AI-024` 不跳过类型提示 | `mypy --strict` | 零错误 |
| `AI-025` 不跳过日志 | 关键路径检查 | structlog 日志存在 |
| `AI-026` 不跳过测试 | `pytest --cov-fail-under=90` | 通过 |
| `AI-028` 领域层不 import 基础设施 | `lint-imports` | domain-isolation 通过 |
| `AI-029` 不硬编码 | 代码审查 | 常量在 constants.py / config |
| `AI-030` 不用 Any（除 DI 内部） | `grep -rn ": Any" xpr/domain/` | 零匹配 |
| `AI-031` 异常有层次 | 代码检查 | `OKXAdapterError(AdapterError)` |
| `AI-032` 配置外部化 | 代码检查 | 无硬编码 URL/密钥 |
| G-1 | Domain 零改动 | `git diff xpr/domain/` | 空 |

---

## 8. import-linter 契约（沿用 M1，M5 保持）

```toml
[tool.importlinter]
root_package = "xpr"

[[tool.importlinter.contracts]]
name = "Domain layer has no external dependencies"
type = "forbidden"
source_modules = ["xpr.domain"]
forbidden_modules = [
    "xpr.adapters", "xpr.infrastructure", "xpr.use_cases", "xpr.entry", "xpr.ports",
    "aiohttp", "redis", "sqlalchemy", "pydantic",
]

[[tool.importlinter.contracts]]
name = "Use cases depend only on domain and ports"
type = "forbidden"
source_modules = ["xpr.use_cases"]
forbidden_modules = ["xpr.adapters", "xpr.infrastructure", "xpr.entry"]

[[tool.importlinter.contracts]]
name = "Adapters depend only on domain, ports and infrastructure"
type = "forbidden"
source_modules = ["xpr.adapters"]
forbidden_modules = ["xpr.use_cases", "xpr.entry"]

[[tool.importlinter.contracts]]
name = "Ports have no technical dependencies"
type = "forbidden"
source_modules = ["xpr.ports"]
forbidden_modules = [
    "xpr.adapters", "xpr.infrastructure", "xpr.use_cases", "xpr.entry",
    "aiohttp", "redis", "sqlalchemy", "pydantic",
]
```

> `xpr/ports/errors.py` 的 `AdapterError` 为端口层自有类型，不违反 `port-purity`。

---

## 9. 执行顺序图

```
C1–C9 Contract Freeze 全过 + 本文件批准
  │    tag m5-start-v1.0
  ↓
Step 1: 基础设施件（ports/errors + errors + signer/time_sync/rate_limiter/error_codes）
  │    验证: mypy + 单测
  ↓
Step 2: DTO 映射层（MAP-001）
  │    验证: mypy + test_dto
  ↓
Step 3: OKXRestClient（OrderPort + AccountPort，Result[T, AdapterError]）
  │    验证: mypy + test_rest_client（含端口签名同步）
  ↓
Step 4: OKXWebSocketClient（C9 状态机）
  │    验证: mypy + test_ws_client
  ↓
Step 4b: OKXMarketDataAdapter（MarketDataPort，组合 rest+ws）
  │    验证: mypy + test_market_data
  ↓
Step 5: 适配器装配 + Bootstrap DI + shutdown
  │    验证: factory + bootstrap 单测
  ↓
Step 6: 配置/密钥接线确认
  │    验证: paper/live 配置加载
  ↓
Step 7: 集成测试（demo 冒烟）
  │    验证: pytest -m integration
  ↓
全量门禁绿 → tag m5-complete-v1.0
```

---

## 10. 禁止行为清单（最终确认）

WorkBuddy 在执行本指令时，以下行为绝对禁止：

1. **禁止**创建本文件未定义的模块或文件（除测试）。
2. **禁止**修改架构分层（domain/ports/use_cases/adapters/infrastructure/entry）。
3. **禁止**在领域层使用任何第三方库。
4. **禁止**使用 `Any` 类型（DI 容器内部存储除外）。
5. **禁止**留 TODO/FIXME/HACK。
6. **禁止**跳过任何 Step 的验证。
7. **禁止**在验证失败时继续下一步。
8. **禁止**修改 `xpr/domain/` 任何文件（G-1，Domain Freeze）。
9. **禁止** `OKXAdapterError` 继承 Domain 异常（C7）。
10. **禁止** `Result[T, str]` 形式的下单/查单错误（C8）。
11. **禁止** `OKXRestClient` 直接实现 `MarketDataPort`（C9）。
12. **禁止** `confirm=0` K 线进入信号引擎（MAP-001 Issue 02）。
13. **禁止**生成与本文件修正方案不一致的代码。

---

*本文件是 MS-005 的唯一施工指令。WorkBuddy 必须严格按本文件执行。M5 受 `domain-frozen-v1.0` 纪律约束。*
