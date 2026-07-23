# Milestone 1 Implementation Plan
# XPR 量化交易系统 — 项目架构与骨架

> **规则 `MS-001`**：搭建项目目录结构、分层骨架、依赖注入容器、基础接口定义。
>
> 本文件依据 `AI-080` 设计方案要求输出，涵盖 7 个部分：当前项目状态、缺失组件、开发步骤、文件创建计划、模块接口设计、测试方案、风险分析。
>
> 编写日期：2026-07-22 · 状态：**待确认** · 等待人类确认后方可编码

---

## 1. 当前项目状态

### 1.1 项目环境

| 项 | 值 |
|------|-----|
| 项目根目录 | `C:\Users\13340\WorkBuddy\2026-07-21-15-23-17` |
| 规范文档目录 | `XPR/`（19 个 `.md` 文件，对应 `DIR-011` 的 `specs/`） |
| Python 代码 | **无** — 零实现 |
| 配置文件 | **无** — 无 `pyproject.toml`、`.env`、`Dockerfile` |
| Docker 环境 | **无** |
| CI/CD | **无** |
| Git 仓库 | **未初始化** |

### 1.2 已有资产

- **17 个规范文档 + 1 个主入口 + 1 个 AI 宪法**：完整定义了项目需求、架构、编码标准、目录结构、部署、测试、安全、CI/CD 的全部规则
- **19 个规则 ID 前缀**：`MASTER-` / `AI-` / `PRD-` / `TDS-` / `ARCH-` / `CODE-` / `DIR-` / `DB-` / `API-` / `OKX-` / `RISK-` / `STRAT-` / `BT-` / `DEPLOY-` / `TEST-` / `SEC-` / `CICD-` / `MS-` / `TPL-`
- **6 项已确认决策**：项目名 XPR / Docker Compose / PostgreSQL 分区表 / .env+Docker secrets / 自研回测 / 严格 paper→small live

### 1.3 目录结构决策点

`05_DIRECTORY_STANDARD.md`（`DIR-011`）规定规范文档存放于 `specs/` 目录。当前规范文档位于 `XPR/` 目录。

**建议**：将 `XPR/` 重命名为 `specs/`，使当前工作目录成为符合规范的项目根目录。此操作仅涉及目录重命名，不影响文件内容。

```
C:\Users\13340\WorkBuddy\2026-07-21-15-23-17\   ← 项目根目录
├── specs/              ← 原 XPR/，规范文档（DIR-011）
├── xpr/                ← Python 包根（待创建）
├── deploy/             ← 部署配置（待创建）
├── alembic/            ← 数据库迁移（待创建）
├── docs/               ← 设计文档（待创建）
├── pyproject.toml      ← 项目配置（待创建）
└── ...
```

---

## 2. 缺失组件

M1 要求的 5 项输出与当前状态对照：

| M1 输出 | 当前状态 | 缺失程度 |
|---------|---------|---------|
| 完整目录结构（5 层 + tests + deploy） | 仅有 `XPR/` 规范目录 | **100% 缺失** |
| 端口接口定义（6 个 ABC） | 规范中有签名定义，无代码 | **100% 缺失** |
| DI 容器骨架 | 无 | **100% 缺失** |
| `pyproject.toml` / 依赖管理 | 无 | **100% 缺失** |
| Docker 开发环境骨架 | 无 | **100% 缺失** |
| CI 流水线骨架（lint + type check） | 无 | **100% 缺失** |

### 2.1 具体缺失清单

**领域层（domain/）— 完全缺失**
- 5 个限界上下文（order/risk/strategy/market/account）+ shared 内核
- 值对象、实体、状态机、领域事件、异常层次
- 共享类型（Symbol/Timestamp/Price/Quantity）
- Result 类型、DomainEvent 基类

**端口接口层（ports/）— 完全缺失**
- 6 个端口 ABC：OrderPort / MarketDataPort / AccountPort / RiskPort / RepositoryPort / NotificationPort

**基础设施层（infrastructure/）— 完全缺失**
- DI 容器（`infrastructure/di/container.py`）
- config / logging / db / redis / http 子目录骨架

**入口层（entry/）— 完全缺失**
- `bootstrap.py` 系统启动器骨架

**用例层 / 适配器层 — 完全缺失**
- 目录结构和 `__init__.py`（具体实现在后续 Milestone）

**工程配置 — 完全缺失**
- `pyproject.toml`（依赖 + ruff + mypy + pytest + import-linter）
- `.env.example` / `.gitignore` / `Makefile` / `README.md`
- `.pre-commit-config.yaml`
- `.github/workflows/ci.yml`

**部署配置 — 完全缺失**
- `deploy/docker/Dockerfile`（多阶段构建）
- `deploy/docker/docker-compose.dev.yml`（开发环境 PG + Redis）
- `deploy/config/default.yaml`
- `deploy/scripts/`（start/stop/healthcheck）

**测试骨架 — 完全缺失**
- `tests/conftest.py` 全局 fixture
- `tests/unit/` / `tests/integration/` / `tests/fund_safety/` 目录结构
- 领域层单元测试（值对象/实体/状态机/事件验证）

---

## 3. 开发步骤

M1 分为 **7 个步骤**，按依赖顺序执行。每个步骤产出可独立验证的交付物。

### Step 1：项目初始化与目录结构

**目标**：建立符合 `05_DIRECTORY_STANDARD.md` 的完整目录骨架。

**操作**：
1. `XPR/` → `specs/`（重命名）
2. 创建 `xpr/` Python 包根目录及全部子目录
3. 创建 `deploy/`、`alembic/`、`docs/` 目录
4. 创建所有 `__init__.py` 文件（`DIR-060`）
5. 创建 `.gitignore`、`README.md`

**验证**：目录结构与 `05` 第 1-2 节完全一致

### Step 2：领域层实现

**目标**：实现 5 个限界上下文 + shared 内核的全部领域模型。纯 Python，零外部依赖（`ARCH-011`、`MASTER-015`）。

**操作**：
1. `domain/shared/`：共享类型、DomainEvent 基类、Result 类型、常量
2. `domain/order/`：值对象、实体、状态机、事件、异常
3. `domain/risk/`：检查结果、熔断器、事件、异常
4. `domain/strategy/`：策略基类、信号、状态机、sizing、异常
5. `domain/market/`：Candle、Tick、OrderBook、异常
6. `domain/account/`：Balance、Position、异常

**验证**：
- `mypy --strict xpr/domain/` 零错误（`ARCH-006`）
- 领域层无任何第三方 import（`import-linter` domain-isolation 契约通过）
- 所有 public 函数有 type hint（`AI-024`）和 docstring（`AI-042`）

### Step 3：端口接口层实现

**目标**：实现 6 个端口 ABC 定义，作为系统唯一的抽象边界（`ARCH-031`）。

**操作**：
1. 按 `03` 第 3 节的签名定义，实现 6 个端口接口文件
2. 端口只 import 领域层类型 + stdlib（`DIR-030`、`ARCH-053`）
3. 每个方法有完整 docstring

**验证**：
- `import-linter` port-purity 契约通过
- `mypy --strict xpr/ports/` 零错误

### Step 4：DI 容器骨架

**目标**：实现可注册/解析基础服务的 DI 容器（`ARCH-065`、`ARCH-066`）。

