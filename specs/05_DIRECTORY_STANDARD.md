# 05_DIRECTORY_STANDARD — 目录规范

> **本文件定义 XPR 量化交易平台的目录结构与文件组织规范——顶层目录、分层目录、文件命名、包结构、测试组织、配置文件、资源文件位置。**
>
> 本文件将 `ARCH-030`~`ARCH-031` 的目录结构定义扩展为完整的目录规范，确保所有模块有明确的归属位置。
>
> 前置文件：`XPR_MASTER_SPEC.md`、`00_AI_DEVELOPMENT_SPEC.md`、`03_SYSTEM_ARCHITECTURE.md`、`04_CODING_STANDARD.md`

---

## 文档元信息

| 项目 | 值 |
|------|-----|
| 文件 ID | `DIR-000` |
| 版本 | 1.0.0 |
| 状态 | ACTIVE |
| 最后更新 | 2026-07-21 |

---

## 1. 顶层目录结构

> 依据 `ARCH-030`。本节定义项目根目录的完整结构。

### 1.1 项目根目录

```
project_root/
├── xpr/                        # Python 包根（源代码）
│   ├── domain/                 # 领域层
│   ├── use_cases/              # 用例层
│   ├── adapters/               # 适配器层
│   ├── infrastructure/         # 基础设施层
│   ├── ports/                  # 端口接口定义
│   └── entry/                  # 入口层
├── tests/                      # 测试代码（项目根，不打包）
│   ├── unit/                   # 单元测试
│   ├── integration/            # 集成测试
│   └── fund_safety/            # 资金安全测试
├── specs/                      # 规范文档（本文件所在目录）
│   ├── XPR_MASTER_SPEC.md
│   ├── 00_AI_DEVELOPMENT_SPEC.md
│   └── 01-17_*.md
├── deploy/                     # 部署配置
│   ├── docker/
│   │   ├── Dockerfile
│   │   └── docker-compose.dev.yml
│   ├── config/                 # 多环境配置
│   └── scripts/
├── alembic/                    # 数据库迁移脚本
├── docs/                       # 设计文档
├── .github/workflows/          # CI/CD 流水线
├── pyproject.toml              # 项目配置
├── alembic.ini                 # 迁移配置
├── .env.example                # 环境变量示例
├── .gitignore
├── .pre-commit-config.yaml     # pre-commit 钩子
├── Makefile                    # 常用命令快捷方式
└── README.md
```

> **P0-002 修正**：`tests/` 目录位于项目根（不在 `xpr/` 包内），避免 `pip install xpr` 包含测试代码。`pyproject.toml` 中 `testpaths = ["tests"]`。

> **规则 `DIR-010`**：顶层目录必须符合上述结构。新增顶层目录需经架构审查批准（依据 `ARCH-030`）。

> **规则 `DIR-011`**：`specs/` 目录存放所有规范文档（`.md` 文件），不存放代码。规范文档命名格式：`{编号}_{名称}.md`（如 `04_CODING_STANDARD.md`）。

> **规则 `DIR-012`**：`deploy/` 目录存放部署相关配置（Dockerfile、compose 文件、启动脚本），不混入源代码目录。

> **规则 `DIR-013`**：源代码必须在 `xpr/` 包目录下，不散落在项目根目录。项目根目录只放配置文件和文档。

---

## 2. 分层目录结构

> 依据 `ARCH-060`~`ARCH-067` 依赖矩阵和 `ARCH-030` 模块目录定义。

### 2.1 领域层 `domain/`

