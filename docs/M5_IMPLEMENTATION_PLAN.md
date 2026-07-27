# Milestone 5 Implementation Plan
# XPR 量化交易系统 — OKX 交易所适配器与执行层

> **规则 `MS-005`**：实现 OKX V5 交易所适配器，落地 `OrderPort` / `MarketDataPort` / `AccountPort` 三个面向交易所的端口，建立 Domain → Ports → External World 的第一条真实链路。
>
> 本文件依据 `AI-080` 设计方案要求编制，涵盖 11 个部分。
>
> **前置里程碑**：`Domain Freeze v1.0`（tag `domain-frozen-v1.0`）已批准，七上下文审查 7/7 通过、CDC Review C1–C5 通过（见 `docs/reviews/cdc-review.md`）。
>
> **编写日期**：2026-07-24 · **状态：✅ M5 Contract Frozen v1.0（C1–C9 全过，可生成 `MS-005-EXECUTION-PROMPT.md` 并打 `m5-start-v1.0`）**

---

## 0. 治理前提（Domain Freeze 纪律）

M5 是 Domain 冻结后的第一个实现里程碑，必须遵守以下纪律：

| # | 纪律 | 依据 |
|---|------|------|
| G-1 | **Domain 层只读**。M5 仅新增 `adapters/okx/`、`xpr/ports/errors.py`（端口层，非 Domain）与测试，不得修改 `xpr/domain/` 任何文件 | `domain-frozen-v1.0` 批准结论 |
| G-2 | 若 M5 发现 Domain 类型无法映射 OKX（P0/P1 阻塞），须走**冻结例外流程**：CDC 复核 → ADR-013 边界确认 → 用户批准 → 小修改 + 新 tag，不得自行改 Domain | `ADR-012`、`REVIEW_PROCESS.md §8` |
| G-3 | 不引入预测型抽象（`RiskContext`、`Currency` NewType、`Direction` VO 等）；映射只做"已证实需要"的转换 | `ADR-012` |
| G-4 | `risk` 与 `fund_safety` 边界不变：M5 适配器**只**实现交易前/交易后链路，不得把 Emergency Stop / Kill Switch 逻辑写进 OKX 适配器 | `ADR-013` |
| G-5 | 所有代码仍受 13 条 AI 红线约束（`AI-020` 无 demo / `AI-021` 无 TODO / `AI-024` 类型提示 / `AI-026` 测试 / `AI-028` 分层 / `AI-029` 不硬编码 / `AI-030` 无 Any / `AI-031` 异常层次 / `AI-032` 配置外部化） | `00_AI_DEVELOPMENT_SPEC.md` |

---

## 1. 当前项目状态

### 1.1 已完成资产

| 资产 | 状态 | 说明 |
|------|------|------|
| 领域层（7 上下文） | ✅ 冻结 | `domain-frozen-v1.0`，M1–M4 完成，CDC 通过 |
| 端口层（6 ABC） | ✅ 已定义 | `OrderPort` / `MarketDataPort` / `AccountPort` / `RiskPort` / `NotificationPort` / `RepositoryPort` |
| 基础设施配置 | ✅ 已存在 | `OKXConfig`（`xpr/infrastructure/config/schema.py:175`）、`SecretProvider`/`EnvSecretProvider`（`xpr/infrastructure/config/secrets.py`） |
| DI 容器 | ✅ 已存在 | `DIContainer`，支持类型注册（`container.register(OrderPort, impl)`） |
| Bootstrap | ✅ 已存在 | `ApplicationBootstrap` 已注册 `SystemConfig`/`RuntimeMode` + 引擎/Redis；端口注册位待 M5 填充 |
| 数据库/Redis 适配器 | ✅ 已存在 | M4 完成，承担 `RepositoryPort` / `RiskPort` |
| OKX 规范 | ✅ 已存在 | `specs/08_OKX_API_STANDARD.md`（OKX-001~189） |
| `adapters/okx/` | ⚠️ 空包 | 仅 `__init__.py`（docstring） |
| `Result[T, E]` | ✅ 已冻结 | `xpr/domain/shared/result.py`，`Success[T] \| Failure[E]`，`Failure.error: E` + `Failure.reason: str`，**E 不变** |

### 1.2 端口实现归属（最终冻结，见 C8/C9 修订）

| 端口 | M5 实现方 | 说明 |
|------|-----------|------|
| `OrderPort` | `OKXRestClient` | 下单/撤单/查单（REST） |
| `AccountPort` | `OKXRestClient` | 余额/仓位/杠杆（REST） |
| `MarketDataPort` | **`OKXMarketDataAdapter`** | 组合 `OKXRestClient`（历史/快照）+ `OKXWebSocketClient`（流式）；**不再由 `OKXRestClient` 直接承担**（C9 修订） |
| `RiskPort` | Redis 适配器（M4 已完成） | 不参与 M5 |
| `NotificationPort` | 延后（M15 Dashboard） | M5 不实现 |
| `RepositoryPort` / `EventStorePort` | 数据库适配器（M4 已完成） | 不参与 M5 |