**操作**：
1. `infrastructure/di/container.py`：实现 `DIContainer` 类
   - `register(key, instance)` — 注册单例实例
   - `register_factory(key, factory)` — 注册工厂函数（延迟创建）
   - `resolve(key)` — 解析服务
   - `has(key)` — 检查是否已注册
   - 单例缓存 + 工厂延迟实例化
2. 创建 `infrastructure/config/`、`infrastructure/logging/` 等子目录骨架（`__init__.py` + 空模块占位由后续 Milestone 填充）

**验证**：
- 单元测试：注册实例 → 解析返回同一实例
- 单元测试：注册工厂 → 解析触发工厂执行 → 再次解析返回缓存
- 单元测试：未注册 key → 抛出明确异常

### Step 5：工程配置文件

**目标**：创建 `pyproject.toml` 及全部工程配置。

**操作**：
1. `pyproject.toml`：项目元信息 + 依赖列表 + ruff/mypy/pytest/import-linter 配置
2. `.env.example`：环境变量模板（`DEPLOY-090`）
3. `Makefile`：常用命令快捷方式
4. `.pre-commit-config.yaml`：6 个 pre-commit 钩子（`CICD-110`）
5. `.github/workflows/ci.yml`：CI 7 阶段流水线骨架（`CICD-060`）

**验证**：
- `ruff format --check xpr/` 通过
- `ruff check xpr/` 零错误
- `mypy --strict xpr/` 零错误
- `lint-imports` 4 条契约全部通过

### Step 6：Docker 开发环境

**目标**：创建 Docker 开发环境，`docker-compose up` 可启动 PG + Redis 无报错（`DEPLOY-050`）。

**操作**：
1. `deploy/docker/Dockerfile`：多阶段构建（builder → runtime）（`DEPLOY-020`~`DEPLOY-024`）
2. `deploy/docker/docker-compose.dev.yml`：仅 PG + Redis（`DEPLOY-050`）
3. `deploy/config/default.yaml`：默认配置
4. `deploy/scripts/`：start.sh、stop.sh、healthcheck.sh（`DIR-082`）

**验证**：
- `docker compose -f deploy/docker/docker-compose.dev.yml up -d` 启动成功
- PostgreSQL 健康检查通过
- Redis 健康检查通过

### Step 7：测试编写

**目标**：为领域层和 DI 容器编写单元测试，覆盖率 >= 90%（`CODE-123`）。

**操作**：
1. `tests/conftest.py`：全局 fixture
2. `tests/unit/conftest.py`：单元测试 fixture
3. `tests/unit/domain/`：领域层测试（镜像源码结构）
4. `tests/unit/infrastructure/di/`：DI 容器测试
5. `tests/integration/`、`tests/fund_safety/`：目录骨架 + conftest

**验证**：
- `pytest -m "unit and not slow" --cov=xpr --cov-fail-under=90` 通过
- 全部测试绿

---

## 4. 文件创建计划

### 4.1 总览

| 层 | 文件数 | 说明 |
|------|--------|------|
| 领域层 `domain/` | 33 | 完整领域模型（值对象/实体/状态机/事件/异常） |
| 端口层 `ports/` | 7 | 6 个 ABC + `__init__.py` |
| 基础设施层 `infrastructure/` | 5 | DI 容器 + 子目录 `__init__.py` |
| 用例层 `use_cases/` | 6 | 目录 + `__init__.py`（空，后续 Milestone 填充） |
| 适配器层 `adapters/` | 6 | 目录 + `__init__.py`（空，后续 Milestone 填充） |
| 入口层 `entry/` | 2 | `__init__.py` + `bootstrap.py` 骨架 |
| 测试 `tests/` | 18 | conftest + 领域层单元测试 + DI 容器测试 |
| 工程配置 | 7 | pyproject.toml / .env.example / .gitignore / Makefile / README.md / pre-commit / ci.yml |
| 部署配置 | 6 | Dockerfile / compose / config / scripts |
| **合计** | **90** | |

### 4.2 领域层文件清单（33 个）

```
xpr/domain/
├── __init__.py
├── shared/
│   ├── __init__.py
│   ├── types.py              # Symbol, Timestamp, Price, Quantity, Percentage
│   ├── events.py             # DomainEvent 基类
│   ├── result.py             # Result[T] (Success/Failure)
│   └── constants.py          # 领域常量（交易对、时间周期等）
├── order/
│   ├── __init__.py
│   ├── value_objects.py      # OrderId, OrderSide, OrderType, OrderStatus, TimeInForce
│   ├── entities.py           # Order, Fill, OrderRequest
│   ├── state_machine.py      # OrderStateMachine
│   ├── events.py             # OrderSubmitted, OrderFilled, OrderCancelled, OrderRejected
│   └── exceptions.py         # OrderError → OrderSubmitError/OrderCancelError/OrderStateError
├── risk/
│   ├── __init__.py
│   ├── rules.py              # RiskCheckResult, RiskRule (ABC)
│   ├── circuit_breaker.py    # CircuitBreakerState, CircuitBreaker
│   ├── events.py             # RiskTriggered, CircuitBroken
│   └── exceptions.py         # RiskError → RiskCheckFailedError/CircuitBrokenError
├── strategy/
│   ├── __init__.py
│   ├── base.py               # StrategyBase (ABC)
│   ├── signal.py             # Signal, SignalDirection, SignalStrength
│   ├── state.py              # StrategyState, StrategyStateMachine
│   ├── sizing.py             # SizingRule (ABC)
│   └── exceptions.py         # StrategyError
├── market/
│   ├── __init__.py
│   ├── candle.py             # Candle, CandleInterval
│   ├── tick.py               # Tick
│   ├── orderbook.py          # OrderBook, OrderBookLevel
│   └── exceptions.py         # MarketDataError
└── account/
    ├── __init__.py
    ├── balance.py            # Balance
    ├── position.py           # Position, PositionSide
    └── exceptions.py         # AccountError → ReconcileError/InsufficientBalanceError
```

### 4.3 端口层文件清单（7 个）

```
xpr/ports/
├── __init__.py
├── order_port.py             # OrderPort (ABC)
├── market_data_port.py       # MarketDataPort (ABC)
├── account_port.py           # AccountPort (ABC)
├── risk_port.py              # RiskPort (ABC)
├── repository_port.py        # RepositoryPort[T] (ABC, Generic)
└── notification_port.py      # NotificationPort (ABC)
```

### 4.4 基础设施层文件清单（5 个）

```
xpr/infrastructure/
├── __init__.py
└── di/
    ├── __init__.py
    └── container.py          # DIContainer

# 以下目录仅创建 __init__.py，具体实现在 M2-M4
xpr/infrastructure/config/__init__.py
xpr/infrastructure/logging/__init__.py
```

### 4.5 用例层 / 适配器层 / 入口层（14 个）

```
xpr/use_cases/
├── __init__.py
├── strategy/__init__.py
├── risk/__init__.py
├── order/__init__.py
└── market/__init__.py

xpr/adapters/
├── __init__.py
├── okx/__init__.py
├── database/__init__.py
├── redis/__init__.py
└── backtest/__init__.py

xpr/entry/
├── __init__.py
├── bootstrap.py              # 系统启动器骨架
├── cli/__init__.py
├── dashboard/__init__.py
└── backtest/__init__.py
```

> **注意**：用例层和适配器层在 M1 只创建目录和空 `__init__.py`，不实现业务逻辑。具体用例/适配器在 M5-M11 实现。`__init__.py` 包含模块 docstring 说明该包职责（符合 `DIR-061`）。