```
xpr/domain/
├── __init__.py
├── order/                      # 订单上下文（ARCH-020）
│   ├── __init__.py
│   ├── entities.py             # Order, Fill 实体
│   ├── value_objects.py        # OrderRequest（含永续字段 P0-006）, OrderId, OrderSide, OrderType
│   ├── state_machine.py        # 订单状态机
│   ├── events.py               # OrderSubmitted, OrderFilled 事件
│   └── exceptions.py           # OrderError 及子类
├── risk/                       # 风控上下文（ARCH-021）
│   ├── __init__.py
│   ├── rules.py                # 12 道检查规则（纯逻辑）
│   ├── circuit_breaker.py      # 熔断状态机
│   ├── events.py               # RiskTriggered, CircuitBroken 事件
│   └── exceptions.py           # RiskError 及子类
├── strategy/                   # 策略上下文（ARCH-022）
│   ├── __init__.py
│   ├── base.py                 # StrategyBase（含 on_market_event P0-008）
│   ├── signal.py               # Signal 值对象
│   ├── state.py                # 策略状态机
│   ├── sizing.py               # 仓位 sizing 规则
│   └── exceptions.py           # StrategyError 及子类
├── market/                     # 行情上下文（ARCH-023）
│   ├── __init__.py
│   ├── candle.py               # Candle 值对象
│   ├── tick.py                 # Tick 值对象
│   ├── orderbook.py            # OrderBook 值对象
│   ├── events.py               # MarketEvent 统一抽象（P0-008）
│   └── exceptions.py           # MarketDataError 及子类
├── account/                    # 账户上下文（ARCH-024）
│   ├── __init__.py
│   ├── balance.py              # Balance 实体
│   ├── position.py             # Position, PositionSide（P0-007 精确映射 OKX）
│   └── exceptions.py           # AccountError 及子类
├── fund_safety/                # 资金安全上下文（P1-3）
│   ├── __init__.py
│   ├── safety_context.py       # FundSafetyContext
│   ├── safety_checks.py        # SafetyCheckRule (ABC)
│   └── exceptions.py           # FundSafetyError 及子类
└── shared/                     # 共享内核
    ├── __init__.py
    ├── types.py                # 共享类型（Symbol, Timestamp, Price, Quantity 等）
    ├── events.py               # DomainEvent 基类（UUID 自动生成 P0-004）
    ├── result.py               # Result 类型（TypeAlias P0-003）
    ├── environment.py          # RuntimeMode 枚举（P1-2）
    └── constants.py            # 领域层常量
```

> **规则 `DIR-020`**：领域层按限界上下文划分子包（`order/`、`risk/`、`strategy/`、`market/`、`account/`、`fund_safety/`、`shared/`），对应 `ARCH-020`~`ARCH-024` 及 P1-3 资金安全上下文。每个上下文一个子目录。

> **规则 `DIR-021`**：领域层每个上下文子包必须包含 `__init__.py`、`entities.py`（或 `value_objects.py`）、`events.py`、`exceptions.py`。无实体的上下文（如 `market/`）可省略 `entities.py`。

> **规则 `DIR-022`**：领域层目录下**禁止**出现 `__init__.py` 之外的任何基础设施代码。禁止 `database.py`、`redis_client.py`、`api_client.py` 等文件（依据 `ARCH-011`、`ARCH-060`）。

### 2.2 用例层 `use_cases/`

```
xpr/use_cases/
├── __init__.py
├── strategy/                   # 策略编排
│   ├── __init__.py
│   └── orchestrate.py          # 信号 → 策略 → 风控 → 订单
├── risk/                       # 风控编排
│   ├── __init__.py
│   └── check_order.py          # 12 道检查编排
├── order/                      # 订单编排
│   ├── __init__.py
│   ├── place_order.py          # 下单用例
│   ├── cancel_order.py         # 撤单用例
│   └── reconcile.py            # 对账用例
└── market/                     # 行情编排
    ├── __init__.py
    ├── process_candle.py       # K 线处理用例
    └── replay.py               # 历史回放用例
```

> **规则 `DIR-023`**：用例层按业务场景组织，每个用例一个文件（如 `place_order.py`、`cancel_order.py`）。用例文件名用动词短语（snake_case）。

