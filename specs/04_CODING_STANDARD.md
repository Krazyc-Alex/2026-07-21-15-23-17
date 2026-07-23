# 04_CODING_STANDARD — 编码规范

> **本文件定义 XPR 量化交易平台的编码标准——PEP 8 细则、类型提示、docstring、命名、import、异步模式、异常处理、日志、注释、常量、代码组织、测试代码规范。**
>
> 本文件将 `AI-040`~`AI-046`、`AI-050`、`AI-060`~`AI-062`、`AI-070`~`AI-071` 的代码质量要求细化为可执行的编码规则。
>
> 前置文件：`XPR_MASTER_SPEC.md`、`00_AI_DEVELOPMENT_SPEC.md`、`01_PROJECT_REQUIREMENTS.md`、`02_TECHNICAL_DESIGN.md`、`03_SYSTEM_ARCHITECTURE.md`

---

## 文档元信息

| 项目 | 值 |
|------|-----|
| 文件 ID | `CODE-000` |
| 版本 | 1.0.0 |
| 状态 | ACTIVE |
| 最后更新 | 2026-07-21 |

---

## 1. PEP 8 细则

> 依据 `AI-040`。本节将 PEP 8 落地为项目级强制细则，由 `ruff format` + `ruff check` 自动执行（依据 `AI-132`、`AI-135`）。

### 1.1 缩进与行宽

| 规则 | 要求 | 规则 ID |
|------|------|---------|
| 缩进 | 4 空格，禁止 Tab | `CODE-010` |
| 行宽 | 不超过 100 字符（依据 `AI-043`） | `CODE-011` |
| 换行 | 优先用括号隐式换行，其次用反斜杠（最后手段） | `CODE-012` |
| 空行 | 顶层函数/类之间 2 空行，方法之间 1 空行 | `CODE-013` |

### 1.2 空格

| 规则 | 要求 | 规则 ID |
|------|------|---------|
| 括号内 | 紧贴，无多余空格：`func(a, b)` 非 `func( a, b )` | `CODE-014` |
| 逗号后 | 1 空格：`[1, 2, 3]` | `CODE-015` |
| 运算符两侧 | 各 1 空格：`a + b`；关键字参数 `=` 两侧无空格：`func(a=1)` | `CODE-016` |
| 尾逗号 | 多行集合/调用末尾加尾逗号（便于 diff） | `CODE-017` |

### 1.3 引号

> **规则 `CODE-018`**：统一使用双引号字符串（`"text"`），与 `ruff format` 默认一致。字符串内含双引号时用单引号避免转义：`'He said "hi"'`。

---

## 2. 类型提示规范

> 依据 `AI-041`、`AI-133`（`mypy --strict`）。所有 public 函数/方法/类必须有完整 type hint。

### 2.1 基本要求

| 规则 | 要求 | 规则 ID |
|------|------|---------|
| public 函数 | 参数 + 返回值必须有 type hint | `CODE-020` |
| private 函数 | 鼓励但非强制（`_` 前缀方法） | `CODE-021` |
| 变量 | 复杂类型必须标注，简单类型可省略 | `CODE-022` |
| 容器类型 | 必须用泛型：`list[str]` 非 `list`，`dict[str, int]` 非 `dict` | `CODE-023` |

### 2.2 Optional 与 Union

> **规则 `CODE-024`**：使用 `X | None` 而非 `Optional[X]`，使用 `X | Y` 而非 `Union[X, Y]`（Python 3.10+ 语法，依据 `MASTER-030`）。

```python
# 正确
def get_order(self, order_id: OrderId) -> Order | None: ...

# 错误
def get_order(self, order_id: OrderId) -> Optional[Order]: ...
```

### 2.3 领域层类型纯度

> **规则 `CODE-025`**：领域层（`domain/`）的类型提示只能引用 stdlib + 本层定义的类型。禁止引用 `pydantic`、`sqlalchemy` 等第三方类型（依据 `ARCH-011`、`ARCH-060`）。

> **规则 `CODE-026`**：端口接口（`ports/`）的类型提示只能引用领域层类型和 stdlib。禁止引用适配器/基础设施类型（依据 `ARCH-053`、`ARCH-060`）。

### 2.4 mypy 配置

> **规则 `CODE-027`**：`pyproject.toml` 中 mypy 配置必须为 `strict = true`，包含但不限于：`disallow_untyped_defs`、`disallow_any_generics`、`warn_return_any`、`no_implicit_reexport`。提交前必须通过 `mypy --strict`（依据 `AI-133`、`AI-136`）。