### 4.6 测试文件清单（18 个）

```
xpr/tests/
├── __init__.py
├── conftest.py                           # 全局 fixture
├── unit/
│   ├── __init__.py
│   ├── conftest.py
│   ├── domain/
│   │   ├── __init__.py
│   │   ├── shared/
│   │   │   ├── __init__.py
│   │   │   ├── test_types.py
│   │   │   ├── test_events.py
│   │   │   └── test_result.py
│   │   ├── order/
│   │   │   ├── __init__.py
│   │   │   ├── test_value_objects.py
│   │   │   ├── test_entities.py
│   │   │   ├── test_state_machine.py
│   │   │   └── test_events.py
│   │   ├── risk/
│   │   │   ├── __init__.py
│   │   │   ├── test_rules.py
│   │   │   └── test_circuit_breaker.py
│   │   ├── strategy/
│   │   │   ├── __init__.py
│   │   │   ├── test_signal.py
│   │   │   └── test_state.py
│   │   ├── market/
│   │   │   ├── __init__.py
│   │   │   └── test_candle.py
│   │   └── account/
│   │       ├── __init__.py
│   │       └── test_position.py
│   └── infrastructure/
│       ├── __init__.py
│       └── di/
│           ├── __init__.py
│           └── test_container.py
├── integration/
│   ├── __init__.py
│   └── conftest.py
└── fund_safety/
    ├── __init__.py
    └── conftest.py
```

### 4.7 工程配置文件清单（7 个）

```
pyproject.toml                 # 项目元信息 + 依赖 + ruff/mypy/pytest/import-linter
.env.example                   # 环境变量模板（DEPLOY-090）
.gitignore                     # Git 忽略规则
Makefile                       # 常用命令快捷方式
README.md                      # 项目说明
.pre-commit-config.yaml        # 6 个 pre-commit 钩子（CICD-110）
.github/workflows/ci.yml       # CI 7 阶段流水线骨架（CICD-060）
```

### 4.8 部署配置文件清单（6 个）

```
deploy/
├── docker/
│   ├── Dockerfile             # 多阶段构建（DEPLOY-020~024）
│   └── docker-compose.dev.yml # 开发环境 PG + Redis（DEPLOY-050）
├── config/
│   └── default.yaml           # 默认配置
└── scripts/
    ├── start.sh               # 启动脚本（DIR-082）
    ├── stop.sh                # 停止脚本
    └── healthcheck.sh         # 健康检查脚本
```

---

## 5. 模块接口设计

### 5.1 领域层 — 共享内核

#### `domain/shared/types.py`

```python
"""领域层共享类型定义。

所有类型为 stdlib 类型别名或 NewType，不依赖第三方库（ARCH-011）。
"""

from __future__ import annotations
from decimal import Decimal
from typing import NewType

# 交易对标识，如 "XRP-USDT-SWAP"
Symbol = NewType("Symbol", str)

# Unix 时间戳（毫秒）
Timestamp = NewType("Timestamp", int)

# 价格（使用 Decimal 保证精度）
Price = NewType("Price", Decimal)

# 数量（合约张数或代币数量）
Quantity = NewType("Quantity", Decimal)

# 百分比（0.0 ~ 1.0）
Percentage = NewType("Percentage", float)

# 客户端订单 ID
ClientOrderId = NewType("ClientOrderId", str)

# 交易所订单 ID
ExchangeOrderId = NewType("ExchangeOrderId", str)
```

#### `domain/shared/events.py`

```python
"""领域事件基类。"""

from __future__ import annotations
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any

@dataclass(frozen=True)
class DomainEvent:
    """所有领域事件的基类。

    领域事件是已发生的事实，不可变。

    Attributes:
        event_id: 事件唯一标识（UUID）。
        occurred_at: 事件发生时间（UTC）。
        aggregate_id: 聚合根 ID。
        context: 附加上下文（可选）。
    """
    event_id: str
    occurred_at: datetime
    aggregate_id: str
    context: dict[str, Any] = field(default_factory=dict)
```

#### `domain/shared/result.py`

```python
"""Result 类型 — 函数式错误处理。

避免用异常控制正常流程，用 Result 明确表达成功/失败。
"""

from __future__ import annotations
from dataclasses import dataclass
from typing import Generic, TypeVar, Callable

T = TypeVar("T")
E = TypeVar("E")

@dataclass(frozen=True)
class Success(Generic[T]):
    """成功结果。"""
    value: T

@dataclass(frozen=True)
class Failure(Generic[E]):
    """失败结果。"""
    error: E
    reason: str

Result = Success[T] | Failure[E]
```

### 5.2 领域层 — 订单上下文

#### `domain/order/value_objects.py`

```python
"""订单值对象。"""

from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum
from typing import NewType

from domain.shared.types import Symbol, Price, Quantity, ClientOrderId

class OrderSide(Enum):
    """订单方向。"""
    BUY = "buy"
    SELL = "sell"

class OrderType(Enum):
    """订单类型。"""
    LIMIT = "limit"
    MARKET = "market"

class OrderStatus(Enum):
    """订单状态（状态机节点）。"""
    PENDING = "pending"          # 已创建，未提交
    SUBMITTED = "submitted"      # 已提交交易所
    PARTIAL_FILL = "partial_fill"  # 部分成交
    FILLED = "filled"            # 完全成交
    CANCELLED = "cancelled"      # 已撤单
    REJECTED = "rejected"        # 被拒绝

class TimeInForce(Enum):
    """有效期。"""
    GTC = "gtc"  # Good Till Cancelled
    IOC = "ioc"  # Immediate Or Cancel
    FOK = "fok"  # Fill Or Kill

@dataclass(frozen=True)
class OrderRequest:
    """下单请求（值对象）。

    不可变，包含下单所需的全部参数。

    Attributes:
        symbol: 交易对。
        side: 买卖方向。
        order_type: 限价/市价。
        size: 数量（合约张数）。
        price: 价格（限价单必填，市价单忽略）。
        time_in_force: 有效期。
        reduce_only: 是否只减仓。
        client_order_id: 客户端订单 ID（幂等键）。
    """
    symbol: Symbol
    side: OrderSide
    order_type: OrderType
    size: Quantity
    price: Price | None = None
    time_in_force: TimeInForce = TimeInForce.GTC
    reduce_only: bool = False
    client_order_id: ClientOrderId | None = None
```

#### `domain/order/entities.py`