> **规则 `DIR-024`**：用例层只依赖 `domain/` 和 `ports/`，禁止 import `adapters/` 或 `infrastructure/`（依据 `ARCH-061`、`CODE-053`）。

### 2.3 适配器层 `adapters/`

```
xpr/adapters/
├── __init__.py
├── okx/                        # OKX 适配器
│   ├── __init__.py
│   ├── rest_client.py          # OKX REST 客户端（OrderPort 实现）
│   ├── ws_client.py            # OKX WebSocket 客户端（MarketDataPort 实现）
│   ├── signer.py               # OKX 签名器
│   ├── dto.py                  # OKX DTO ↔ 领域模型映射
│   └── exceptions.py           # OKXAPIError 及子类
├── database/                   # 数据库适配器
│   ├── __init__.py
│   ├── repositories/           # Repository 实现（各上下文）
│   │   ├── __init__.py
│   │   ├── order_repository.py
│   │   ├── candle_repository.py
│   │   └── signal_repository.py
│   ├── models.py               # SQLAlchemy ORM 模型
│   └── mappers.py              # ORM ↔ 领域模型映射
├── redis/                      # Redis 适配器
│   ├── __init__.py
│   ├── cache.py                # 缓存实现
│   └── pubsub.py               # Pub/Sub 实现
└── backtest/                   # 回测适配器
    ├── __init__.py
    ├── sim_market.py           # 模拟行情源（MarketDataPort 实现）
    ├── sim_matching.py         # 模拟撮合器（OrderPort 实现）
    └── sim_position.py         # 模拟仓位追踪
```

> **规则 `DIR-025`**：适配器层按外部技术分组（`okx/`、`database/`、`redis/`、`backtest/`）。每个适配器实现对应的端口接口。

> **规则 `DIR-026`**：适配器层可依赖 `domain/`、`ports/`、`infrastructure/`，禁止依赖 `use_cases/` 或 `entry/`（依据 `ARCH-062`、`CODE-053`）。

### 2.4 基础设施层 `infrastructure/`

```
xpr/infrastructure/
├── __init__.py
├── db/                         # 数据库基础设施
│   ├── __init__.py
│   ├── engine.py               # SQLAlchemy AsyncEngine
│   ├── session.py              # AsyncSession 工厂
│   └── pool.py                 # 连接池
├── redis/                      # Redis 基础设施
│   ├── __init__.py
│   └── client.py               # redis.asyncio 客户端
├── http/                       # HTTP 基础设施
│   ├── __init__.py
│   └── client.py               # aiohttp ClientSession
├── config/                     # 配置基础设施
│   ├── __init__.py
│   ├── loader.py               # ConfigLoader
│   ├── schema.py               # Pydantic 配置 Schema
│   └── secrets.py              # SecretProvider
├── logging/                    # 日志基础设施
│   ├── __init__.py
│   ├── configurator.py         # LoggingConfigurator
│   ├── formatter.py            # JSON formatter
│   └── context.py              # log_context（trace_id 注入）
└── di/                         # 依赖注入容器
    ├── __init__.py
    └── container.py            # DI 容器
```

> **规则 `DIR-027`**：基础设施层按技术组件分组（`db/`、`redis/`、`http/`、`config/`、`logging/`、`di/`）。只提供技术实现，不含业务逻辑（依据 `ARCH-063`）。

> **规则 `DIR-028`**：`infrastructure/di/container.py` 是 DI 容器的唯一实现位置。运行模式 → 具体实现的映射只在此文件定义（依据 `ARCH-065`~`ARCH-066`）。

### 2.5 端口接口层 `ports/`

```
xpr/ports/
├── __init__.py
├── order_port.py               # 订单端口（ARCH-040）
├── market_data_port.py         # 行情数据端口（ARCH-043）
├── account_port.py             # 账户端口（ARCH-045）
├── risk_port.py                # 风控端口（ARCH-047）
├── repository_port.py          # 仓储端口（ARCH-048）
└── notification_port.py        # 通知端口（ARCH-051）
```

