# 03_SYSTEM_ARCHITECTURE — 系统架构文档

> **本文件定义 XPR 量化交易平台的系统架构——模块划分、端口与适配器定义、依赖规则、数据流、部署架构、扩展点。**
>
> 本文件正式使用 `ARCH-` 前缀定义系统架构详细规则。`MASTER-010`~`MASTER-015` 定义架构哲学（六边形/DDD/Clean Architecture/SOLID/DI/分层依赖），本文件将其落地为具体的模块设计和接口定义。
>
> 前置文件：`XPR_MASTER_SPEC.md`、`00_AI_DEVELOPMENT_SPEC.md`、`01_PROJECT_REQUIREMENTS.md`、`02_TECHNICAL_DESIGN.md`

---

## 文档元信息

| 项目 | 值 |
|------|-----|
| 文件 ID | `ARCH-000` |
| 版本 | 1.0.0 |
| 状态 | ACTIVE |
| 最后更新 | 2026-07-21 |

---

## 1. 架构总览

### 1.1 架构哲学落地

本文件将 `MASTER-010`~`MASTER-015` 的架构哲学落地为具体设计：

| 哲学规则 | 落地方案 | 规则 ID |
|---------|---------|---------|
| `MASTER-010` 六边形架构 | 定义 6 个端口接口，所有外部交互通过端口 | `ARCH-001` |
| `MASTER-011` DDD | 划分 5 个限界上下文（订单/风控/策略/行情/账户） | `ARCH-002` |
| `MASTER-012` Clean Architecture | 4 层依赖（基础设施 → 适配器 → 用例 → 领域） | `ARCH-003` |
| `MASTER-013` SOLID | 每个模块单一职责，依赖接口而非实现 | `ARCH-004` |
| `MASTER-014` 依赖注入 | 所有依赖通过构造函数注入，DI 容器管理 | `ARCH-005` |
| `MASTER-015` 分层依赖 | 领域层零外部依赖，mypy 验证 | `ARCH-006` |

### 1.2 系统全景图

```
┌─────────────────────────────────────────────────────────────────────┐
│                          入口层 (Entry)                               │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐           │
│  │ 启动器    │  │ Dashboard │  │ CLI 命令  │  │ 回测入口  │           │
│  │ Bootstrap│  │ FastAPI   │  │ 管理操作  │  │ Backtest │           │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘  └────┬─────┘           │
├───────┼─────────────┼─────────────┼─────────────┼─────────────────┤
│       │     用例层 (Use Cases)      │             │                  │
│  ┌────▼──────────────────────────────────────────▼────┐            │
│  │                                                      │            │
│  │  策略编排器    风控编排器    订单编排器    行情编排器  │            │
│  │  StrategyOrch   RiskOrch    OrderOrch    MarketOrch │            │
│  │                                                      │            │
│  ├──────────────────────────────────────────────────────┤            │
│  │              领域层 (Domain) — 纯 Python               │            │
│  │  ┌────────┐ ┌────────┐ ┌────────┐ ┌────────┐         │            │
│  │  │ 订单    │ │ 风控    │ │ 策略    │ │ 行情    │         │            │
│  │  │ 实体    │ │ 规则    │ │ 基类    │ │ 值对象  │         │            │
│  │  │ 状态机  │ │ 检查链  │ │ 信号    │ │ K线     │         │            │
│  │  └────────┘ └────────┘ └────────┘ └────────┘         │            │
│  │  ┌────────┐ ┌────────┐                               │            │
│  │  │ 账户    │ │ 共享    │                               │            │
│  │  │ 仓位    │ │ 事件    │                               │            │
│  │  └────────┘ └────────┘                               │            │
│  └──────────────────────────────────────────────────────┘            │
├──────────────────────────────────────────────────────────────────────┤
│                      适配器层 (Adapters)                              │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐           │
│  │ OKX REST │  │ OKX WS   │  │ PG 仓储   │  │ Redis    │           │
│  │ 适配器    │  │ 适配器    │  │ 适配器    │  │ 适配器    │           │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘  └────┬─────┘           │
├───────┼─────────────┼─────────────┼─────────────┼─────────────────┤
│       │    基础设施层 (Infrastructure)  │             │              │
│  ┌────▼─────┐  ┌────▼─────┐  ┌────▼─────┐  ┌────▼─────┐           │
│  │ aiohttp  │  │websockets│  │ asyncpg  │  │ redis-py │           │
│  │ HTTP 客户 │  │ WS 客户端 │  │ /SA 连接  │  │ async    │           │
│  └──────────┘  └──────────┘  └──────────┘  └──────────┘           │
└─────────────────────────────────────────────────────────────────────┘
```