```python
"""订单实体。"""

from __future__ import annotations
from dataclasses import dataclass, field
from typing import Optional

from domain.order.value_objects import OrderRequest, OrderStatus, OrderSide, OrderType
from domain.shared.types import Symbol, Price, Quantity, ClientOrderId, ExchangeOrderId

@dataclass
class Fill:
    """成交记录。"""
    fill_id: str
    order_id: ExchangeOrderId
    price: Price
    size: Quantity
    fee: Decimal
    fee_currency: str
    timestamp: int  # Unix ms

@dataclass
class Order:
    """订单实体（聚合根）。

    管理订单全生命周期状态。

    Attributes:
        client_order_id: 客户端订单 ID。
        exchange_order_id: 交易所订单 ID（提交后填充）。
        symbol: 交易对。
        side: 方向。
        order_type: 类型。
        status: 当前状态。
        size: 委托数量。
        price: 委托价格。
        filled_size: 已成交数量。
        avg_fill_price: 平均成交价。
        fills: 成交记录列表。
        created_at: 创建时间。
        updated_at: 最后更新时间。
    """
    client_order_id: ClientOrderId
    symbol: Symbol
    side: OrderSide
    order_type: OrderType
    size: Quantity
    price: Price | None
    status: OrderStatus = OrderStatus.PENDING
    exchange_order_id: ExchangeOrderId | None = None
    filled_size: Quantity = field(default_factory=lambda: Quantity(Decimal("0")))
    avg_fill_price: Price | None = None
    fills: list[Fill] = field(default_factory=list)
    created_at: int = 0  # Unix ms
    updated_at: int = 0  # Unix ms

    @property
    def remaining_size(self) -> Quantity:
        """剩余未成交数量。"""
        return Quantity(self.size - self.filled_size)

    @property
    def is_active(self) -> bool:
        """是否处于活跃状态（可继续成交或撤单）。"""
        return self.status in (OrderStatus.SUBMITTED, OrderStatus.PARTIAL_FILL)

    @property
    def is_terminal(self) -> bool:
        """是否处于终态。"""
        return self.status in (OrderStatus.FILLED, OrderStatus.CANCELLED, OrderStatus.REJECTED)
```

#### `domain/order/state_machine.py`

```python
"""订单状态机。

定义合法的状态转换路径，非法转换抛出 OrderStateError。

状态转换图:
    PENDING → SUBMITTED → PARTIAL_FILL → FILLED
                      ↘                ↘
                       CANCELLED        CANCELLED
                       REJECTED
"""

from __future__ import annotations
from domain.order.value_objects import OrderStatus
from domain.order.exceptions import OrderStateError

# 合法转换表
_TRANSITIONS: dict[OrderStatus, frozenset[OrderStatus]] = {
    OrderStatus.PENDING: frozenset({OrderStatus.SUBMITTED, OrderStatus.REJECTED}),
    OrderStatus.SUBMITTED: frozenset({OrderStatus.PARTIAL_FILL, OrderStatus.FILLED, OrderStatus.CANCELLED, OrderStatus.REJECTED}),
    OrderStatus.PARTIAL_FILL: frozenset({OrderStatus.PARTIAL_FILL, OrderStatus.FILLED, OrderStatus.CANCELLED}),
    OrderStatus.FILLED: frozenset(),      # 终态
    OrderStatus.CANCELLED: frozenset(),   # 终态
    OrderStatus.REJECTED: frozenset(),    # 终态
}

class OrderStateMachine:
    """订单状态机：验证状态转换合法性。"""

    @staticmethod
    def can_transition(from_status: OrderStatus, to_status: OrderStatus) -> bool:
        """检查是否可以从 from_status 转换到 to_status。"""
        return to_status in _TRANSITIONS.get(from_status, frozenset())

    @staticmethod
    def transition(from_status: OrderStatus, to_status: OrderStatus) -> OrderStatus:
        """执行状态转换。非法转换抛出 OrderStateError。"""
        if not OrderStateMachine.can_transition(from_status, to_status):
            raise OrderStateError(
                f"非法状态转换: {from_status.value} → {to_status.value}"
            )
        return to_status
```

#### `domain/order/events.py`

```python
"""订单领域事件。"""

from __future__ import annotations
from dataclasses import dataclass

from domain.shared.events import DomainEvent
from domain.shared.types import Symbol, ExchangeOrderId, ClientOrderId
from domain.order.value_objects import OrderSide, OrderStatus

@dataclass(frozen=True)
class OrderSubmitted(DomainEvent):
    """订单已提交交易所。"""
    client_order_id: ClientOrderId = ""
    exchange_order_id: ExchangeOrderId = ""
    symbol: Symbol = Symbol("")
    side: OrderSide = OrderSide.BUY

@dataclass(frozen=True)
class OrderFilled(DomainEvent):
    """订单成交。"""
    exchange_order_id: ExchangeOrderId = ""
    symbol: Symbol = Symbol("")
    final_status: OrderStatus = OrderStatus.FILLED

@dataclass(frozen=True)
class OrderCancelled(DomainEvent):
    """订单已撤单。"""
    exchange_order_id: ExchangeOrderId = ""

@dataclass(frozen=True)
class OrderRejected(DomainEvent):
    """订单被拒绝。"""
    client_order_id: ClientOrderId = ""
    reason: str = ""
```

#### `domain/order/exceptions.py`

```python
"""订单异常层次。"""

from __future__ import annotations

class OrderError(Exception):
    """订单异常基类。"""

class OrderSubmitError(OrderError):
    """下单失败。"""

class OrderCancelError(OrderError):
    """撤单失败。"""

class OrderStateError(OrderError):
    """非法状态转换。"""
```

### 5.3 领域层 — 风控上下文

#### `domain/risk/rules.py`

```python
"""风控规则与检查结果。"""

from __future__ import annotations
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Any

from domain.order.value_objects import OrderRequest

@dataclass(frozen=True)
class RiskCheckResult:
    """单项风控检查结果。

    Attributes:
        passed: 是否通过。
        rule_id: 规则标识（如 "balance_check"）。
        reason: 失败原因（通过时为空字符串）。
        context: 检查上下文数据。
    """
    passed: bool
    rule_id: str
    reason: str = ""
    context: dict[str, Any] = None  # type: ignore[assignment]

class RiskRule(ABC):
    """风控规则抽象基类。

    12 道检查的具体实现在 M9（RiskEngine）中完成。
    M1 仅定义接口。
    """

    @property
    @abstractmethod
    def rule_id(self) -> str:
        """规则唯一标识。"""

    @abstractmethod
    async def check(self, request: OrderRequest, context: dict[str, Any]) -> RiskCheckResult:
        """执行风控检查。

        Args:
            request: 订单请求。
            context: 风控上下文（余额、仓位、行情等）。

        Returns:
            检查结果。
        """
```

#### `domain/risk/circuit_breaker.py`

```python
"""熔断器状态机。

状态转换:
    NORMAL ⇄ TRIPPED
    TRIPPED → NORMAL (人工或自动恢复)
"""

from __future__ import annotations
from dataclasses import dataclass, field
from enum import Enum
from typing import Optional

class CircuitBreakerState(Enum):
    """熔断器状态。"""
    NORMAL = "normal"
    TRIPPED = "tripped"

@dataclass
class CircuitBreaker:
    """熔断器。

    触发后阻止开新仓，已有仓位按策略管理。

    Attributes:
        state: 当前状态。
        trigger_reason: 触发原因（TRIPPED 时非空）。
        triggered_at: 触发时间戳（Unix ms）。
        trip_count: 累计触发次数。
    """
    state: CircuitBreakerState = CircuitBreakerState.NORMAL
    trigger_reason: str = ""
    triggered_at: int = 0
    trip_count: int = 0

    def trip(self, reason: str, timestamp: int) -> None:
        """触发熔断。"""
        self.state = CircuitBreakerState.TRIPPED
        self.trigger_reason = reason
        self.triggered_at = timestamp
        self.trip_count += 1

    def reset(self) -> None:
        """恢复熔断器（人工或自动）。"""
        self.state = CircuitBreakerState.NORMAL
        self.trigger_reason = ""

    @property
    def is_tripped(self) -> bool:
        """是否已熔断。"""
        return self.state == CircuitBreakerState.TRIPPED
```

### 5.4 领域层 — 策略上下文

#### `domain/strategy/signal.py`