---

## 3. Docstring 规范

> 依据 `AI-042`。统一使用 **Google 风格** docstring。所有模块/类/函数必须有 docstring。

### 3.1 模块 docstring

```python
"""订单领域实体定义。

本模块定义订单上下文的核心实体：Order、Fill、Position。
依据 ARCH-020 划分限界上下文。
"""
```

> **规则 `CODE-030`**：每个 `.py` 文件顶部必须有模块 docstring，说明模块职责，引用相关规则 ID。

### 3.2 类 docstring

```python
class OrderEngine:
    """订单管理引擎，负责订单生命周期管理。

    依据 TDS-080 组件设计。实现 OrderPort 接口（ARCH-040）。
    订单状态机：PENDING → SUBMITTED → PARTIAL_FILL → FILLED / CANCELLED / REJECTED。

    Attributes:
        _order_port: 订单端口（OKX REST 或模拟撮合）。
        _repository: 订单仓储。
        _lock: 订单提交串行化锁（依据 TDS-049）。
    """
```

> **规则 `CODE-031`**：类 docstring 必须说明：职责、依据的规则 ID、关键属性。抽象类需说明实现者应遵循的契约。

### 3.3 函数 docstring

```python
async def place_order(self, request: OrderRequest) -> Order:
    """提交订单到交易所。

    依据 ARCH-040 实现 OrderPort.place_order。提交前经过风控检查（TDS-052），
    提交后创建订单实体并写入仓储。订单提交串行化（TDS-049）。

    Args:
        request: 订单请求（方向、类型、数量、价格）。

    Returns:
        带交易所 ID 的 Order 实体。

    Raises:
        RiskCheckFailedError: 风控检查未通过（依据 PRD-037~048）。
        OrderSubmitError: OKX API 返回错误（依据 TDS-142）。

    Note:
        此函数在订单提交锁内执行（asyncio.Lock），同一时刻只有一个订单在提交。
    """
```

> **规则 `CODE-032`**：函数 docstring 必须包含：功能说明、`Args`、`Returns`、`Raises`（如有异常）。关键业务逻辑需引用规则 ID。
>
> **规则 `CODE-033`**：`async` 函数的 docstring 必须在 `Note` 或正文中说明并发控制（锁/信号量/线程池卸载）。
>
> **规则 `CODE-034`**：涉及资金安全的函数（下单/撤单/仓位计算/资金费率），docstring 必须显式标注"资金安全关键路径"（依据 `AI-141`）。

---

## 4. 命名约定

### 4.1 通用命名

| 类型 | 风格 | 示例 | 规则 ID |
|------|------|------|---------|
| 模块/文件 | snake_case | `order_engine.py` | `CODE-040` |
| 包 | snake_case | `use_cases/` | `CODE-041` |
| 类 | PascalCase | `OrderEngine` | `CODE-042` |
| 函数/方法 | snake_case | `place_order()` | `CODE-043` |
| 变量 | snake_case | `fill_price` | `CODE-044` |
| 常量 | UPPER_SNAKE | `MAX_RETRY_COUNT` | `CODE-045` |
| 私有成员 | _ 前缀 | `self._lock` | `CODE-046` |
| 类型别名 | PascalCase | `OrderId = str` | `CODE-047` |

### 4.2 领域命名

> **规则 `CODE-048`**：领域实体/值对象用业务名词命名（`Order`、`Candle`、`Position`），不包含技术前缀（禁止 `DbOrder`、`RedisCandle`）。技术前缀仅在适配器层使用（`OKXRestClient`、`RedisCacheAdapter`）。

> **规则 `CODE-049`**：布尔变量/方法用 `is_`/`has_`/`should_` 前缀：`is_circuit_broken`、`has_open_position`、`should_cancel`。

---

## 5. Import 约定

### 5.1 Import 顺序

> **规则 `CODE-050`**：import 按 3 组排列，组间空行，组内字母序（由 `ruff format` 自动排序，依据 `AI-132`）：

```python
# 1. stdlib
import asyncio
from datetime import datetime
from pathlib import Path

# 2. 第三方
import pytest
from pydantic import BaseModel

# 3. 本项目
from domain.order.entities import Order
from ports.order_port import OrderPort
```

### 5.2 Import 规则