> **规则 `ARCH-010`**：依赖方向严格由外向内：基础设施 → 适配器 → 用例 → 领域。内层不得 import 外层（依据 `MASTER-015`）。

> **规则 `ARCH-011`**：领域层（Domain）是纯 Python 代码，不依赖任何第三方库（除 stdlib + typing）。`mypy --strict` 验证零外部 import。

---

## 2. 模块划分（限界上下文）

### 2.1 五大限界上下文

| 上下文 | 职责 | 领域实体 | 规则 ID |
|--------|------|---------|---------|
| 订单（Order） | 订单生命周期管理 | Order, OrderRequest, Fill, Position | `ARCH-020` |
| 风控（Risk） | 风险检查、熔断、紧急停止 | RiskRule, RiskCheck, CircuitBreakerState | `ARCH-021` |
| 策略（Strategy） | 信号处理、策略决策、仓位管理 | Strategy, Signal, StrategyState, SizingRule | `ARCH-022` |
| 行情（Market） | 数据接收、清洗、缓存、持久化 | Candle, Tick, OrderBook, FundingRate | `ARCH-023` |
| 账户（Account） | 余额、仓位、账单、对账 | Account, Balance, Bill | `ARCH-024` |

> **规则 `ARCH-025`**：限界上下文之间通过领域事件（Domain Event）通信，不直接调用对方的内部方法。例外：策略编排器（用例层）可调用风控和订单用例。

### 2.2 上下文关系图

```
                    ┌──────────┐
                    │  行情     │
                    │  Market  │
                    └────┬─────┘
                         │ Candle/Tick 事件
                         ▼
┌──────────┐     ┌──────────┐     ┌──────────┐
│  策略     │────→│  风控     │────→│  订单     │
│ Strategy │     │  Risk    │     │  Order   │
└────┬─────┘     └────┬─────┘     └────┬─────┘
     │ Signal 决策    │ Risk 决策      │ Order 事件
     │                │                ▼
     │                │          ┌──────────┐
     │                └─────────→│  账户     │
     │                   对账     │ Account  │
     └──────────────────────────→└──────────┘
                  PnL 反馈
```

### 2.3 模块目录结构