> `OKXRestClient` 仅实现 `OrderPort + AccountPort`；其 `fetch_historical_candles` / `get_orderbook` 作为**历史/快照助手方法**暴露，供 `OKXMarketDataAdapter` 委托调用，自身不实现 `MarketDataPort`。

### 1.3 依赖就绪

`pyproject.toml` 已声明 `aiohttp>=3.9`（REST）与 `websockets>=12.0`（WS），无需新增运行时依赖。

---

## 2. M5 Contract Freeze Checklist（编码前门禁）

> **本检查表是 M5 的"冻结前质量闸口"（类比 Domain Freeze 的 CDC Review）。全部 ✅ 后方可进入 Step 1 编码。最终修订：C1–C9 全过（用户终审 2026-07-24，PASS WITH MINOR AMENDMENTS）。**

### C1 — OKX Mapping Table ✅ 已交付

- 交付物：`docs/mapping/okx-domain-mapping.md`（`MAP-001`，状态：**Frozen**）
- 覆盖：订单请求/响应、订单状态机、K线/Tick/OrderBook、余额/仓位、合约规格、时间/签名、错误码
- 每一条映射标注 OKX 规则 ID 与方向；集中在 `adapters/okx/dto.py` 实现并有单测

### C2 — Adapter Boundary（适配器边界）

- 依赖方向：`adapters/okx/` → `ports/` → `domain/`（单向）
- 允许：`adapters/okx` import `xpr.domain.*`、`xpr.ports.*`、`xpr.infrastructure.*`
- 禁止：`xpr.domain.*` import `xpr.adapters.*`（由 import-linter `domain-isolation` 契约强制）
- 禁止：`adapters/okx` import `xpr.use_cases.*`、`xpr.entry.*`（由 `adapter-deps` 契约强制）
- **已关闭风险**：`Interval`/`CandleInterval` 双轨问题已在 M9 关闭——领域侧统一 `CandleInterval`，OKX 字符串在 `dto.py` 收敛（`MAP-002`、`CDC-4`）

### C3 — Secret Boundary（密钥边界）

- 链路：`.env` → `ConfigLoader`（加载到 `os.environ`）→ `SecretProvider.get_secret("XPR_OKX__API_KEY")` → `OKXRestClient`/`OKXWebSocketClient` 构造参数
- **Domain 永远不知道** `API_KEY` / `SECRET_KEY` / `PASSPHRASE`
- 凭证不出现在代码、日志（`CODE-090` 脱敏）、镜像
- 实盘/模拟凭证物理隔离（`OKX-016`）；`OKXConfig.has_credentials()` 校验 paper/live 环境必须配置完整凭证（`schema.py:330`）

### C4 — Paper Trading First（严格模拟盘优先）

- 节奏：`Backtest`（已有框架）→ `Paper`（OKX demo）→ `Small Live` → `Full Live`（决策 D6）
- M5 编码与单测**不依赖**真实资金；集成测试用 OKX **demo 环境**（`OKX-011`、`OKX-188`）
- `paper` 环境自动注入 `x-simulated-trading: 1` header 并使用模拟 WS URL（`OKX-014/015`）
- 实盘相关测试标记 `@pytest.mark.live`，仅手动触发（`OKX-189`）

### C5 — Tag 里程碑约定

```
domain-frozen-v1.0        ← 已完成
        │
        ▼
m5-start-v1.0              ← 本计划批准 + Checklist C1–C9 全过
        │
        ▼
m5-complete-v1.0           ← 适配器完成 + 全量门禁绿 + paper demo 冒烟通过
```

> 后续 M6–M18 沿用此约定：`m{n}-start` / `m{n}-complete`，使 Milestone 边界可追踪。

### C6 — Domain Freeze 例外通道（G-2 落实）

若编码中发现必须改 Domain：
1. 记录具体问题（哪个端口方法无法映射到现有域类型）
2. 运行 CDC 复核（C1–C5）确认非适配器侧可解
3. 提交 ADR（引用 `ADR-013` 边界）说明最小修改
4. 用户批准 → 小修改 → 新 tag `domain-frozen-v1.1`（或 `m5-domain-fix`）
5. 禁止在 M5 分支内静默改 Domain

> **已知 C6 候选（冻结期内不做）**：`Position.direction: Direction` 独立 VO（拆分 `PositionSide.NET` 与 `LONG/SHORT`，见 MAP-001 Issue 01）。属冻结域变更，须走例外流程。

### C7 — Adapter Exception Boundary（★新增，P1 修订）

适配器必须有**自己的异常层次**，禁止把 OKX 原始异常或裸 `Exception` 直接上抛到应用层/领域。

**新增 `adapters/okx/errors.py`**：

```python
class OKXAdapterError(Exception):
    """OKX 适配器异常基类（不继承任何 Domain 异常）。"""
    code: str = "OKX_ERROR"
    retryable: bool = False


class OKXAuthenticationError(OKXAdapterError):
    code = "OKX_AUTH"
    retryable = False          # 认证失败绝不重试，触发 CRITICAL 停止交易


class OKXRateLimitError(OKXAdapterError):
    code = "OKX_RATE_LIMIT"
    retryable = True           # 指数退避重试（≤3 次）


class OKXNetworkError(OKXAdapterError):
    code = "OKX_NETWORK"
    retryable = True           # 网络错误可重连/重试


class OKXInvalidResponseError(OKXAdapterError):
    code = "OKX_INVALID_RESPONSE"
    retryable = False          # 响应结构异常，需人工排查
```