| 规则 | 要求 | 规则 ID |
|------|------|---------|
| 禁止通配 import | 禁止 `from x import *` | `CODE-051` |
| 禁止相对 import | 统一用绝对 import（`from domain.order...`） | `CODE-052` |
| 分层 import 约束 | 严格遵守依赖矩阵（ARCH-060~067） | `CODE-053` |
| `__all__` | 模块需显式导出公共 API 时用 `__all__` | `CODE-054` |

> **规则 `CODE-055`**：`import-linter`（CI）验证 import 合规性。领域层 import 第三方库即 CI 失败（依据 `ARCH-100`~`ARCH-102`）。

---

## 6. 异步编码模式

> 依据 `AI-045`、`MASTER-031`、`TDS-010`。所有 IO 操作必须 async。

### 6.1 基本规则

| 规则 | 要求 | 规则 ID |
|------|------|---------|
| IO 必须 async | 网络/磁盘/数据库/Redis 用 async 接口 | `CODE-060` |
| 禁止阻塞事件循环 | 禁止在 async 函数中调用同步阻塞函数 | `CODE-061` |
| CPU 密集卸载 | 耗时 > 50ms 的 CPU 任务用 `asyncio.to_thread()`（依据 `TDS-011`） | `CODE-062` |
| Task 管理 | 用 `asyncio.TaskGroup` 管理 Task（依据 `TDS-042`） | `CODE-063` |
| 禁止裸 create_task | 用 `TaskGroup` 或存储 Task 引用，避免被 GC 回收 | `CODE-064` |

### 6.2 并发控制

```python
# 订单提交串行化（依据 TDS-049）
class OrderEngine:
    def __init__(self) -> None:
        self._submit_lock = asyncio.Lock()

    async def place_order(self, request: OrderRequest) -> Order:
        async with self._submit_lock:
            # 串行化提交
            ...
```

> **规则 `CODE-065`**：订单提交必须用 `asyncio.Lock` 串行化（依据 `TDS-049`）。锁的获取和释放在同一函数内，禁止跨函数持有锁。

> **规则 `CODE-066`**：数据库批量写入用 `asyncio.Semaphore` 控制并发（依据 `TDS-047`），禁止无限制并发写入。

### 6.3 取消与超时

```python
# 优雅停机（依据 TDS-043）
async with asyncio.TaskGroup() as tg:
    tg.create_task(self._run_ws_client())
    tg.create_task(self._run_strategy_loop())
# 退出 with 块时所有 Task 被取消
```

> **规则 `CODE-067`**：长时间运行的 Task 必须响应 `asyncio.CancelledError`，清理资源后重新抛出（不吞取消异常）。

> **规则 `CODE-068`**：网络请求必须设置超时（`asyncio.timeout`），禁止无限等待。OKX API 超时由配置控制（默认 10s）。

---

## 7. 异常处理模式

> 依据 `AI-060`~`AI-062`、`AI-022`。异常处理分层，禁止裸 `except`，禁止吞异常。

### 7.1 异常层次

```
DomainError（领域异常基类）
├── OrderError
│   ├── OrderSubmitError
│   ├── OrderCancelError
│   └── OrderStateError
├── RiskError
│   ├── RiskCheckFailedError
│   └── CircuitBrokenError
├── StrategyError
├── MarketDataError
└── AccountError
    ├── ReconcileError
    └── InsufficientBalanceError

InfrastructureError（基础设施异常基类）
├── NetworkError
│   ├── TimeoutError
│   └── ConnectionError
├── DatabaseError
├── RedisError
└── OKXAPIError
    ├── OKXAuthError
    └── OKXRateLimitError
```

> **规则 `CODE-070`**：领域层只抛出 `DomainError` 子类。基础设施层捕获技术异常后转换为 `DomainError` 或重试（依据 `AI-060`）。

> **规则 `CODE-071`**：适配器层负责 `InfrastructureError → DomainError` 的转换。转换时保留原始异常链（`raise DomainError(...) from original_error`）。

### 7.2 异常处理模板

```python
# 基础设施层：捕获技术异常，转换或重试
async def _request(self, method: str, path: str) -> dict[str, Any]:
    try:
        async with asyncio.timeout(self._timeout):
            response = await self._session.request(method, path)
            return await response.json()
    except asyncio.TimeoutError as e:
        raise NetworkError(f"OKX API timeout: {path}") from e
    except aiohttp.ClientError as e:
        raise NetworkError(f"OKX API connection error: {path}") from e

# 用例层：捕获领域异常，决定业务补偿
async def place_order(self, request: OrderRequest) -> Order:
    try:
        risk_result = await self._risk_port.check_order(request)
        if not risk_result.passed:
            raise RiskCheckFailedError(risk_result.reason)
        return await self._order_port.place_order(request)
    except RiskCheckFailedError:
        logger.warning("风控拒绝", reason=risk_result.reason)
        raise
    except NetworkError as e:
        logger.error("下单网络异常", error=str(e))
        raise OrderSubmitError("网络异常，订单未提交") from e
```