```
xpr/
├── domain/                    # 领域层（纯 Python，零外部依赖）
│   ├── order/                 # 订单上下文
│   │   ├── entities.py        #   Order, Fill, Position 实体
│   │   ├── value_objects.py   #   OrderId, OrderSide, OrderType 值对象
│   │   ├── state_machine.py   #   订单状态机
│   │   └── events.py          #   OrderSubmitted, OrderFilled 等事件
│   ├── risk/                  # 风控上下文
│   │   ├── rules.py           #   12 道检查规则（纯逻辑）
│   │   ├── circuit_breaker.py #   熔断状态机
│   │   └── events.py          #   RiskTriggered, CircuitBroken 事件
│   ├── strategy/              # 策略上下文
│   │   ├── base.py            #   StrategyBase 抽象基类
│   │   ├── signal.py          #   Signal 值对象
│   │   ├── state.py           #   策略状态机
│   │   └── sizing.py          #   仓位 sizing 规则
│   ├── market/                # 行情上下文
│   │   ├── candle.py          #   Candle 值对象
│   │   ├── tick.py            #   Tick 值对象
│   │   └── orderbook.py       #   OrderBook 值对象
│   ├── account/               # 账户上下文
│   │   ├── balance.py         #   Balance 实体
│   │   └── position.py        #   Position 实体
│   └── shared/                # 共享内核
│       ├── events.py          #   DomainEvent 基类
│       ├── result.py          #   Result 类型（Success/Failure）
│       └── types.py           #   共享类型（Symbol, Timestamp 等）
│
├── use_cases/                 # 用例层（编排领域逻辑）
│   ├── strategy/              # 策略编排
│   │   └── orchestrate.py     #   信号 → 策略 → 风控 → 订单
│   ├── risk/                  # 风控编排
│   │   └── check_order.py     #   12 道检查编排
│   ├── order/                 # 订单编排
│   │   ├── place_order.py     #   下单用例
│   │   ├── cancel_order.py    #   撤单用例
│   │   └── reconcile.py       #   对账用例
│   └── market/                # 行情编排
│       ├── process_candle.py  #   K 线处理用例
│       └── replay.py          #   历史回放用例
│
├── adapters/                  # 适配器层（端口实现）
│   ├── okx/                   # OKX 适配器
│   │   ├── rest_client.py     #   OKX REST 客户端（OrderPort 实现）
│   │   ├── ws_client.py       #   OKX WebSocket 客户端（MarketDataPort 实现）
│   │   ├── signer.py          #   OKX 签名器
│   │   └── dto.py             #   OKX DTO ↔ 领域模型映射
│   ├── database/              # 数据库适配器
│   │   ├── repositories/      #   Repository 实现（各上下文）
│   │   ├── models.py          #   SQLAlchemy ORM 模型
│   │   └── mappers.py         #   ORM ↔ 领域模型映射
│   ├── redis/                 # Redis 适配器
│   │   ├── cache.py           #   缓存实现
│   │   └── pubsub.py          #   Pub/Sub 实现
│   └── backtest/              # 回测适配器
│       ├── sim_market.py      #   模拟行情源（MarketDataPort 实现）
│       ├── sim_matching.py    #   模拟撮合器（OrderPort 实现）
│       └── sim_position.py    #   模拟仓位追踪
│
├── infrastructure/            # 基础设施层（技术实现）
│   ├── db/                    # 数据库基础设施
│   │   ├── engine.py          #   SQLAlchemy AsyncEngine
│   │   ├── session.py         #   AsyncSession 工厂
│   │   └── pool.py            #   连接池
│   ├── redis/                 # Redis 基础设施
│   │   └── client.py          #   redis.asyncio 客户端
│   ├── http/                  # HTTP 基础设施
│   │   └── client.py          #   aiohttp ClientSession
│   ├── config/                # 配置基础设施
│   │   ├── loader.py          #   ConfigLoader
│   │   ├── schema.py          #   Pydantic 配置 Schema
│   │   └── secrets.py         #   SecretProvider
│   ├── logging/               # 日志基础设施
│   │   ├── configurator.py    #   LoggingConfigurator
│   │   ├── formatter.py       #   JSON formatter
│   │   └── context.py         #   log_context（trace_id 注入）
│   └── di/                    # 依赖注入容器
│             └── container.py  #   DI 容器
│
├── ports/                     # 端口接口定义（抽象）
│   ├── order_port.py          #   订单端口
│   ├── market_data_port.py    #   行情数据端口
│   ├── account_port.py        #   账户端口
│   ├── risk_port.py           #   风控端口
│   ├── repository_port.py     #   仓储端口
│   └── notification_port.py   #   通知端口
│
├── entry/                     # 入口层
│   ├── bootstrap.py           #   系统启动器
│   ├── dashboard/             #   FastAPI Dashboard
│   │   ├── app.py             #   FastAPI 应用
│   │   ├── routes/            #   API 路由
│   │   └── ws.py              #   WebSocket 推送
│   ├── cli/                   #   CLI 管理工具
│   │   ├── start.py           #   启动命令
│   │   ├── stop.py            #   停止命令
│   │   └── emergency.py       #   紧急停止命令
│   └── backtest/              #   回测入口
│       └── runner.py          #   回测运行器
│
├── tests/                     # 测试
│   ├── unit/                  #   单元测试（领域层）
│   ├── integration/           #   集成测试（适配器层）
│   ├── fund_safety/           #   资金安全测试
│   └── conftest.py            #   pytest 配置
│
├── pyproject.toml             # 项目配置
├── docker-compose.yml         # 开发环境
├── docker-compose.prod.yml    # 生产环境
├── Dockerfile                 # 多阶段构建
├── .env.example               # 环境变量示例
├── alembic.ini                # 数据库迁移配置
└── alembic/                   # 迁移脚本
```

> **规则 `ARCH-030`**：目录结构必须符合上述定义。新增目录需经架构审查批准。

> **规则 `ARCH-031`**：`ports/` 目录中的接口是系统唯一的抽象边界。适配器实现这些接口，用例依赖这些接口，领域层不知道接口的具体实现。

---

## 3. 端口与适配器定义

### 3.1 订单端口（OrderPort）

```python
# ports/order_port.py

from abc import ABC, abstractmethod
from domain.order.entities import Order, OrderRequest, Fill
from domain.order.value_objects import OrderId
from typing import Optional

class OrderPort(ABC):
    """订单端口：抽象订单提交/查询/撤单操作。"""

    @abstractmethod
    async def place_order(self, request: OrderRequest) -> Order:
        """提交订单到交易所。返回带交易所 ID 的 Order。"""
        ...

    @abstractmethod
    async def cancel_order(self, order_id: OrderId) -> bool:
        """撤单。返回是否成功。"""
        ...

    @abstractmethod
    async def get_order(self, order_id: OrderId) -> Optional[Order]:
        """查询订单状态。"""
        ...

    @abstractmethod
    async def get_open_orders(self) -> list[Order]:
        """获取所有未成交订单。"""
        ...
```