**边界规则**：

```
OKX Exception / HTTP 错误 / OKX code
        │  dto 层或 client 层转换
        ▼
OKXAdapterError（或子类）
        │  上抛到 Application Layer
        ▼
Application Layer 捕获 → 转换为 Domain Event / Recovery 策略
```

- **禁止**：`OKXAdapterError` 继承任何 Domain 异常（Domain 已冻结，G-1）
- **禁止**：适配器直接 `raise` 领域异常（如 `OrderError`/`AccountError`）替代 `OKXAdapterError`
- `OKXAdapterError` 携带 `code` + `retryable` + `message`，使上层可做机器化处理（如 `if err.retryable: backoff()`）

### C8 — Result 错误类型冻结（★新增，P1 修订）

`Result[T, str]` 的 str 错误不可机器处理（无法判断 `retryable`）。冻结为携带适配器异常的 `Result`。

**解析（分层关键）**：`Result[T, E]` 对 `E` 是**不变**的；端口层（`xpr/ports/`）不能 import 适配器层（`xpr/adapters/okx/errors.py`，port-purity 契约）。因此引入**端口层异常基类**：

**新增 `xpr/ports/errors.py`**（端口层，非 Domain，G-1 合规）：

```python
class AdapterError(Exception):
    """端口层适配器错误基类。
    所有交易所适配器失败经 Result 返回时，error 字段类型为 AdapterError 或其子类。
    适配器层定义具体子类（如 OKXAdapterError），但端口签名只依赖本基类。
    """
```

**契约**：

- 端口方法返回 `Result[T, str]` → 改为 `Result[T, AdapterError]`
- 适配器返回 `Failure(error=concrete_okx_err, reason=str)`，其中 `concrete_okx_err` 是 `OKXAdapterError` 实例（`OKXAdapterError(AdapterError)`，满足不变性，mypy 通过）
- `AccountPort` 直接返回领域实体（无 `Result`）的方法（如 `get_balance`），失败时**上抛** `OKXAdapterError` 子类，由 Application Layer 捕获
- 调用方模式：`if isinstance(result, Failure) and result.error.retryable: ...`

> 这是 M5 唯一的端口层（非 Domain）签名细化，在 Step 3 实现 `OKXRestClient` 时同步修改 `OrderPort`/`AccountPort` 的 `Result` 第二类型参数。

### C9 — WebSocket 生命周期冻结（★新增，P1 修订）

`OKXWebSocketClient` 必须显式管理连接生命周期，禁止"只暴露 `stream_candles()` 无状态控制"。

**新增 `WSConnectionState` 状态机**（置于 `adapters/okx/ws_client.py` 或 `errors.py`）：

```
DISCONNECTED
    │ connect()
    ▼
CONNECTING
    │ 握手成功
    ▼
CONNECTED
    │ authenticate()（私有频道登录）
    ▼
SUBSCRIBED
    │ 订阅确认
    ▼
STREAMING
    │ 心跳超时 / 连接断开
    ▼
RECONNECTING   ──(指数退避)──▶ CONNECTING
    │ 主动关闭
    ▼
DISCONNECTED
```

**必备方法**：

```python
async def connect(self) -> None: ...
async def authenticate(self) -> None: ...        # 私有频道登录（OKX-027）
async def subscribe(self, symbol, interval) -> None: ...
def stream_candles(self) -> AsyncIterator[Candle]: ...   # 仅 confirm=1 闭合 K 线；confirm=0 由 dto 返回 None，必须在本层丢弃，禁止向端口外透传 Candle | None（AC10-ADD）
async def disconnect(self) -> None: ...          # 幂等关闭，bootstrap.shutdown() 调用
async def _reconnect(self) -> None: ...          # 指数退避，恢复订阅 + 重新登录 + REST 对账
```

- 心跳 30s 无 pong → 5s 内进入 `RECONNECTING`；恢复后重订阅 + 重新登录 + REST 对账（`OKX-160~165`）
- 序号/时间戳连续性校验，缺口触发 REST 补单（`OKX-170~177`）
- **归属**：`disconnect()` 由 `ApplicationBootstrap.shutdown()` 统一调用，禁止散落各处的隐式关闭

### C10 — Signer 密钥注入（P2 建议，已采纳冻结）

`OKXSigner` 不直接持有明文三要素，改为接收 `SecretProvider`：

```python
class OKXSigner:
    def __init__(self, secrets: SecretProvider) -> None: ...
    # 内部通过 secrets.get_secret("XPR_OKX__API_KEY").get_secret_value() 取明文
```

- 支持未来 `Vault` / `AWS Secrets Manager` / Windows Credential Manager 不改动适配器
- `adapters/okx` 允许 import `xpr.infrastructure.config.secrets`（adapter-deps 仅禁 use_cases/entry）