> **规则 `CODE-072`**：禁止裸 `except:`（依据 `AI-061`）。必须捕获具体异常类型。

> **规则 `CODE-073`**：禁止 `except: pass`（依据 `AI-062`）。至少记录 ERROR 日志。`except Exception:` 也必须记录日志或重新抛出。

> **规则 `CODE-074`**：`raise ... from e` 保留异常链，禁止 `raise ... from None` 隐藏根因（除非刻意对外隐藏内部实现）。

### 7.3 资金安全异常

> **规则 `CODE-075`**：涉及资金安全的异常（下单失败、仓位对账偏差、余额不足）必须记录 CRITICAL 日志并触发告警（依据 `AI-050`、`AI-141`）。不得静默降级。

> **规则 `CODE-076`**：订单状态不一致时，以 REST 查询为准修复本地状态，记录 ERROR 日志（依据 `TDS-053`、`TDS-148`）。

---

## 8. 日志规范

> 依据 `AI-050`、`AI-046`、`TDS-190`~`TDS-193`。

### 8.1 日志格式

> **规则 `CODE-080`**：日志格式为 JSON，包含字段：`timestamp`、`level`、`logger`、`module`、`trace_id`、`message`、上下文字段（依据 `TDS-190`）。

```python
# 正确
logger.info(
    "订单提交成功",
    order_id=str(order.id),
    symbol=order.symbol,
    side=order.side,
    size=order.size,
    price=order.price,
)

# 错误（f-string 拼接，丢失结构化字段）
logger.info(f"订单提交成功: {order.id} {order.symbol}")
```

> **规则 `CODE-081`**：日志必须用结构化字段（key=value），禁止 f-string 拼接消息（无法被日志系统索引）。

### 8.2 日志级别

| 级别 | 使用场景 | 规则 ID |
|------|---------|---------|
| DEBUG | 调试细节（指标中间值、状态机转换） | `CODE-082` |
| INFO | 正常业务流程（下单/成交/配置加载） | `CODE-083` |
| WARNING | 异常但可恢复（风控拒绝、WS 重连） | `CODE-084` |
| ERROR | 异常需关注（API 失败、对账偏差） | `CODE-085` |
| CRITICAL | 资金安全/系统不可用（熔断、紧急停止） | `CODE-086` |

### 8.3 必记日志

> 依据 `AI-050`。以下操作必须记录日志（已在 `AI-050` 表格定义），本节补充代码级要求：

> **规则 `CODE-087`**：下单/撤单/成交日志必须包含 `order_id`、`symbol`、`side`、`size`、`price` 字段。成交日志额外包含 `fill_price`、`fill_size`、`fee`。

> **规则 `CODE-088`**：风控触发日志必须包含 `rule_id`（如 `RISK-003`）、`reason`、`context`（订单请求快照）。

> **规则 `CODE-089`**：熔断/紧急停止日志级别为 CRITICAL，必须包含 `trigger`（触发原因）和 `position_snapshot`（当前仓位快照）。

### 8.4 敏感信息脱敏

> **规则 `CODE-090`**：日志中禁止出现 API Key、Secret Key、 passphrase、完整签名（依据 `PRD-154`、`TDS-133`、`TDS-192`）。脱敏规则：密钥只显示前 4 后 4 字符，中间用 `***` 替代。

> **规则 `CODE-091`**：日志 formatter 必须自动脱敏已知敏感字段（`api_key`、`secret`、`passphrase`、`sign`）。

---

## 9. 注释规范

### 9.1 注释类型

| 类型 | 用途 | 规则 ID |
|------|------|---------|
| 规则引用注释 | `# 依据 RISK-003：下单前余额检查` | `CODE-092` |
| 业务逻辑注释 | 解释"为什么"而非"做什么" | `CODE-093` |
| TODO/FIXME | **禁止**（依据 `AI-021`） | `CODE-094` |

> **规则 `CODE-095`**：关键业务逻辑必须有规则引用注释，标注依据的规则 ID。例如：`# 依据 TDS-049：订单提交串行化`。