```python
"""交易信号值对象。"""

from __future__ import annotations
from dataclasses import dataclass
from enum import Enum
from typing import Optional

from domain.shared.types import Symbol, Timestamp

class SignalDirection(Enum):
    """信号方向。"""
    LONG = "long"
    SHORT = "short"
    NEUTRAL = "neutral"

@dataclass(frozen=True)
class Signal:
    """交易信号。

    由信号引擎生成，策略引擎消费。

    Attributes:
        symbol: 交易对。
        direction: 方向（多/空/中性）。
        strength: 信号强度（0.0 ~ 1.0）。
        timestamp: 信号生成时间。
        timeframe: 时间周期（"15m" / "1H"）。
        indicator_values: 触发信号的指标值快照。
    """
    symbol: Symbol
    direction: SignalDirection
    strength: float
    timestamp: Timestamp
    timeframe: str
    indicator_values: dict[str, float] = field(default_factory=dict)  # type: ignore[name-defined]
```

> **注意**：`field` 需从 `dataclasses` import，此处省略 import 行，实际代码中补全。

#### `domain/strategy/state.py`

```python
"""策略状态机。

状态转换:
    WAIT_SIGNAL → OPEN_POSITION → MANAGE_POSITION → CLOSE → WAIT_SIGNAL
                                ↑                                  │
                                └──────────────────────────────────┘
"""

from __future__ import annotations
from enum import Enum
from domain.strategy.exceptions import StrategyError

class StrategyState(Enum):
    """策略状态。"""
    WAIT_SIGNAL = "wait_signal"
    OPEN_POSITION = "open_position"
    MANAGE_POSITION = "manage_position"
    CLOSE = "close"

_TRANSITIONS: dict[StrategyState, frozenset[StrategyState]] = {
    StrategyState.WAIT_SIGNAL: frozenset({StrategyState.OPEN_POSITION}),
    StrategyState.OPEN_POSITION: frozenset({StrategyState.MANAGE_POSITION, StrategyState.CLOSE}),
    StrategyState.MANAGE_POSITION: frozenset({StrategyState.CLOSE, StrategyState.MANAGE_POSITION}),
    StrategyState.CLOSE: frozenset({StrategyState.WAIT_SIGNAL}),
}

class StrategyStateMachine:
    """策略状态机：验证状态转换合法性。"""

    @staticmethod
    def can_transition(from_state: StrategyState, to_state: StrategyState) -> bool:
        return to_state in _TRANSITIONS.get(from_state, frozenset())

    @staticmethod
    def transition(from_state: StrategyState, to_state: StrategyState) -> StrategyState:
        if not StrategyStateMachine.can_transition(from_state, to_state):
            raise StrategyError(
                f"非法策略状态转换: {from_state.value} → {to_state.value}"
            )
        return to_state
```

#### `domain/strategy/base.py`

```python
"""策略抽象基类。"""

from __future__ import annotations
from abc import ABC, abstractmethod
from typing import Any

from domain.strategy.signal import Signal
from domain.strategy.state import StrategyState
from domain.market.candle import Candle

class StrategyBase(ABC):
    """策略基类。

    所有策略继承此类，实现 on_signal 和 on_tick 方法。
    具体趋势跟踪策略在 M11 实现。

    Attributes:
        name: 策略名称。
        state: 当前策略状态。
    """

    def __init__(self, name: str) -> None:
        self._name = name
        self._state: StrategyState = StrategyState.WAIT_SIGNAL

    @property
    def name(self) -> str:
        return self._name

    @property
    def state(self) -> StrategyState:
        return self._state

    @abstractmethod
    async def on_signal(self, signal: Signal) -> None:
        """处理交易信号。

        Args:
            signal: 交易信号。
        """

    @abstractmethod
    async def on_candle(self, candle: Candle) -> None:
        """处理新 K 线闭合。

        Args:
            candle: 已闭合的 K 线。
        """
```

### 5.5 领域层 — 行情上下文

#### `domain/market/candle.py`

```python
"""K 线值对象。"""

from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from domain.shared.types import Symbol, Timestamp, Price, Quantity

class CandleInterval(Enum):
    """K 线周期。"""
    M1 = "1m"
    M5 = "5m"
    M15 = "15m"
    H1 = "1H"
    H4 = "4H"
    D1 = "1D"

@dataclass(frozen=True)
class Candle:
    """K 线（OHLCV）。

    不可变值对象，表示一根已闭合的 K 线。

    Attributes:
        symbol: 交易对。
        interval: 周期。
        open: 开盘价。
        high: 最高价。
        low: 最低价。
        close: 收盘价。
        volume: 成交量。
        timestamp: 开盘时间（Unix ms）。
        confirmed: 是否已闭合。
    """
    symbol: Symbol
    interval: CandleInterval
    open: Price
    high: Price
    low: Price
    close: Price
    volume: Quantity
    timestamp: Timestamp
    confirmed: bool = True
```

### 5.6 领域层 — 账户上下文

#### `domain/account/balance.py`

```python
"""账户余额实体。"""

from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal

@dataclass
class Balance:
    """账户余额。

    Attributes:
        currency: 币种（如 "USDT"）。
        available: 可用余额。
        frozen: 冻结余额。
        total: 总余额（available + frozen）。
    """
    currency: str
    available: Decimal
    frozen: Decimal
    total: Decimal

    @property
    def is_sufficient(self) -> bool:
        """可用余额是否大于零。"""
        return self.available > Decimal("0")
```

#### `domain/account/position.py`

```python
"""仓位实体。"""

from __future__ import annotations
from dataclasses import dataclass
from decimal import Decimal
from enum import Enum

from domain.shared.types import Symbol, Price, Quantity

class PositionSide(Enum):
    """仓位方向（单向模式下 net）。"""
    NET_LONG = "net_long"
    NET_SHORT = "net_short"
    NONE = "none"

@dataclass
class Position:
    """仓位。

    单向持仓模式（MASTER-023），多空双向。

    Attributes:
        symbol: 交易对。
        side: 仓位方向。
        size: 持仓数量（正数）。
        entry_price: 开仓均价。
        margin: 保证金。
        leverage: 杠杆倍数。
        unrealized_pnl: 未实现盈亏。
        liquidation_price: 强平价格。
        timestamp: 最后更新时间。
    """
    symbol: Symbol
    side: PositionSide
    size: Quantity
    entry_price: Price
    margin: Decimal
    leverage: int
    unrealized_pnl: Decimal = Decimal("0")
    liquidation_price: Price | None = None
    timestamp: int = 0

    @property
    def is_open(self) -> bool:
        """是否有持仓。"""
        return self.side != PositionSide.NONE and self.size > 0
```

### 5.7 端口接口层

6 个端口接口按 `03_SYSTEM_ARCHITECTURE.md` 第 3 节的签名定义实现。每个端口为 ABC 抽象类，只 import 领域层类型 + stdlib（`DIR-030`、`ARCH-053`）。

| 端口文件 | 抽象方法 | 依据 |
|---------|---------|------|
| `order_port.py` | `place_order`, `cancel_order`, `get_order`, `get_open_orders` | `ARCH-040` |
| `market_data_port.py` | `subscribe_candles`, `get_historical_candles`, `get_orderbook` | `ARCH-043` |
| `account_port.py` | `get_balance`, `get_position`, `get_bills` | `ARCH-045` |
| `risk_port.py` | `check_order`, `is_circuit_broken`, `emergency_stop` | `ARCH-047` |
| `repository_port.py` | `save`, `get_by_id`, `delete` (Generic[T]) | `ARCH-048` |
| `notification_port.py` | `send_alert` | `ARCH-051` |