| 实现类 | 运行模式 | 规则 ID |
|--------|---------|---------|
| `OKXRestClient` | 模拟盘 / 实盘 | `ARCH-040` |
| `SimMatchingEngine` | 回测 | `ARCH-041` |

> **规则 `ARCH-042`**：策略/用例层只依赖 `OrderPort` 接口，不依赖 `OKXRestClient` 或 `SimMatchingEngine`。运行模式由 DI 容器注入决定（依据 `MASTER-014`）。

### 3.2 行情数据端口（MarketDataPort）

```python
# ports/market_data_port.py

from abc import ABC, abstractmethod
from domain.market.candle import Candle
from domain.market.orderbook import OrderBook
from typing import AsyncIterator

class MarketDataPort(ABC):
    """行情数据端口：抽象行情数据获取。"""

    @abstractmethod
    async def subscribe_candles(self, interval: str) -> AsyncIterator[Candle]:
        """订阅 K 线推送。"""
        ...

    @abstractmethod
    async def get_historical_candles(
        self, start: datetime, end: datetime, interval: str
    ) -> list[Candle]:
        """获取历史 K 线。"""
        ...

    @abstractmethod
    async def get_orderbook(self) -> OrderBook:
        """获取当前深度。"""
        ...
```

| 实现类 | 运行模式 | 规则 ID |
|--------|---------|---------|
| `OKXWebSocketClient` + `OKXRestClient` | 模拟盘 / 实盘 | `ARCH-043` |
| `MarketDataSimulator` | 回测 | `ARCH-044` |

### 3.3 账户端口（AccountPort）

```python
# ports/account_port.py

from abc import ABC, abstractmethod
from domain.account.balance import Balance
from domain.account.position import Position

class AccountPort(ABC):
    """账户端口：抽象账户信息获取。"""

    @abstractmethod
    async def get_balance(self) -> Balance:
        """获取账户余额。"""
        ...

    @abstractmethod
    async def get_position(self) -> Position:
        """获取当前仓位。"""
        ...

    @abstractmethod
    async def get_bills(self, start: datetime, end: datetime) -> list[Bill]:
        """获取账单流水。"""
        ...
```

| 实现类 | 运行模式 | 规则 ID |
|--------|---------|---------|
| `OKXRestClient`（Account API） | 模拟盘 / 实盘 | `ARCH-045` |
| `SimPositionTracker` | 回测 | `ARCH-046` |

### 3.4 风控端口（RiskPort）

```python
# ports/risk_port.py

from abc import ABC, abstractmethod
from domain.risk.rules import RiskCheckResult
from domain.order.value_objects import OrderRequest

class RiskPort(ABC):
    """风控端口：抽象风控检查。"""

    @abstractmethod
    async def check_order(self, request: OrderRequest) -> RiskCheckResult:
        """对订单请求执行风控检查。返回通过/拒绝 + 原因。"""
        ...

    @abstractmethod
    async def is_circuit_broken(self) -> bool:
        """查询熔断状态。"""
        ...

    @abstractmethod
    async def emergency_stop(self) -> bool:
        """触发紧急停止。"""
        ...
```

> **规则 `ARCH-047`**：风控端口的唯一实现是 `RiskEngine`。回测模式下风控引擎同样运行（验证策略行为合规），但不触发真实熔断。

### 3.5 仓储端口（RepositoryPort）

```python
# ports/repository_port.py

from abc import ABC, abstractmethod
from typing import Generic, TypeVar, Optional

T = TypeVar('T')

class RepositoryPort(ABC, Generic[T]):
    """仓储端口：抽象持久化操作。"""

    @abstractmethod
    async def save(self, entity: T) -> T:
        """保存实体。"""
        ...

    @abstractmethod
    async def get_by_id(self, entity_id: str) -> Optional[T]:
        """按 ID 查询。"""
        ...

    @abstractmethod
    async def delete(self, entity_id: str) -> bool:
        """删除实体。"""
        ...
```

| 实现类 | 数据源 | 规则 ID |
|--------|--------|---------|
| `OrderRepository` | PostgreSQL | `ARCH-048` |
| `CandleRepository` | PostgreSQL（分区表） | `ARCH-049` |
| `SignalRepository` | PostgreSQL | `ARCH-050` |

### 3.6 通知端口（NotificationPort）