> **规则 `DIR-029`**：`ports/` 目录中每个端口接口一个文件，文件名 = 端口名（snake_case）。端口接口是系统唯一的抽象边界（依据 `ARCH-031`）。

> **规则 `DIR-030`**：端口接口文件只包含 ABC 抽象类定义和领域类型 import。禁止 import 适配器/基础设施/第三方技术库（依据 `ARCH-053`、`ARCH-060`、`CODE-026`）。

### 2.6 入口层 `entry/`

```
xpr/entry/
├── __init__.py
├── bootstrap.py                # 系统启动器
├── dashboard/                  # FastAPI Dashboard
│   ├── __init__.py
│   ├── app.py                  # FastAPI 应用
│   ├── routes/                 # API 路由
│   │   ├── __init__.py
│   │   ├── orders.py
│   │   ├── positions.py
│   │   ├── risk.py
│   │   └── monitoring.py
│   ├── ws.py                   # WebSocket 推送
│   └── schemas/                # API 请求/响应 Schema
│       ├── __init__.py
│       └── ...
├── cli/                        # CLI 管理工具
│   ├── __init__.py
│   ├── start.py                # 启动命令
│   ├── stop.py                 # 停止命令
│   └── emergency.py            # 紧急停止命令
└── backtest/                   # 回测入口
    ├── __init__.py
    └── runner.py               # 回测运行器
```

> **规则 `DIR-031`**：入口层按入口类型分组（`dashboard/`、`cli/`、`backtest/`）。`bootstrap.py` 是系统唯一启动入口。

> **规则 `DIR-032`**：入口层是唯一可以 import DI 容器并注入具体实现的层（依据 `ARCH-064`）。

---

## 3. 文件命名约定

### 3.1 Python 文件

| 文件类型 | 命名风格 | 示例 | 规则 ID |
|---------|---------|------|---------|
| 模块文件 | snake_case | `order_engine.py` | `DIR-040` |
| 测试文件 | `test_{模块名}.py` | `test_order_engine.py` | `DIR-041` |
| `__init__.py` | 固定名 | `__init__.py` | `DIR-042` |
| conftest | 固定名 | `conftest.py` | `DIR-043` |

> **规则 `DIR-044`**：Python 文件名用 snake_case，全小写，单词间下划线。禁止 PascalCase 文件名（如 `OrderEngine.py`）。

> **规则 `DIR-045`**：文件名应反映内容，避免缩写。`order_engine.py` 而非 `oe.py`。单字母文件名禁止（`x.py`、`a.py`）。

### 3.2 配置文件

| 文件 | 位置 | 规则 ID |
|------|------|---------|
| `pyproject.toml` | 项目根 | `DIR-046` |
| `alembic.ini` | 项目根 | `DIR-047` |
| `.env.example` | 项目根 | `DIR-048` |
| `docker-compose.yml` | `deploy/docker/` | `DIR-049` |
| `Dockerfile` | `deploy/docker/` | `DIR-050` |
| 环境配置 `*.yaml` | `deploy/config/` | `DIR-051` |

> **规则 `DIR-052`**：`.env` 文件（含真实密钥）必须在 `.gitignore` 中，禁止提交到版本库。只提交 `.env.example`（依据 `PRD-154`、`SEC-` 规范）。

---

## 4. 包结构与 `__init__.py`

### 4.1 `__init__.py` 约定

> **规则 `DIR-060`**：每个 Python 包目录必须有 `__init__.py` 文件（包括 Python 3.3+ 的命名空间包场景，本项目用显式 `__init__.py` 确保工具兼容性）。

> **规则 `DIR-061`**：`__init__.py` 可为空，或包含 `__all__` 显式声明公共 API。禁止在 `__init__.py` 中写业务逻辑。