### 5.8 DI 容器

#### `infrastructure/di/container.py`

```python
"""依赖注入容器。

根据运行模式注入对应的端口实现（ARCH-065、ARCH-066）。

M1 实现基础注册/解析功能。具体端口实现的注入方法在后续 Milestone 中添加
（M5 添加 OKX 适配器后实现 get_order_port 等方法）。
"""

from __future__ import annotations
from typing import Any, Callable, TypeVar, Type

T = TypeVar("T")

class ServiceNotFoundError(KeyError):
    """请求的服务未注册。"""

class DIContainer:
    """依赖注入容器。

    支持:
    - 单例注册（register）
    - 工厂注册（register_factory，延迟创建）
    - 类型解析（resolve）

    Attributes:
        _instances: 已创建的单例实例。
        _factories: 注册的工厂函数。
    """

    def __init__(self) -> None:
        self._instances: dict[str, Any] = {}
        self._factories: dict[str, Callable[[], Any]] = {}

    def register(self, key: str, instance: Any) -> None:
        """注册单例实例。

        Args:
            key: 服务标识。
            instance: 实例对象。
        """
        self._instances[key] = instance

    def register_factory(self, key: str, factory: Callable[[], Any]) -> None:
        """注册工厂函数（延迟创建单例）。

        首次 resolve 时调用工厂创建实例并缓存。

        Args:
            key: 服务标识。
            factory: 工厂函数，返回实例。
        """
        self._factories[key] = factory

    def resolve(self, key: str) -> Any:
        """解析服务。

        优先返回已缓存的单例实例。
        若有工厂且未创建，调用工厂创建并缓存。
        若未注册，抛出 ServiceNotFoundError。

        Args:
            key: 服务标识。

        Returns:
            服务实例。

        Raises:
            ServiceNotFoundError: 服务未注册。
        """
        if key in self._instances:
            return self._instances[key]
        if key in self._factories:
            instance = self._factories[key]()
            self._instances[key] = instance
            del self._factories[key]
            return instance
        raise ServiceNotFoundError(f"服务未注册: {key}")

    def resolve_typed(self, service_type: Type[T]) -> T:
        """按类型解析服务。

        Args:
            service_type: 服务类型。

        Returns:
            服务实例。

        Raises:
            ServiceNotFoundError: 类型未注册。
        """
        key = service_type.__name__
        return self.resolve(key)  # type: ignore[return-value]

    def has(self, key: str) -> bool:
        """检查服务是否已注册。"""
        return key in self._instances or key in self._factories

    def clear(self) -> None:
        """清空所有注册（用于测试）。"""
        self._instances.clear()
        self._factories.clear()
```

### 5.9 入口层骨架

#### `entry/bootstrap.py`

```python
"""系统启动器。

负责组装依赖、初始化 DI 容器、启动系统。

M1 仅提供骨架结构。完整的启动流程（配置加载、日志初始化、数据库连接、
行情订阅、策略启动）在 M2-M11 逐步实现。
"""

from __future__ import annotations
import logging
from infrastructure.di.container import DIContainer

logger = logging.getLogger(__name__)

class Bootstrap:
    """系统启动器。

    职责:
    1. 创建 DI 容器
    2. 注册基础服务（M2 后实现配置/日志注册）
    3. 组装端口实现（M5 后实现适配器注册）
    4. 启动事件循环（M7 后实现行情订阅）

    M1 仅实现 DI 容器创建，验证容器可用。
    """

    def __init__(self) -> None:
        self._container = DIContainer()

    @property
    def container(self) -> DIContainer:
        """获取 DI 容器实例。"""
        return self._container

    async def setup(self) -> None:
        """初始化系统。

        M1: 创建空 DI 容器。
        M2+: 加载配置、初始化日志。
        M4+: 连接数据库、Redis。
        M5+: 注册 OKX 适配器。
        M11+: 启动策略引擎。
        """
        logger.info("XPR 系统初始化开始")
        logger.info("DI 容器已创建")
        logger.info("XPR 系统初始化完成")

    async def shutdown(self) -> None:
        """优雅关闭系统。

        M1: 空操作。
        M4+: 关闭数据库连接。
        M5+: 关闭 WebSocket 连接。
        """
        logger.info("XPR 系统关闭")
```

---

## 6. 测试方案

### 6.1 测试范围

M1 的测试聚焦于**领域层单元测试**和 **DI 容器单元测试**。

| 测试目标 | 测试类型 | 文件 | 测试数量（估计） |
|---------|---------|------|----------------|
| 共享类型 | 单元 | `test_types.py` | 5 |
| DomainEvent | 单元 | `test_events.py` | 3 |
| Result 类型 | 单元 | `test_result.py` | 4 |
| 订单值对象 | 单元 | `test_value_objects.py` | 8 |
| 订单实体 | 单元 | `test_entities.py` | 10 |
| 订单状态机 | 单元 | `test_state_machine.py` | 12 |
| 订单事件 | 单元 | `test_events.py` | 4 |
| 风控规则 | 单元 | `test_rules.py` | 3 |
| 熔断器 | 单元 | `test_circuit_breaker.py` | 6 |
| 策略信号 | 单元 | `test_signal.py` | 5 |
| 策略状态机 | 单元 | `test_state.py` | 8 |
| K 线 | 单元 | `test_candle.py` | 4 |
| 仓位 | 单元 | `test_position.py` | 5 |
| DI 容器 | 单元 | `test_container.py` | 10 |
| **合计** | | | **~87** |

### 6.2 测试规范

- **AAA 三段式**（`CODE-120`）：每个测试函数分为 Arrange / Act / Assert，段间空行
- **命名**（`CODE-121`）：`test_{被测方法}_{场景}`，如 `test_transition_pending_to_submitted_success`
- **单一行为**（`CODE-122`）：每个测试函数只验证一个行为
- **覆盖率**（`CODE-123`）：单元测试 >= 90%
- **无外部依赖**（`CODE-126`）：全部 mock，无网络/数据库
- **独立可运行**（`CODE-125`）：测试间无状态依赖

### 6.3 测试示例

```python
# tests/unit/domain/order/test_state_machine.py
"""订单状态机单元测试。"""

import pytest
from domain.order.value_objects import OrderStatus
from domain.order.state_machine import OrderStateMachine
from domain.order.exceptions import OrderStateError


class TestOrderStateMachine:
    """订单状态机测试。"""

    def test_can_transition_pending_to_submitted(self) -> None:
        """PENDING → SUBMITTED 应允许。"""
        # Arrange
        from_status = OrderStatus.PENDING
        to_status = OrderStatus.SUBMITTED

        # Act
        result = OrderStateMachine.can_transition(from_status, to_status)

        # Assert
        assert result is True

    def test_transition_pending_to_submitted_returns_target(self) -> None:
        """执行 PENDING → SUBMITTED 应返回 SUBMITTED。"""
        # Arrange
        from_status = OrderStatus.PENDING
        to_status = OrderStatus.SUBMITTED

        # Act
        result = OrderStateMachine.transition(from_status, to_status)

        # Assert
        assert result == OrderStatus.SUBMITTED

    def test_transition_filled_to_submitted_raises_error(self) -> None:
        """FILLED → SUBMITTED 应抛出 OrderStateError（终态不可转出）。"""
        # Arrange
        from_status = OrderStatus.FILLED
        to_status = OrderStatus.SUBMITTED

        # Act & Assert
        with pytest.raises(OrderStateError, match="非法状态转换"):
            OrderStateMachine.transition(from_status, to_status)

    def test_can_transition_filled_to_anything_returns_false(self) -> None:
        """FILLED 是终态，不可转出。"""
        # Arrange
        from_status = OrderStatus.FILLED

        # Act & Assert
        for to_status in OrderStatus:
            if to_status == OrderStatus.FILLED:
                continue
            assert OrderStateMachine.can_transition(from_status, to_status) is False
```