```python
# ports/notification_port.py

from abc import ABC, abstractmethod

class NotificationPort(ABC):
    """通知端口：抽象告警通知。"""

    @abstractmethod
    async def send_alert(self, level: str, title: str, message: str) -> bool:
        """发送告警通知。"""
        ...
```

| 实现类 | 渠道 | 规则 ID |
|--------|------|---------|
| `TelegramNotifier` | Telegram | `ARCH-051` |
| `DiscordNotifier` | Discord | `ARCH-052` |

> **规则 `ARCH-053`**：所有端口接口定义在 `ports/` 目录。端口接口不含任何技术细节（无 aiohttp/redis/sqlalchemy import），确保领域层和用例层可独立测试。

---

## 4. 依赖规则

### 4.1 依赖矩阵

```
              │ 领域层 │ 用例层 │ 适配器 │ 基础设施 │ 入口层 │ 端口
──────────────┼────────┼────────┼────────┼─────────┼────────┼──────
 领域层        │   ✓    │   ✗    │   ✗    │   ✗     │   ✗    │  ✗
 用例层        │   ✓    │   ✓    │   ✗    │   ✗     │   ✗    │  ✓
 适配器层      │   ✓    │   ✗    │   ✓    │   ✓     │   ✗    │  ✓
 基础设施层    │   ✓    │   ✗    │   ✓    │   ✓     │   ✗    │  ✗
 入口层        │   ✓    │   ✓    │   ✗    │   ✓     │   ✓    │  ✓
 端口          │   ✓    │   ✗    │   ✗    │   ✗     │   ✗    │  ✓
```

✓ = 允许依赖，✗ = 禁止依赖

> **规则 `ARCH-060`**：领域层（domain/）不得 import 任何外层模块。包括：不 import 适配器、不 import 基础设施、不 import 端口接口、不 import 第三方库（除 stdlib）。

> **规则 `ARCH-061`**：用例层（use_cases/）可依赖领域层和端口接口，不得依赖适配器或基础设施。

> **规则 `ARCH-062`**：适配器层（adapters/）实现端口接口，可依赖领域层、端口接口和基础设施。

> **规则 `ARCH-063`**：基础设施层（infrastructure/）提供技术实现（数据库引擎、Redis 客户端、HTTP 客户端等），不包含业务逻辑。

> **规则 `ARCH-064`**：入口层（entry/）组装依赖、启动系统，是唯一可以 import DI 容器并注入具体实现的层。

### 4.2 依赖注入

```python
# infrastructure/di/container.py

class DIContainer:
    """依赖注入容器：根据运行模式注入对应的端口实现。"""

    def __init__(self, config: SystemConfig):
        self._config = config
        self._instances: dict[str, Any] = {}

    def get_order_port(self) -> OrderPort:
        if self._config.env == "live" or self._config.env == "paper":
            return OKXRestClient(...)
        elif self._config.env == "test":
            return SimMatchingEngine(...)

    def get_market_data_port(self) -> MarketDataPort:
        if self._config.env == "live" or self._config.env == "paper":
            return OKXWebSocketClient(...)
        elif self._config.env == "test":
            return MarketDataSimulator(...)

    # ... 其他端口
```

> **规则 `ARCH-065`**：所有组件通过 DI 容器获取依赖。禁止在代码中直接 `import` 具体实现类（除入口层和 DI 容器）。

> **规则 `ARCH-066`**：DI 容器是唯一知道"运行模式 → 具体实现"映射的地方。切换运行模式只需修改配置，不改业务代码（依据 `PRD-001`、`PRD-068`）。

### 4.3 依赖验证

> **规则 `ARCH-067`**：使用 `mypy --strict` 验证分层依赖。具体方法：
> - 领域层模块配置 `no_implicit_reexport = True`
> - 领域层不安装第三方包（pyproject.toml 中 domain/ 为独立包，仅依赖 stdlib）
> - CI 流水线增加 `import-linter` 检查，验证依赖矩阵

---

## 5. 数据流

### 5.1 实时交易数据流