> **规则 `CODE-096`**：注释解释"为什么"而非"做什么"（代码本身已说明做什么）。禁止冗余注释如 `# 循环订单列表`。

---

## 10. 常量与魔法数字

> 依据 `AI-029`。禁止硬编码 magic number。

### 10.1 常量定义

```python
# domain/risk/constants.py
"""风控常量定义。"""

# 依据 AI-070：重试参数
MAX_RETRY_COUNT = 5
RETRY_BASE_DELAY_SECONDS = 1.0
RETRY_MAX_DELAY_SECONDS = 60.0
RETRY_BACKOFF_FACTOR = 2

# 依据 TDS-050：行情延迟阈值
MARKET_DATA_CACHE_MAX_LATENCY_MS = 5
SIGNAL_MAX_LATENCY_MS = 100

# 依据 TDS-170：关键路径延迟预算
ORDER_PATH_TOTAL_LATENCY_BUDGET_MS = 200
```

> **规则 `CODE-100`**：所有 magic number 必须提取为命名常量，定义在模块顶部的常量区。常量名用 UPPER_SNAKE_CASE。

> **规则 `CODE-101`**：常量必须有行内注释说明含义和依据的规则 ID。

### 10.2 配置化

> **规则 `CODE-102`**：可调参数（重试次数、延迟阈值、风控参数）必须通过配置注入（`SystemConfig`），不硬编码。常量仅用于真正的固定值（如重试退避因子 2）。

> **规则 `CODE-103`**：禁止在代码中硬编码交易所地址、API 路径、标的符号。统一从配置或 OKX 适配器常量获取。

---

## 11. 代码组织

### 11.1 文件组织

> **规则 `CODE-110`**：每个 `.py` 文件只包含一个主要职责。文件组织顺序：

```python
# 1. 模块 docstring
"""模块说明。"""

# 2. import（3 组，CODE-050）

# 3. 模块常量（CODE-100）

# 4. 类型定义（TypeAlias、Protocol、NamedTuple）

# 5. 异常类（本模块定义的）

# 6. 类/函数实现

# 7. if __name__ == "__main__"（仅入口脚本）
```

### 11.2 函数长度

> **规则 `CODE-111`**：函数长度不超过 50 行（依据 `AI-100` Code Review 检查项）。超过时拆分为子函数。

> **规则 `CODE-112`**：函数参数不超过 5 个。超过时用参数对象（dataclass / NamedTuple）封装。

### 11.3 类组织

> **规则 `CODE-113`**：类内方法组织顺序：

```python
class OrderEngine:
    """类 docstring。"""

    # 1. 类常量
    MAX_ORDER_SIZE = 1000

    # 2. __init__（构造函数注入，依据 MASTER-014）
    def __init__(self, order_port: OrderPort, ...) -> None: ...

    # 3. public 方法（业务接口）
    async def place_order(self, request: OrderRequest) -> Order: ...

    # 4. private 方法（_ 前缀）
    def _validate_request(self, request: OrderRequest) -> None: ...

    # 5. dunder 方法（__repr__、__eq__ 等）
    def __repr__(self) -> str: ...
```

> **规则 `CODE-114`**：依赖通过构造函数注入（`__init__` 参数），禁止在类内部实例化外部资源（依据 `MASTER-014`、`ARCH-065`）。

> **规则 `CODE-115`**：单文件不超过 400 行。超过时拆分模块（依据单一职责，`MASTER-013`）。

---

## 12. 测试代码规范

> 依据 `AI-026`、`AI-134`。详细测试规范见 `13_TEST_STANDARD.md`，本节定义编码级要求。

### 12.1 测试结构

```python
class TestOrderEngine:
    """OrderEngine 单元测试。"""

    @pytest.fixture
    def order_engine(self, mock_order_port: MagicMock) -> OrderEngine:
        """构造测试用 OrderEngine。"""
        return OrderEngine(order_port=mock_order_port)

    @pytest.mark.asyncio
    async def test_place_order_success(
        self, order_engine: OrderEngine, mock_order_port: MagicMock
    ) -> None:
        """测试下单成功路径。"""
        # Arrange
        request = OrderRequest(symbol="XRP-USDT-SWAP", side="buy", ...)
        mock_order_port.place_order.return_value = Order(...)

        # Act
        result = await order_engine.place_order(request)

        # Assert
        assert result.status == OrderStatus.SUBMITTED
        mock_order_port.place_order.assert_awaited_once()
```