### C11 — TimeSync 归属（Observation，不做）

`adapters/okx/time_sync.py` 在 M5 合理；未来 Binance/Bybit 也需对时，记录为 M15 候选 `infrastructure/time/`，**M5 不抽**（符合 ADR-012）。

---

## 3. 缺失组件（M5 待建清单）

| 组件 | 路径 | 说明 | 规则 ID |
|------|------|------|---------|
| 端口层错误基类 | `xpr/ports/errors.py` | `AdapterError(Exception)`（C8） | C8 |
| 适配器异常 | `adapters/okx/errors.py` | `OKXAdapterError` 层次（C7） | C7 |
| 签名器 | `adapters/okx/signer.py` | `OKXSigner(SecretProvider)`，HMAC-SHA256，测试向量 | `OKX-024~026`、`C10` |
| 时间同步 | `adapters/okx/time_sync.py` | 服务器对时，偏移 < 100ms | `OKX-029~030` |
| 限频器 | `adapters/okx/rate_limiter.py` | 令牌桶，按端点组分桶 | `OKX-040~048` |
| 错误码表 | `adapters/okx/error_codes.py` | 完整分类，未知归入未知类 | `OKX-140~150` |
| DTO 映射 | `adapters/okx/dto.py` | OKX JSON ↔ 领域类型（集中） | `OKX-062` |
| REST 客户端 | `adapters/okx/rest_client.py` | 实现 `OrderPort` + `AccountPort` + 历史/快照助手 | `OKX-101~136` |
| WS 客户端 | `adapters/okx/ws_client.py` | WS 引擎 + 生命周期状态机（C9）+ 私有频道 | `OKX-012~072`、`OKX-160~177` |
| 行情适配器 | `adapters/okx/market_data.py` | `OKXMarketDataAdapter(MarketDataPort)`，组合 rest+ws（C9） | `OKX-050~072` |
| 适配器装配 | `adapters/okx/factory.py` | 组装 rest+ws，注册到 DI | `OKX-016`、`OKX-017` |
| Bootstrap 接线 | `xpr/entry/bootstrap.py` | 注册 3 个端口实现 + `disconnect()` 关闭 | `ARCH-064~066` |
| 集成测试 | `tests/integration/okx/` | demo 环境冒烟，标记 `integration` | `OKX-180~189` |

---

## 4. 开发步骤

### Step 1：OKX 基础设施件（无 IO，纯逻辑，最高优先级单测）

- `xpr/ports/errors.py`：`AdapterError(Exception)`（C8 基础）
- `adapters/okx/errors.py`：`OKXAdapterError` 层次 + `retryable`/`code`（C7）
- `signer.py`：`OKXSigner(SecretProvider)`，REST + WS 两套签名（`OKX-024`/`OKX-027`），测试向量来自 OKX 官方文档（`OKX-025`）
- `time_sync.py`：`TimeSync` 偏移计算与 `now_iso()`
- `rate_limiter.py`：按端点组分桶的 `TokenBucketRateLimiter`，`acquire()` 阻塞
- `error_codes.py`：错误码 → 分类枚举（可重试/认证/参数/未知），`classify(code)` 函数
- **验证**：`mypy --strict` + 单测（签名向量、限频并发、错误码全覆盖）

### Step 2：DTO 映射层

- `dto.py`：按 `docs/mapping/okx-domain-mapping.md` 实现全部映射函数（`okx_order_to_domain` / `domain_order_to_okx` / `okx_candle_to_domain` / `okx_balance_to_domain` / `okx_position_to_domain` / `okx_state_to_status` 等）
- 集中处理 `Decimal` 精度、`NewType` 构造、枚举收敛、状态机映射
- **验证**：单测覆盖每个 OKX 响应字段（`OKX-182`），含边界（空值/异常 `state`/`confirm=0`）

### Step 3：OKXRestClient（实现 OrderPort + AccountPort）

- 基于 `aiohttp.ClientSession`，注入 `OKXSigner(SecretProvider)` + `TimeSync` + `RateLimiter` + `Session`
- 同步修改 `OrderPort`/`AccountPort` 的 `Result[T, str]` → `Result[T, AdapterError]`（C8）
- `place_order` 返回 `Result[Order, AdapterError]`（`OKX-110/111`）：成功 `Success(order)`，失败 `Failure(error=OKXXxxError(...), reason=...)`，绝不返回 `str`
- 重试：可重试错误（`retryable=True`）指数退避 ≤3 次（`OKX-151~154`）；不可重试错误绝不重试（`OKX-156`）
- 订单串行化：`asyncio.Lock` 防止并发下单竞态（`OKX-109`）
- `fetch_historical_candles`（分页 300/页，`OKX-127`）、`get_orderbook`（全量基线，`OKX-128`）作为**助手方法**暴露
- **验证**：单测用 `aiohttp` mock（`ClientSession` 替身），覆盖成功/限频重试/认证失败/`Failure[AdapterError]` 形态

### Step 4：OKXWebSocketClient（WS 引擎 + 生命周期）