```python
# tests/unit/infrastructure/di/test_container.py
"""DI 容器单元测试。"""

import pytest
from infrastructure.di.container import DIContainer, ServiceNotFoundError


class TestDIContainer:
    """DI 容器测试。"""

    def test_register_and_resolve_instance(self) -> None:
        """注册实例后应能解析返回同一实例。"""
        # Arrange
        container = DIContainer()
        expected = {"key": "value"}

        # Act
        container.register("config", expected)
        result = container.resolve("config")

        # Assert
        assert result is expected

    def test_register_factory_creates_on_first_resolve(self) -> None:
        """工厂注册后首次 resolve 应调用工厂创建实例。"""
        # Arrange
        container = DIContainer()
        call_count = 0

        def factory() -> dict[str, str]:
            nonlocal call_count
            call_count += 1
            return {"created": "yes"}

        # Act
        container.register_factory("service", factory)
        result = container.resolve("service")

        # Assert
        assert result == {"created": "yes"}
        assert call_count == 1

    def test_factory_result_is_cached(self) -> None:
        """工厂创建的实例应被缓存，二次 resolve 不再调用工厂。"""
        # Arrange
        container = DIContainer()
        call_count = 0

        def factory() -> str:
            nonlocal call_count
            call_count += 1
            return "instance"

        container.register_factory("svc", factory)

        # Act
        first = container.resolve("svc")
        second = container.resolve("svc")

        # Assert
        assert first is second
        assert call_count == 1

    def test_resolve_unregistered_raises_error(self) -> None:
        """解析未注册的服务应抛出 ServiceNotFoundError。"""
        # Arrange
        container = DIContainer()

        # Act & Assert
        with pytest.raises(ServiceNotFoundError, match="服务未注册"):
            container.resolve("nonexistent")

    def test_has_returns_true_for_registered(self) -> None:
        """已注册的服务 has() 应返回 True。"""
        # Arrange
        container = DIContainer()
        container.register("svc", "value")

        # Act
        result = container.has("svc")

        # Assert
        assert result is True

    def test_has_returns_false_for_unregistered(self) -> None:
        """未注册的服务 has() 应返回 False。"""
        # Arrange
        container = DIContainer()

        # Act
        result = container.has("nonexistent")

        # Assert
        assert result is False

    def test_clear_removes_all_registrations(self) -> None:
        """clear() 应清空所有注册。"""
        # Arrange
        container = DIContainer()
        container.register("svc1", "val1")
        container.register_factory("svc2", lambda: "val2")

        # Act
        container.clear()

        # Assert
        assert not container.has("svc1")
        assert not container.has("svc2")
```

### 6.4 import-linter 验证

M1 必须通过 4 条 import-linter 契约（`CICD-065`）：

| 契约 | 验证内容 | M1 通过条件 |
|------|---------|------------|
| `domain-isolation` | 领域层不 import 适配器/基础设施/用例/入口/端口/第三方 | 领域层纯 stdlib |
| `usecase-deps` | 用例层不 import 适配器/基础设施/入口 | 用例层为空 `__init__.py` |
| `adapter-deps` | 适配器不 import 用例/入口 | 适配器为空 `__init__.py` |
| `port-purity` | 端口不 import 适配器/基础设施/第三方 | 端口只 import 领域层 |

### 6.5 mypy 验证

```bash
mypy --strict xpr/domain/    # 领域层零错误
mypy --strict xpr/ports/     # 端口层零错误
mypy --strict xpr/infrastructure/di/  # DI 容器零错误
mypy --strict xpr/           # 全项目零错误
```

---

## 7. 风险分析

### 7.1 技术风险

| # | 风险 | 等级 | 影响 | 缓解措施 |
|---|------|------|------|---------|
| R1 | 领域层意外 import 第三方库 | **高** | `ARCH-011` 违规，CI 失败 | import-linter domain-isolation 契约 + mypy --strict + code review |
| R2 | 端口接口 import 适配器/基础设施类型 | **高** | `ARCH-053` 违规，端口不纯 | import-linter port-purity 契约 + 端口只 import domain/ |
| R3 | mypy --strict 在领域层报错（泛型/Any） | **中** | CI 失败 | 领域层用 `NewType` 而非 `Any`；dataclass frozen 保证不可变 |
| R4 | Docker 构建失败（Python 3.12 + 依赖编译） | **中** | 开发环境不可用 | 用 `python:3.12-slim` + `build-essential` + `libpq-dev`；开发环境仅启动 PG+Redis |
| R5 | import-linter 版本不兼容 | **低** | CI architecture-guard 失败 | 固定 import-linter 版本在 pyproject.toml |
| R6 | Signal dataclass 的 `field(default_factory=...)` 在 frozen 中不可用 | **低** | 代码无法运行 | 用 `field(default_factory=dict)` 在 frozen dataclass 中合法（Python 3.10+） |

### 7.2 范围风险

| # | 风险 | 等级 | 影响 | 缓解措施 |
|---|------|------|------|---------|
| R7 | M1 范围过大（90 个文件） | **中** | 开发周期长 | 分 7 个 Step 逐步交付，每步可独立验证 |
| R8 | 领域模型设计不完善需返工 | **中** | 后续 Milestone 受影响 | M1 领域模型基于 03/05 规范的精确定义，风险可控 |
| R9 | 用例层/适配器层空 `__init__.py` 可能违反 AI-020 | **低** | 审查争议 | `__init__.py` 包含模块 docstring 说明包职责，非占位代码 |

### 7.3 依赖风险

| # | 风险 | 等级 | 影响 | 缓解措施 |
|---|------|------|------|---------|
| R10 | pydantic v2 与 mypy --strict 兼容性 | **低** | 类型检查失败 | pydantic v2 原生支持 mypy strict；M1 领域层不依赖 pydantic |
| R11 | SQLAlchemy 2.0 async 需要 asyncpg | **低** | M4 才需要 | M1 不安装 SQLAlchemy，仅 pyproject.toml 声明依赖 |

### 7.4 红线对照

| 红线 | M1 风险 | 缓解 |
|------|---------|------|
| `AI-020` 不生成 demo 代码 | 用例层/适配器层空 `__init__.py` | `__init__.py` 含 docstring，非占位 |
| `AI-021` 不留 TODO | bootstrap.py 的 setup/shutdown 方法 | 注释说明后续 Milestone 添加的内容，非 TODO 标记 |
| `AI-024` 不跳过类型提示 | 全部 public 函数有 type hint | mypy --strict 验证 |
| `AI-026` 不跳过测试 | 领域层 + DI 容器有完整单元测试 | 覆盖率 >= 90% |
| `AI-028` 领域层不 import 基础设施 | 领域层纯 stdlib | import-linter 验证 |
| `AI-029` 不硬编码 | 交易对/周期等放 `constants.py` | 集中管理常量 |