> **规则 `CODE-120`**：测试遵循 Arrange-Act-Assert（AAA）三段式，段间空行分隔。

> **规则 `CODE-121`**：测试函数名用 `test_{被测方法}_{场景}` 格式：`test_place_order_success`、`test_place_order_risk_rejected`。

> **规则 `CODE-122`**：每个测试函数只测一个行为。禁止一个测试函数内验证多个不相关行为。

### 12.2 测试覆盖率

> **规则 `CODE-123`**：单元测试覆盖率 ≥ 90%（依据 `AI-090` 阶段五）。资金安全关键路径覆盖率 100%（依据 `PRD-190`~`PRD-199`、`AI-141`）。

> **规则 `CODE-124`**：禁止只测 happy path。每个 public 方法至少有：正常路径 + 边界条件 + 异常路径测试。

### 12.3 测试隔离

> **规则 `CODE-125`**：测试之间无状态依赖。每个测试可独立运行。用 fixture 创建和清理测试数据。

> **规则 `CODE-126`**：禁止依赖外部网络（OKX API）。集成测试用 OKX demo 环境，单元测试全部 mock 端口接口（依据 `ARCH-042`）。

---

## 13. 工具配置

### 13.1 ruff 配置

> **规则 `CODE-130`**：`pyproject.toml` 中 ruff 配置必须启用以下规则集（依据 `AI-132`、`AI-135`）：

```toml
[tool.ruff]
line-length = 100

[tool.ruff.lint]
select = [
    "E",    # pycodestyle errors
    "W",    # pycodestyle warnings
    "F",    # pyflakes
    "I",    # isort (import 排序)
    "N",    # pep8-naming
    "UP",   # pyupgrade
    "B",    # flake8-bugbear
    "C4",   # flake8-comprehensions
    "SIM",  # flake8-simplify
    "ASYNC",# flake8-async
    "S",    # flake8-bandit（安全）
    "T20",  # flake8-print（禁止 print 残留，依据 AI-046）
]
```

> **规则 `CODE-131`**：提交前必须通过 `ruff format --check` + `ruff check`（依据 `AI-136`）。CI 自动执行。

### 13.2 mypy 配置

> **规则 `CODE-132`**：`pyproject.toml` 中 mypy 配置（依据 `CODE-027`、`AI-133`）：

```toml
[tool.mypy]
strict = true
warn_return_any = true
disallow_untyped_defs = true
disallow_any_generics = true
no_implicit_reexport = true

# 领域层额外严格
[[tool.mypy.overrides]]
module = "xpr.domain.*"
disallow_any_explicit = false  # 允许显式 Any 用于领域事件上下文
```

> **规则 `CODE-133`**：提交前必须通过 `mypy --strict`（依据 `AI-136`）。

### 13.3 pytest 配置

> **规则 `CODE-134`**：`pyproject.toml` 中 pytest 配置（依据 `AI-134`）：

```toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
addopts = "--strict-markers --cov=xpr --cov-report=term-missing --cov-fail-under=90"
markers = [
    "fund_safety: 资金安全测试（依据 PRD-190~199）",
    "integration: 集成测试（需要外部服务）",
    "slow: 耗时较长的测试",
]
```

---

## 14. 合规检查清单

> Code Review（`AI-100`）对照本文件检查：

| 检查项 | 规则 ID |
|--------|---------|
| PEP 8 合规 | `CODE-010`~`CODE-018` |
| 类型提示完整 | `CODE-020`~`CODE-027` |
| Docstring 完整 | `CODE-030`~`CODE-034` |
| 命名规范 | `CODE-040`~`CODE-049` |
| Import 合规 | `CODE-050`~`CODE-055` |
| 异步模式正确 | `CODE-060`~`CODE-068` |
| 异常处理分层 | `CODE-070`~`CODE-076` |
| 日志结构化 | `CODE-080`~`CODE-091` |
| 注释规范 | `CODE-092`~`CODE-096` |
| 无 magic number | `CODE-100`~`CODE-103` |
| 代码组织合理 | `CODE-110`~`CODE-115` |
| 测试规范 | `CODE-120`~`CODE-126` |
| 工具配置正确 | `CODE-130`~`CODE-134` |

---

*本文件定义"怎么写代码"。目录结构见 `05_DIRECTORY_STANDARD.md`，数据库规范见 `06_DATABASE_STANDARD.md`，API 规范见 `07_API_STANDARD.md`。测试详细规范见 `13_TEST_STANDARD.md`。*