- 基于 `websockets`，公有频道行情 + 私有频道登录（`OKX-027`）
- 实现 C9 状态机 `WSConnectionState`：`connect/authenticate/subscribe/stream_candles/disconnect/_reconnect`
- `stream_candles()` 异步生成器，仅 `confirm=1` 的闭合 K 线送出（`OKX-061`）
- 重连：心跳 30s 无 pong → `RECONNECTING` → 指数退避 → 恢复订阅 + 重新登录 + REST 对账（`OKX-160~165`）
- 序号/时间戳连续性校验，缺口触发 REST 补单（`OKX-170~177`）
- **验证**：WS mock（本地 `websockets.server`），覆盖推送解析/状态机流转/重连全链路

### Step 4b：OKXMarketDataAdapter（组合 rest + ws，实现 MarketDataPort）

- `class OKXMarketDataAdapter(MarketDataPort)`：持有 `OKXRestClient` + `OKXWebSocketClient`
- `subscribe_candles`/`unsubscribe_candles`：委托 `ws_client` 并管理 `15m`+`1H` 双周期（`OKX-056`）
- `fetch_historical_candles`：委托 `rest_client.fetch_historical_candles`
- `get_latest_tick`/`get_orderbook`：优先 WS 缓存，缺失时回退 `rest_client`
- `stream_candles()`：委托 `ws_client.stream_candles()`
- **验证**：单测适配器（mock rest+ws）确认委托正确、双周期订阅

### Step 5：适配器装配 + DI 注册

- `factory.py`：`build_okx_adapters(config, secrets, mode) -> tuple[OrderPort, MarketDataPort, AccountPort]`，构造 `OKXRestClient` + `OKXWebSocketClient` + `OKXMarketDataAdapter`
- `paper` 模式：demo URL + `x-simulated-trading: 1`；`live` 模式：实盘 URL
- `bootstrap.py`：`configure()` 按 `mode` 调用 factory 并 `container.register(...)`；`shutdown()` 调用 `ws_client.disconnect()`（C9）
- **验证**：单测 factory 返回三端口实例；bootstrap 在 paper 模式注册 + shutdown 关闭成功

### Step 6：配置与密钥接线确认

- 确认 `OKXConfig` 字段满足 M5 需求；如需补充（如 `request_timeout`、`rate_limit`）走 M2 schema 扩展（不得改 Domain）
- `SecretProvider` 密钥命名：`XPR_OKX__API_KEY` / `XPR_OKX__API_SECRET` / `XPR_OKX__API_PASSPHRASE`（`secrets.py:30`，M8 TECH-DEBT-008 统一）
- **验证**：`paper.yaml` / `live.yaml` 配置加载 + `has_credentials()` 校验（`schema.py:330`）

### Step 7：集成测试（demo 环境冒烟）

- `tests/integration/okx/`：下单→查单→撤单 全链路（demo），标记 `@pytest.mark.integration`（`OKX-188`）
- 重连/补单集成测试（`OKX-184/185`）
- 实盘测试标记 `@pytest.mark.live`，默认跳过（`OKX-189`）
- **验证**：`pytest -m integration`（需 demo 凭证，CI 中按需触发）

---

## 5. 文件创建计划

```
xpr/ports/
└── errors.py              # AdapterError(Exception) — 端口层错误基类（C8，NEW）

adapters/okx/
├── __init__.py            # 模块 docstring（已存在，补充职责说明）
├── errors.py              # OKXAdapterError 层次（C7，NEW）
├── signer.py              # OKXSigner(SecretProvider)（C10）
├── time_sync.py           # TimeSync
├── rate_limiter.py        # TokenBucketRateLimiter
├── error_codes.py         # OKXErrorCode / classify()
├── dto.py                 # OKX ↔ 领域映射（集中）
├── rest_client.py         # OKXRestClient（OrderPort + AccountPort + 历史/快照助手）
├── ws_client.py           # OKXWebSocketClient（WS 引擎 + 生命周期状态机 C9）
├── market_data.py         # OKXMarketDataAdapter（MarketDataPort，组合 rest+ws，NEW）
└── factory.py             # build_okx_adapters()

xpr/entry/bootstrap.py     # 修改：configure() 注册 3 端口 + shutdown() 关闭 WS（已是 M5 预留位）

tests/unit/adapters/okx/
├── test_errors.py         # OKXAdapterError 层次 + retryable
├── test_signer.py
├── test_time_sync.py
├── test_rate_limiter.py
├── test_error_codes.py
├── test_dto.py
├── test_rest_client.py
├── test_ws_client.py
└── test_market_data.py    # OKXMarketDataAdapter 委托

tests/integration/okx/
├── conftest.py
├── test_order_flow.py     # demo 环境冒烟
├── test_market_stream.py
└── test_reconnect.py
```

**文件数估算**：端口层 1 + 适配器 10 + bootstrap 改动 1 + 单测 9 + 集成 4 ≈ **25 个新增/改动文件**。

---

## 6. 模块接口设计（关键签名）

### 6.1 `xpr/ports/errors.py`（C8）