---

## 8. 验收标准对照

| M1 验收标准（`MS-001`） | 达成方式 | 验证命令 |
|------------------------|---------|---------|
| 目录结构符合 `05_DIRECTORY_STANDARD.md` | Step 1 创建全部目录 | `tree xpr/` 对照 05 第 1-2 节 |
| 领域层零外部依赖（mypy 验证） | 领域层纯 stdlib | `mypy --strict xpr/domain/` + `lint-imports` |
| DI 容器可注册/解析基础服务 | Step 4 实现 DIContainer | `pytest tests/unit/infrastructure/di/test_container.py` |
| `docker-compose up` 可启动空服务无报错 | Step 6 创建 docker-compose.dev.yml | `docker compose -f deploy/docker/docker-compose.dev.yml up -d` |
| CI 流水线骨架可运行（lint + type check） | Step 5 创建 ci.yml + pyproject.toml | `ruff check xpr/` + `mypy --strict xpr/` + `lint-imports` |

---

## 9. 依赖列表

### 9.1 运行时依赖（pyproject.toml `[tool.poetry.dependencies]`）

| 包 | 版本约束 | 用途 | Milestone |
|------|---------|------|-----------|
| `fastapi` | `>=0.110,<0.120` | Web 框架（Dashboard） | M1 声明，M15 使用 |
| `uvicorn[standard]` | `>=0.29,<0.31` | ASGI 服务器 | M1 声明，M15 使用 |
| `sqlalchemy[asyncio]` | `>=2.0,<2.1` | ORM | M1 声明，M4 使用 |
| `asyncpg` | `>=0.29,<0.30` | PostgreSQL 异步驱动 | M1 声明，M4 使用 |
| `alembic` | `>=1.13,<1.14` | 数据库迁移 | M1 声明，M4 使用 |
| `redis[hiredis]` | `>=5.0,<6.0` | Redis 客户端 | M1 声明，M4 使用 |
| `aiohttp` | `>=3.9,<3.11` | HTTP 客户端 | M1 声明，M5 使用 |
| `websockets` | `>=12.0,<13.0` | WebSocket 客户端 | M1 声明，M6 使用 |
| `pydantic` | `>=2.6,<3.0` | 数据验证/配置 Schema | M1 声明，M2 使用 |
| `pyyaml` | `>=6.0,<7.0` | YAML 配置解析 | M1 声明，M2 使用 |
| `python-dotenv` | `>=1.0,<2.0` | .env 加载 | M1 声明，M2 使用 |
| `structlog` | `>=24.1,<25.0` | 结构化日志 | M1 声明，M3 使用 |

### 9.2 开发依赖（`[tool.poetry.group.dev.dependencies]`）

| 包 | 版本约束 | 用途 |
|------|---------|------|
| `ruff` | `>=0.5,<0.6` | Linter + Formatter |
| `mypy` | `>=1.10,<1.12` | 类型检查 |
| `pytest` | `>=8.0,<9.0` | 测试框架 |
| `pytest-asyncio` | `>=0.23,<0.24` | 异步测试支持 |
| `pytest-cov` | `>=5.0,<6.0` | 覆盖率统计 |
| `pytest-mock` | `>=3.12,<4.0` | Mock fixture |
| `import-linter` | `>=2.0,<3.0` | 架构依赖检查 |
| `bandit` | `>=1.7,<2.0` | 安全扫描 |
| `pip-audit` | `>=2.7,<3.0` | 依赖安全扫描 |
| `safety` | `>=3.0,<4.0` | 依赖漏洞检查 |
| `pre-commit` | `>=3.7,<4.0` | 预提交钩子 |
| `testcontainers[postgresql,redis]` | `>=4.0,<5.0` | 集成测试容器 |

---

## 10. pyproject.toml 关键配置

```toml
[tool.poetry]
name = "xpr"
version = "0.1.0"
description = "XPR Quantitative Trading Platform — OKX XRP-USDT-SWAP perpetual futures"
authors = ["XPR"]
packages = [{include = "xpr"}]

[tool.poetry.dependencies]
python = "^3.12"
fastapi = ">=0.110,<0.120"
uvicorn = {extras = ["standard"], version = ">=0.29,<0.31"}
sqlalchemy = {extras = ["asyncio"], version = ">=2.0,<2.1"}
asyncpg = ">=0.29,<0.30"
alembic = ">=1.13,<1.14"
redis = {extras = ["hiredis"], version = ">=5.0,<6.0"}
aiohttp = ">=3.9,<3.11"
websockets = ">=12.0,<13.0"
pydantic = ">=2.6,<3.0"
pyyaml = ">=6.0,<7.0"
python-dotenv = ">=1.0,<2.0"
structlog = ">=24.1,<25.0"

[tool.poetry.group.dev.dependencies]
ruff = ">=0.5,<0.6"
mypy = ">=1.10,<1.12"
pytest = ">=8.0,<9.0"
pytest-asyncio = ">=0.23,<0.24"
pytest-cov = ">=5.0,<6.0"
pytest-mock = ">=3.12,<4.0"
import-linter = ">=2.0,<3.0"
bandit = ">=1.7,<2.0"
pip-audit = ">=2.7,<3.0"
safety = ">=3.0,<4.0"
pre-commit = ">=3.7,<4.0"
testcontainers = {extras = ["postgresql", "redis"], version = ">=4.0,<5.0"}

# ── ruff ──────────────────────────────────────────────
[tool.ruff]
line-length = 100
target-version = "py312"

[tool.ruff.lint]
select = ["E", "W", "F", "I", "N", "UP", "B", "C4", "SIM", "ASYNC", "S", "T20"]

[tool.ruff.lint.per-file-ignores]
"tests/*" = ["S101"}  # 测试中允许 assert

# ── mypy ──────────────────────────────────────────────
[tool.mypy]
strict = true
warn_return_any = true
disallow_untyped_defs = true
disallow_any_generics = true
no_implicit_reexport = true
plugins = ["pydantic.mypy"]

[[tool.mypy.overrides]]
module = "xpr.domain.*"
disallow_any_explicit = false

# ── pytest ────────────────────────────────────────────
[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["xpr/tests"]
addopts = "--strict-markers --cov=xpr --cov-report=term-missing --cov-fail-under=90"
markers = [
    "fund_safety: 资金安全测试",
    "integration: 集成测试（需要外部服务）",
    "slow: 耗时较长的测试",
]

# ── import-linter ─────────────────────────────────────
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

---

## 11. 执行顺序总结

```
Step 1: 目录结构          → 验证: tree 对照 05
   ↓
Step 2: 领域层实现        → 验证: mypy --strict + import-linter
   ↓
Step 3: 端口接口层        → 验证: mypy --strict + import-linter port-purity
   ↓
Step 4: DI 容器骨架       → 验证: pytest test_container.py
   ↓
Step 5: 工程配置文件      → 验证: ruff + mypy + lint-imports
   ↓
Step 6: Docker 开发环境   → 验证: docker-compose up
   ↓
Step 7: 测试编写          → 验证: pytest --cov-fail-under=90
```

**每步完成后运行全量验证**：
```bash
ruff format --check xpr/ && ruff check xpr/ && mypy --strict xpr/ && lint-imports && pytest -m "unit and not slow" --cov=xpr --cov-fail-under=90
```

---

*本计划依据 `AI-080` 设计方案要求编制，涵盖 7 项产出。等待人类确认后方可开始编码。*