```python
# domain/order/__init__.py
"""订单上下文包。"""

from xpr.domain.order.entities import Order, Fill
from xpr.domain.order.value_objects import OrderId, OrderSide, OrderType

__all__ = ["Order", "Fill", "OrderId", "OrderSide", "OrderType"]
```

> **规则 `DIR-062`**：`__init__.py` 的 import 必须遵守分层依赖规则。领域层的 `__init__.py` 只能 import 本包内的模块（依据 `ARCH-060`）。

### 4.2 包层级

> **规则 `DIR-063`**：包层级不超过 4 层（如 `xpr.adapters.okx.rest_client`）。超过 4 层说明职责划分过细，需重构。

---

## 5. 测试目录组织

> 依据 `ARCH-030` 测试目录定义、`CODE-120`~`CODE-126`。

```
tests/                           # 项目根目录（不在 xpr/ 包内，P0-002）
├── __init__.py
├── conftest.py                 # 全局 fixture
├── unit/                       # 单元测试（领域层）
│   ├── __init__.py
│   ├── conftest.py             # 单元测试 fixture
│   ├── domain/
│   │   ├── __init__.py
│   │   ├── shared/
│   │   │   ├── __init__.py
│   │   │   ├── test_types.py
│   │   │   ├── test_events.py
│   │   │   ├── test_result.py
│   │   │   └── test_environment.py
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
│   │   │   ├── test_candle.py
│   │   │   └── test_market_events.py
│   │   ├── account/
│   │   │   ├── __init__.py
│   │   │   └── test_position.py
│   │   └── fund_safety/
│   │       ├── __init__.py
│   │       └── test_safety_context.py
│   └── infrastructure/
│       ├── __init__.py
│       └── di/
│           ├── __init__.py
│           └── test_container.py
├── integration/                # 集成测试（适配器层）
│   ├── __init__.py
│   ├── conftest.py             # 集成测试 fixture（OKX demo、测试 DB）
│   └── adapters/
│       ├── test_okx_rest_client.py
│       ├── test_okx_ws_client.py
│       ├── test_order_repository.py
│       └── test_redis_cache.py
└── fund_safety/                # 资金安全测试（依据 PRD-190~199）
    ├── __init__.py
    ├── conftest.py
    ├── test_order_safety.py     # 下单/撤单安全
    ├── test_position_safety.py  # 仓位计算安全
    ├── test_reconcile.py        # 对账一致性
    └── test_circuit_breaker.py  # 熔断/紧急停止
```

> **规则 `DIR-070`**：测试目录镜像源码结构：`tests/unit/domain/order/test_entities.py` 对应 `xpr/domain/order/entities.py`。

> **规则 `DIR-071`**：测试分三类目录：`unit/`（单元测试，纯逻辑）、`integration/`（集成测试，需外部服务）、`fund_safety/`（资金安全测试）。资金安全测试用 `@pytest.mark.fund_safety` 标记（依据 `CODE-134`）。

> **规则 `DIR-072`**：每个测试目录有独立的 `conftest.py`，定义该层级的 fixture。全局 fixture 在 `tests/conftest.py`。

> **规则 `DIR-073`**：测试文件名 = `test_{被测模块名}.py`。一个源文件对应一个测试文件（依据 `DIR-041`）。

---

## 6. 配置与资源文件

### 6.1 配置文件位置

```
deploy/
├── docker/
│   ├── Dockerfile              # 多阶段构建（依据 TDS-163）
│   ├── docker-compose.yml      # 开发环境
│   ├── docker-compose.prod.yml # 生产环境
│   └── docker-compose.test.yml # 测试环境
├── config/
│   ├── default.yaml            # 默认配置
│   ├── dev.yaml                # 开发环境
│   ├── test.yaml               # 测试环境
│   ├── paper.yaml              # 模拟盘
│   └── live.yaml               # 实盘
└── scripts/
    ├── start.sh                # 启动脚本
    ├── stop.sh                 # 停止脚本
    └── healthcheck.sh          # 健康检查（依据 TDS-164）
```