```
                    OKX WebSocket
                         │
                    ┌────▼─────┐
                    │ OKX WS   │
                    │ Adapter  │
                    └────┬─────┘
                         │ 领域事件
                         ▼
                 ┌───────────────┐
                 │  事件总线      │
                 │  (Redis PubSub│
                 │   / 内存)     │
                 └──┬──┬──┬──┬──┘
                    │  │  │  │
          ┌─────────┘  │  │  └─────────┐
          ▼            ▼  ▼            ▼
    ┌──────────┐ ┌──────────┐ ┌──────────┐ ┌──────────┐
    │ 行情管理  │ │ 订单管理  │ │ 监控采集  │ │ Dashboard│
    │ UseCase  │ │ UseCase  │ │ 采集器    │ │  WS 推送 │
    └────┬─────┘ └────┬─────┘ └──────────┘ └──────────┘
         │            │
         ▼            │
    ┌──────────┐     │
    │ 信号引擎  │     │
    │ UseCase  │     │
    └────┬─────┘     │
         │ Signal    │
         ▼           │
    ┌──────────┐     │
    │ 策略引擎  │     │
    │ UseCase  │     │
    └────┬─────┘     │
         │ OrderReq  │
         ▼           │
    ┌──────────┐     │
    │ 风控引擎  │     │
    │ UseCase  │     │
    └────┬─────┘     │
         │ Pass      │
         ▼           │
    ┌──────────┐     │
    │ 订单引擎  │─────┘
    │ UseCase  │ Order 事件
    └────┬─────┘
         │
         ▼
    ┌──────────┐
    │ OKX REST │
    │ Adapter  │
    └──────────┘
```

> **规则 `ARCH-070`**：实时模式下，行情数据通过事件总线广播。订单路径（信号 → 策略 → 风控 → 订单）为同步 `await` 调用链，确保风控在下单前完成。

### 5.2 回测数据流

```
    PostgreSQL / CSV
         │
    ┌────▼─────┐
    │ 数据加载  │
    │ Loader   │
    └────┬─────┘
         │ 按 K 线逐根
         ▼
    ┌──────────────┐
    │ BacktestLoop │
    │ 事件驱动器    │
    └────┬─────────┘
         │ 推送 Candle
         ▼
    ┌──────────────┐
    │ MarketData   │  ← 实现 MarketDataPort
    │ Simulator    │
    └────┬─────────┘
         │
    ┌────▼─────────┐
    │  信号引擎     │  ← 与实盘同一实例
    └────┬─────────┘
         │
    ┌────▼─────────┐
    │  策略引擎     │  ← 与实盘同一实例
    └────┬─────────┘
         │ OrderRequest
    ┌────▼─────────┐
    │  风控引擎     │  ← 与实盘同一实例
    └────┬─────────┘
         │ Pass
    ┌────▼─────────┐
    │ Matching     │  ← 实现 OrderPort
    │ Engine (Sim) │
    └────┬─────────┘
         │ Fill
    ┌────▼─────────┐
    │ Position     │  ← 实现 AccountPort
    │ Tracker (Sim)│
    └────┬─────────┘
         │
    ┌────▼─────────┐
    │ Performance  │
    │ Analyzer     │
    └──────────────┘
```

> **规则 `ARCH-071`**：回测模式下，DI 容器注入 `MarketDataSimulator`（实现 `MarketDataPort`）和 `SimMatchingEngine`（实现 `OrderPort`），策略/风控/信号引擎代码零改动（依据 `TDS-054`、`PRD-080`）。

### 5.3 三模式切换

```
                    ┌─────────────────────────────────────┐
                    │         用例层（不变）                 │
                    │  策略编排 / 风控编排 / 订单编排         │
                    └──────────────┬──────────────────────┘
                                   │ 依赖接口
                    ┌──────────────▼──────────────────────┐
                    │         端口接口（不变）               │
                    │  OrderPort / MarketDataPort / ...    │
                    └──────────────┬──────────────────────┘
                                   │ DI 注入
              ┌────────────────────┼────────────────────┐
              │                    │                     │
    ┌─────────▼──────┐  ┌─────────▼──────┐  ┌─────────▼──────┐
    │   实盘/模拟      │  │     回测        │  │   （未来扩展）   │
    │  OKX 适配器      │  │  模拟适配器     │  │  新交易所适配器 │
    └────────────────┘  └────────────────┘  └────────────────┘
```

> **规则 `ARCH-072`**：三模式切换通过 DI 容器配置实现，零代码改动。新增运行模式只需实现对应的端口适配器（依据 `PRD-001`、`MASTER-010`）。

---

## 6. 部署架构

### 6.1 Docker Compose 拓扑