```python
class AdapterError(Exception):
    """端口层适配器错误基类。Result[T, AdapterError] 的 E 类型。"""
```

### 6.2 `adapters/okx/errors.py`（C7）

```python
class OKXAdapterError(AdapterError):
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

### 6.3 `signer.py`（C10）

```python
class OKXSigner:
    """OKX V5 HMAC-SHA256 签名器（OKX-024~026）。"""
    def __init__(self, secrets: SecretProvider) -> None: ...
    def sign_rest(self, timestamp: str, method: str, request_path: str, body: str) -> dict[str, str]: ...
    def sign_ws(self, timestamp: str) -> dict[str, str]: ...  # prehash: ts + 'GET' + '/users/self/verify'
```

### 6.4 `dto.py`（集中映射，遵循 `MAP-001`）

```python
def okx_state_to_order_status(state: str) -> OrderStatus: ...       # OKX-074~078
def okx_candle_to_domain(inst_id: str, channel: str, row: list[str]) -> Candle: ...  # OKX-050/057~061
def domain_order_to_okx_request(req: OrderRequest) -> dict[str, str]: ...  # OKX-089~100
def okx_balance_to_domain(detail: dict[str, str]) -> Balance: ...   # OKX-130
def okx_position_to_domain(pos: dict[str, str]) -> Position: ...    # OKX-131（pos 正负 → Position.side）
```

### 6.5 `rest_client.py`

```python
class OKXRestClient(OrderPort, AccountPort):
    """OKX REST 适配器（OKX-017/101~136）。"""
    def __init__(self, config: OKXConfig, signer: OKXSigner,
                 time_sync: TimeSync, limiter: TokenBucketRateLimiter,
                 session: aiohttp.ClientSession) -> None: ...
    async def place_order(self, request: OrderRequest) -> Result[Order, AdapterError]: ...
    async def cancel_order(self, client_order_id: ClientOrderId) -> Result[Order, AdapterError]: ...
    async def get_balance(self) -> Balance: ...                     # 失败上抛 OKXAdapterError
    async def get_position(self, symbol: Symbol) -> Position | None: ...
    async def get_account_summary(self) -> AccountSummary: ...
    async def set_leverage(self, symbol: Symbol, leverage: int) -> None: ...
    async def fetch_historical_candles(self, symbol, interval, start, end) -> list[Candle]: ...  # 助手方法
```

### 6.6 `ws_client.py`（C9 生命周期）

```python
class WSConnectionState(Enum):
    DISCONNECTED = "disconnected"
    CONNECTING = "connecting"
    CONNECTED = "connected"
    SUBSCRIBED = "subscribed"
    STREAMING = "streaming"
    RECONNECTING = "reconnecting"


class OKXWebSocketClient:
    """OKX WS 引擎（OKX-012~072/160~177）。"""
    def __init__(self, config: OKXConfig, signer: OKXSigner, limiter, session) -> None: ...
    async def connect(self) -> None: ...
    async def authenticate(self) -> None: ...
    async def subscribe(self, symbol: Symbol, interval: CandleInterval) -> None: ...
    def stream_candles(self) -> AsyncIterator[Candle]: ...
    async def disconnect(self) -> None: ...
    async def _reconnect(self) -> None: ...
```

### 6.7 `market_data.py`（C9 组合）

```python
class OKXMarketDataAdapter(MarketDataPort):
    """OKX 行情适配器：组合 REST（历史）+ WS（流式）（OKX-050~072）。"""
    def __init__(self, rest: OKXRestClient, ws: OKXWebSocketClient) -> None: ...
    async def subscribe_candles(self, symbol: Symbol, interval: CandleInterval) -> None: ...
    async def unsubscribe_candles(self, symbol: Symbol, interval: CandleInterval) -> None: ...
    def stream_candles(self) -> AsyncIterator[Candle]: ...
    async def fetch_historical_candles(self, symbol, interval, start, end) -> list[Candle]: ...
    async def get_latest_tick(self, symbol: Symbol) -> Tick | None: ...
    async def get_orderbook(self, symbol: Symbol, depth: int = 10) -> OrderBook | None: ...
```

### 6.8 `factory.py` + Bootstrap 接线

```python
def build_okx_adapters(config: OKXConfig, secrets: SecretProvider,
                       mode: RuntimeMode) -> tuple[OrderPort, MarketDataPort, AccountPort]: ...