> **规则 `DIR-080`**：环境配置文件（`*.yaml`）放在 `deploy/config/`，按环境命名：`default.yaml`、`dev.yaml`、`test.yaml`、`paper.yaml`、`live.yaml`。

> **规则 `DIR-081`**：Docker 相关文件放在 `deploy/docker/`。Docker Compose 文件按环境区分：`docker-compose.yml`（开发）、`docker-compose.prod.yml`（生产）、`docker-compose.test.yml`（测试）。

> **规则 `DIR-082`**：脚本文件（`.sh`）放在 `deploy/scripts/`。脚本必须设置 `set -euo pipefail`（bash 严格模式）。

### 6.2 数据库迁移

```
alembic/
├── env.py                      # Alembic 环境配置
├── script.py.mako              # 迁移脚本模板
└── versions/                   # 迁移版本
    ├── 001_create_initial_schema.py
    ├── 002_add_candle_partition.py
    └── ...
```

> **规则 `DIR-083`**：数据库迁移脚本放在项目根的 `alembic/versions/` 目录（依据 `TDS-037`）。迁移脚本编号用 3 位序号前缀：`001_`、`002_`。

### 6.3 日志与数据卷

```
（运行时生成，不提交版本库）
logs/                           # 日志文件（依据 ARCH-083）
├── xpr-trader.log
├── xpr-dashboard.log
└── archive/                    # 轮转归档
data/                           # 本地数据（开发环境）
└── postgres/                   # PostgreSQL 数据卷
```

> **规则 `DIR-084`**：`logs/` 和 `data/` 目录在 `.gitignore` 中，不提交版本库。生产环境使用 Docker Volume（依据 `ARCH-082`）。

---

## 7. 禁止模式

> **规则 `DIR-090`**：禁止以下目录结构反模式：

| 反模式 | 说明 | 正确做法 |
|--------|------|---------|
| 循环依赖目录 | A 包 import B 包，B 包 import A 包 | 提取共享模块到 `shared/` |
| 上帝包 | 一个包包含所有功能 | 按限界上下文拆分（`ARCH-020`~`ARCH-024`） |
| 跨层目录引用 | 领域层目录下出现 `api/` 子目录 | 严格分层（`ARCH-060`~`ARCH-067`） |
| 工具类泛滥 | `utils/` 目录下大量杂乱文件 | 按职责归类到具体包 |
| 测试与源码混放 | `src/` 下直接放 `test_*.py` | 测试统一在 `tests/`（`DIR-070`） |
| 配置散落 | `.yaml` 文件散落在各处 | 统一到 `deploy/config/`（`DIR-080`） |

> **规则 `DIR-091`**：禁止创建 `utils/`、`helpers/`、`common/` 等无明确职责的目录。共享代码放 `domain/shared/`（领域层）或 `infrastructure/`（技术层），按职责归类。

> **规则 `DIR-092`**：禁止在包目录下放置非 Python 文件（图片、文档、数据文件等），除非是包资源（用 `package_data` 声明）。资源文件放 `deploy/` 或 `specs/`。

---

## 8. 合规检查清单

> Architecture Review（`AI-101`）对照本文件检查：

| 检查项 | 规则 ID |
|--------|---------|
| 顶层目录符合规范 | `DIR-010`~`DIR-013` |
| 分层目录正确 | `DIR-020`~`DIR-032` |
| 文件命名规范 | `DIR-040`~`DIR-052` |
| `__init__.py` 规范 | `DIR-060`~`DIR-063` |
| 测试目录组织 | `DIR-070`~`DIR-073` |
| 配置文件位置 | `DIR-080`~`DIR-084` |
| 无禁止模式 | `DIR-090`~`DIR-092` |

---

*本文件定义"文件放哪里"。编码规范见 `04_CODING_STANDARD.md`，数据库规范见 `06_DATABASE_STANDARD.md`，API 规范见 `07_API_STANDARD.md`。*