```
┌─────────────────────────────────────────────────────┐
│                  Docker Host                         │
│                                                      │
│  ┌──────────────┐    ┌──────────────┐              │
│  │  xpr-trader   │    │ xpr-dashboard │              │
│  │  交易引擎      │    │ Dashboard API │              │
│  │  :internal    │    │ :8080         │              │
│  └──────┬───────┘    └──────┬───────┘              │
│         │                   │                       │
│         └───────┬───────────┘                       │
│                 │                                    │
│  ┌──────────────▼───────┐  ┌──────────────┐        │
│  │  Redis                │  │  PostgreSQL   │        │
│  │  :6379                │  │  :5432        │        │
│  │  (缓存/队列/锁)        │  │  (持久化)     │        │
│  └───────────────────────┘  └──────────────┘        │
│                                                      │
│  ┌──────────────────────────────────────────┐       │
│  │  Volumes:                                 │       │
│  │  - pg_data (PostgreSQL 数据)              │       │
│  │  - redis_data (Redis AOF)                 │       │
│  │  - logs/ (日志文件)                       │       │
│  └──────────────────────────────────────────┘       │
└─────────────────────────────────────────────────────┘
         │                           │
         ▼                           ▼
    OKX WebSocket               OKX REST API
    (行情/账户推送)              (订单/查询)
```

| 规则 ID | 要求 |
|---------|------|
| `ARCH-080` | 交易引擎与 Dashboard 独立容器，可独立重启 |
| `ARCH-081` | 交易引擎不暴露外部端口，仅 Dashboard 暴露 8080 |
| `ARCH-082` | 数据库和 Redis 使用 Docker Volume 持久化 |
| `ARCH-083` | 日志同时输出到 stdout 和文件，文件按大小/时间轮转 |

### 6.2 网络隔离

```
外部网络：
  - OKX API（出站 HTTPS/WSS）
  - Dashboard 用户（入站 HTTP/WS，经认证）

内部网络（Docker network）：
  - xpr-trader ↔ Redis
  - xpr-trader ↔ PostgreSQL
  - xpr-dashboard ↔ Redis（只读缓存）
  - xpr-dashboard ↔ PostgreSQL（只读查询）
```

> **规则 `ARCH-084`**：交易引擎和 Dashboard 通过 Docker 内部网络通信，不经过外部网络。Dashboard 不直接访问 OKX API。

### 6.3 K8s 扩展预留

当前使用 Docker Compose（依据决策 D2）。架构预留 K8s 扩展：

| 组件 | Compose | K8s（未来） |
|------|---------|------------|
| 交易引擎 | 1 容器 | 1 Pod（StatefulSet，单实例） |
| Dashboard | 1 容器 | 1 Deployment + Service |
| PostgreSQL | 1 容器 | StatefulSet + PVC |
| Redis | 1 容器 | StatefulSet + PVC |

> **规则 `ARCH-085`**：交易引擎设计为单实例运行（分布式锁防多实例）。K8s 扩展时使用 StatefulSet + leader election，不做水平扩展（趋势跟踪策略不需要多实例并行）。

---

## 7. 扩展点

### 7.1 新增交易策略

```
1. 在 domain/strategy/ 下创建新策略类，继承 StrategyBase
2. 实现 on_signal() 和 on_tick() 方法
3. 在 DI 容器中注册新策略
4. 在配置文件中指定策略类
```

> **规则 `ARCH-090`**：新增策略不改框架代码（策略基类 + 编排器不变）。新策略只需继承基类并注册（依据 `PRD-161`）。

### 7.2 新增交易标的

```
1. 在配置文件中添加新标的（symbol）
2. OKX 适配器自动支持（OKX API 按 symbol 参数化）
3. 行情管理器自动订阅新标的
4. 策略引擎按标的路由信号
```

> **规则 `ARCH-091`**：新增标的为配置变更，不改代码（依据 `PRD-162`）。

### 7.3 新增交易所

```
1. 在 adapters/ 下创建新交易所适配器，实现 OrderPort + MarketDataPort + AccountPort
2. 在 DI 容器中注册新适配器
3. 在配置中指定交易所
```

> **规则 `ARCH-092`**：新增交易所需实现 3 个端口接口。不修改领域层和用例层（依据 `PRD-163`、`MASTER-010`）。

### 7.4 新增技术指标

```
1. 在 domain/strategy/ 下创建新指标类，实现 IndicatorPort
2. 在信号引擎中注册指标
3. 在策略配置中引用指标
```

> **规则 `ARCH-093`**：新增指标实现接口即可注册（依据 `PRD-164`）。

### 7.5 新增告警渠道

```
1. 在 adapters/ 下创建新通知器，实现 NotificationPort
2. 在 DI 容器中注册
3. 在配置中启用
```

> **规则 `ARCH-094`**：新增告警渠道实现接口即可接入（依据 `PRD-165`）。

---

## 8. 架构决策记录（ADR）

### ADR-001：为什么用六边形架构而不是 MVC？