# bootstrap.configure():
#   order, account = OKXRestClient(...)
#   ws = OKXWebSocketClient(...)
#   market = OKXMarketDataAdapter(order, ws)
#   container.register(OrderPort, order); register(MarketDataPort, market); register(AccountPort, account)
# bootstrap.shutdown():
#   await ws.disconnect()   # C9：统一关闭
```

---

## 7. 测试方案

### 7.1 单元测试（无外部 IO，mock 全部网络）

| 目标 | 文件 | 关键用例 |
|------|------|---------|
| 端口/适配器错误 | `test_errors.py` | `AdapterError`/`OKXAdapterError` 层次、`retryable` 标志正确 | 
| 签名向量 | `test_signer.py` | GET/POST/DELETE REST + WS 登录签名，对照 OKX 官方示例（`OKX-025/187`） |
| 时间同步 | `test_time_sync.py` | 偏移计算、ISO 对齐 |
| 限频器 | `test_rate_limiter.py` | 令牌桶并发、获取阻塞、配置缺失抛错（`OKX-181`） |
| 错误码 | `test_error_codes.py` | 全错误码分类覆盖，未知码归入未知类（`OKX-183`） |
| DTO | `test_dto.py` | 每个 OKX 响应字段映射 + 边界（空/异常 state/`confirm=0`/`pos` 正负 → side）（`OKX-182`） |
| REST | `test_rest_client.py` | 成功/`Failure[AdapterError]` 形态/限频重试≤3/认证失败不重试/订单串行化（`OKX-151/156/109`） |
| WS | `test_ws_client.py` | 状态机流转/推送解析/双周期订阅/重连恢复/补单（`OKX-184/185`） |
| 行情适配 | `test_market_data.py` | 委托 rest+ws 正确、双周期订阅一致 |

### 7.2 集成测试（demo 环境，按需触发）

| 目标 | 文件 | 标记 |
|------|------|------|
| 下单→查→撤 全链路 | `test_order_flow.py` | `@pytest.mark.integration`（`OKX-188`） |
| 行情流式 | `test_market_stream.py` | `@pytest.mark.integration` |
| 断线重连 | `test_reconnect.py` | `@pytest.mark.integration` |
| 实盘（手动） | 预留 | `@pytest.mark.live`（默认跳过，`OKX-189`） |

### 7.3 覆盖率与门禁

- 单元测试覆盖率 ≥ 90%（`CODE-123`）
- 全量门禁（每 Step 后）：`ruff format --check` + `ruff check` + `mypy --strict` + `lint-imports` + `pytest --cov-fail-under=90`

---

## 8. 风险分析

| # | 风险 | 等级 | 影响 | 缓解 |
|---|------|------|------|------|
| R1 | 领域层意外被改 | **高** | 违反 Domain Freeze（G-1） | import-linter `domain-isolation` + Code Review + 冻结例外流程（C6） |
| R2 | 签名/prehash 错误 | **高** | 所有请求 50102 拒单 | 测试向量对照官方文档（`OKX-025`），REST/WS 两套分别验证 |
| R3 | 限频触发封禁 | **中** | 交易中断 | 令牌桶 + 指数退避 + 限频使用率指标（`OKX-045~047`） |
| R4 | WS 断线丢消息 | **中** | 信号/订单状态滞后 | 心跳检测 + 重连（C9 状态机）+ REST 对账 + 补单（`OKX-160~177`） |
| R5 | 密钥泄漏 | **高** | 资金损失 | `SecretProvider` 不落地日志（`CODE-090`），绝不进 Domain（C3）；signer 经 `SecretProvider` 取密（C10） |
| R6 | 状态机非法转换 | **中** | 订单状态错乱 | 经 `OrderStateMachine.transition()`，REST 为准（`OKX-079/80`） |
| R7 | 双轨 Interval 回潮 | **低** | 破坏 CDC-4 | `dto.py` 收敛枚举，单测断言无裸字符串（`MAP-002`） |
| R8 | 模拟/实盘凭证混用 | **高** | 真实资金误操作 | 物理隔离 + `x-simulated-trading` 由环境决定（`OKX-016`） |
| R9 | WS 生命周期无人管理 | **中** | 谁重连/谁关闭不清 | C9 状态机 + `bootstrap.shutdown()` 统一 `disconnect()` |

---

## 9. 验收标准（AC）

| # | 验收项 | 验证方式 | 规则 ID |
|---|--------|---------|---------|
| AC1 | `adapters/okx/` 实现 OrderPort+MarketDataPort+AccountPort | `isinstance(client, (OrderPort, MarketDataPort, AccountPort))` | `ARCH-040/043/045` |
| AC2 | `OKXMarketDataAdapter` 实现 MarketDataPort（非 OKXRestClient） | 类型检查 + 单测 | C9 |
| AC3 | 签名器有官方向量测试 | `pytest test_signer.py` | `OKX-025` |
| AC4 | DTO 映射全字段覆盖 | `pytest test_dto.py` | `OKX-062` |
| AC5 | 错误码全分类覆盖 | `pytest test_error_codes.py` | `OKX-150` |
| AC6 | 限频器并发正确 | `pytest test_rate_limiter.py` | `OKX-181` |
| AC7 | 重试策略符合 ≤3 次 + 不可重试不重试 | `pytest test_rest_client.py` | `OKX-151/156` |
| AC8 | `Result[T, AdapterError]` 形态，无 `str` 错误 | `pytest` + `grep -n "Result\[.*, str\]" xpr/adapters` 零匹配 | C8 |
| AC9 | `OKXAdapterError` 层次 + `retryable` 字段 | `pytest test_errors.py` | C7 |
| AC10 | WS 生命周期状态机 + `disconnect()` 被 bootstrap 调用 | 单测状态机 + bootstrap 单测 | C9 |
| AC10-ADD | `stream_candles()` 类型纯净性：`MarketDataPort` 仅产出 `AsyncIterator[Candle]`；`dto.okx_candle_to_domain()` 对 `confirm=0` 返回的 `None` **必须在 `OKXMarketDataAdapter` / `OKXWebSocketClient` 内过滤**，禁止 `AsyncIterator[Candle | None]` 或 `Candle | None` 跨越端口边界进入 use-case / domain | 单测断言生成器不产出 `None` + `grep "AsyncIterator\[Candle \| None\]"` 零匹配 | C9 + Issue 02 |
| AC11 | WS 重连+对账+补单全链路 | `pytest test_ws_client.py` + integration | `OKX-160~177` |
| AC12 | Bootstrap 按 mode 注册端口 + shutdown 关闭 | 单测 factory + bootstrap | `ARCH-066` |
| AC13 | paper 模式 demo 冒烟通过 | `pytest -m integration`（demo 凭证） | `OKX-188` |
| AC14 | Domain 零改动 | `git diff --stat xpr/domain/` 为空 | G-1 |
| AC15 | import-linter 4 契约全 KEPT | `lint-imports` | `CICD-065` |
| AC16 | 覆盖率 ≥ 90% | `pytest --cov-fail-under=90` | `CODE-123` |

---

## 10. 依赖

M5 **不新增**运行时依赖（`aiohttp` / `websockets` 已在 `pyproject.toml` 声明）。开发依赖沿用 M1 套件（pytest / pytest-asyncio / pytest-mock / import-linter）。

---

## 11. 红线 / 架构契约 / 执行顺序 / Tag

### 11.1 红线对照（M5 专项）

| 红线 | M5 关注点 | 缓解 |
|------|-----------|------|
| `AI-020` 无 demo | `adapters/okx` 全为生产代码 | 集成测试用 demo 真实环境，非 mock demo |
| `AI-021` 无 TODO | 无占位 | 未完成能力走后续 Milestone，不在 M5 留 TODO |
| `AI-024` 类型提示 | 全部 public 函数 | `mypy --strict` |
| `AI-028` 分层 | 适配器不反向污染 Domain | `domain-isolation` + `adapter-deps` |
| `AI-029` 不硬编码 | 合约规格/URL 走配置 | `OKXConfig` + `instruments` 动态获取 |
| `AI-030` 无 Any | 适配器泛型处谨慎 | 仅 DI 内部存储可用 `Any`（P0-005 例外） |
| `AI-031` 异常层次 | `OKXAdapterError(AdapterError)`，不抛裸 `Exception`、不继承 Domain 异常 | C7 |
| `AI-032` 配置外部化 | 密钥/URL/限频走配置 | `SecretProvider` + `OKXConfig` |

### 11.2 import-linter 契约（沿用 M1，M5 必须保持）

- `domain-isolation`：`xpr.domain` 不 import `xpr.adapters`（AC15 核心）
- `adapter-deps`：`xpr.adapters` 不 import `xpr.use_cases` / `xpr.entry`（允许 `xpr.infrastructure`）
- `port-purity`：`xpr.ports` 不 import `xpr.adapters` / 第三方（`AdapterError` 为端口层自有类型，合规）
- `usecase-deps`：M5 不涉及用例层

### 11.3 执行顺序

```
C1–C9 Contract Freeze Checklist 全过（本计划批准）
  │  + 生成 MS-005-EXECUTION-PROMPT.md + tag m5-start-v1.0
  ↓
Step 1: 基础设施件（ports/errors + errors + signer/time_sync/rate_limiter/error_codes）
  ↓  验证: mypy + 单测
Step 2: DTO 映射层
  ↓  验证: mypy + test_dto（全字段）
Step 3: OKXRestClient（OrderPort + AccountPort，Result[T, AdapterError]）
  ↓  验证: mypy + test_rest_client（mock）+ 端口签名同步修改
Step 4: OKXWebSocketClient（生命周期状态机 C9）
  ↓  验证: mypy + test_ws_client（mock）
Step 4b: OKXMarketDataAdapter（MarketDataPort，组合 rest+ws）
  ↓  验证: mypy + test_market_data
Step 5: 适配器装配 + Bootstrap DI 注册 + shutdown
  ↓  验证: factory + bootstrap 单测
Step 6: 配置/密钥接线确认
  ↓  验证: paper/live 配置加载
Step 7: 集成测试（demo 冒烟）
  ↓  验证: pytest -m integration
  ↓
全量门禁绿 → tag m5-complete-v1.0
```

### 11.4 Tag 里程碑

```
domain-frozen-v1.0   ← 已完成（2026-07-24）
m5-start-v1.0        ← 本计划批准 + Checklist C1–C9 全过后打
m5-complete-v1.0     ← 适配器完成 + 门禁绿 + paper demo 冒烟通过
```

---

*本计划遵循 `AI-080` 设计方案要求编制。Contract Freeze Checklist（§2，C1–C9）全过且用户确认后，生成 `docs/MS-005-EXECUTION-PROMPT.md` 进入编码。M5 编码受 `domain-frozen-v1.0` 纪律约束（G-1~G-5）。*