| 维度 | 六边形 | MVC |
|------|--------|-----|
| 领域隔离 | 领域层零外部依赖 | 业务逻辑散落在 Controller/Model |
| 可测试性 | 端口可 mock，领域层纯单元测试 | 需要 mock 数据库/HTTP |
| 三模式切换 | DI 替换适配器即可 | 需要条件分支散落各处 |
| 扩展性 | 新增交易所 = 新增适配器 | 需要修改多处代码 |

**决策**：采用六边形架构（`MASTER-010`），领域层纯 Python，端口定义抽象边界。

### ADR-002：为什么用事件驱动而不是直接调用？

| 维度 | 事件驱动 | 直接调用 |
|------|---------|---------|
| 解耦 | 组件不互相依赖，只依赖事件 | 组件直接 import 对方 |
| 可扩展 | 新增消费者只需订阅事件 | 需要修改生产者代码 |
| 可测试 | mock 事件即可 | mock 多个组件 |
| 延迟 | 微秒级（内存）/ 毫秒级（Redis） | 纳秒级（函数调用） |

**决策**：行情数据流用事件驱动（解耦+扩展）。订单路径用直接调用（风控必须同步阻塞下单）。

### ADR-003：为什么自研回测引擎而不是用 vectorbt/backtrader？

| 维度 | 自研 | vectorbt/backtrader |
|------|------|---------------------|
| 三模式一致 | 回测与实盘共用 StrategyEngine | 需要适配层转换 |
| 事件驱动 | 与实盘一致的逐 K 线推进 | vectorbt 向量化（不一致） |
| OKX 永续 | 原生支持 tdMode/posSide/fundingRate | 需要大量适配 |
| 开发成本 | 高 | 低 |
| 长期维护 | 完全可控 | 依赖第三方更新 |

**决策**：自研事件驱动回测引擎（依据决策 D5），保证回测-模拟-实盘三模式逻辑一致性。

### ADR-004：为什么单事件循环而不是多线程/多进程？

| 维度 | 单事件循环 | 多线程 | 多进程 |
|------|-----------|--------|--------|
| 状态一致性 | 单线程无竞态 | 需要锁 | 需要 IPC |
| IO 并发 | asyncio 高效 | GIL 限制 | 进程开销大 |
| CPU 密集 | to_thread 卸载 | GIL 限制 | 天然并行 |
| 调试 | 单线程栈跟踪清晰 | 线程调试复杂 | 进程调试复杂 |

**决策**：单事件循环 + `asyncio.to_thread()` 卸载 CPU 密集任务（依据 `TDS-007`、`TDS-011`）。

---

## 9. 架构合规检查

### 9.1 自动化检查

| 检查项 | 工具 | 规则 ID |
|--------|------|---------|
| 领域层零外部依赖 | `import-linter` + `mypy --strict` | `ARCH-100` |
| 依赖方向正确 | `import-linter` contracts | `ARCH-101` |
| 无循环依赖 | `import-linter` | `ARCH-102` |
| 端口接口无技术 import | `ast` 静态分析 / code review | `ARCH-103` |
| DI 容器是唯一注入点 | code review | `ARCH-104` |

> **规则 `ARCH-105`**：CI 流水线必须包含上述 5 项架构合规检查。任一失败不得合并（依据 `AI-105`、`AI-101`）。

### 9.2 import-linter 配置示例

```ini
[importlinter]
root_package = xpr

[importlinter:contract:domain-isolation]
name = Domain layer has no external dependencies
type = forbidden
source_modules = xpr.domain
forbidden_modules =
    xpr.adapters
    xpr.infrastructure
    xpr.use_cases
    xpr.entry
    xpr.ports
    aiohttp
    redis
    sqlalchemy
    pydantic

[importlinter:contract:usecase-deps]
name = Use cases depend only on domain and ports
type = forbidden
source_modules = xpr.use_cases
forbidden_modules =
    xpr.adapters
    xpr.infrastructure
    xpr.entry

[importlinter:contract:adapter-deps]
name = Adapters depend only on domain, ports and infrastructure
type = forbidden
source_modules = xpr.adapters
forbidden_modules =
    xpr.use_cases
    xpr.entry

[importlinter:contract:port-purity]
name = Ports have no technical dependencies
type = forbidden
source_modules = xpr.ports
forbidden_modules =
    xpr.adapters
    xpr.infrastructure
    xpr.use_cases
    xpr.entry
    aiohttp
    redis
    sqlalchemy
    pydantic
```

---

*本文件定义系统架构的"骨架"。产品需求见 `01_PROJECT_REQUIREMENTS.md`，技术方案见 `02_TECHNICAL_DESIGN.md`，编码规范见 `04_CODING_STANDARD.md`，目录规范见 `05_DIRECTORY_STANDARD.md`。*
