# 06_DATABASE_STANDARD — 数据库规范

> **本文件定义 XPR 量化交易平台的数据库规范——PostgreSQL 命名约定、SQLAlchemy 2.0 async 模型、分区表设计、索引规范、Alembic 迁移、Redis 使用、事务规范、数据安全。**
>
> 本文件将 `MASTER-033`~`MASTER-035`、`TDS-016`~`TDS-028`、`TDS-171`~`TDS-182` 的数据库相关设计落地为可执行规范。
>
> 前置文件：`XPR_MASTER_SPEC.md`、`00_AI_DEVELOPMENT_SPEC.md`、`02_TECHNICAL_DESIGN.md`、`03_SYSTEM_ARCHITECTURE.md`、`05_DIRECTORY_STANDARD.md`

---

## 文档元信息

| 项目 | 值 |
|------|-----|
| 文件 ID | `DB-000` |
| 版本 | 1.0.0 |
| 状态 | ACTIVE |
| 最后更新 | 2026-07-21 |

---

## 1. 数据库总览

### 1.1 存储组件

| 组件 | 技术 | 用途 | 规则 ID |
|------|------|------|---------|
| 主数据库 | PostgreSQL 15+（依据 `MASTER-034`） | K 线、订单、信号、仓位、配置持久化 | `DB-010` |
| 缓存/队列 | Redis 7+（依据 `MASTER-035`） | 行情缓存、任务队列、分布式锁、Pub/Sub | `DB-011` |
| ORM | SQLAlchemy 2.0+ async（依据 `MASTER-033`） | 领域模型 ↔ 关系映射 | `DB-012` |
| 迁移工具 | Alembic（依据 `TDS-037`） | Schema 版本管理 | `DB-013` |

### 1.2 数据分类与存储位置

| 数据类型 | 存储 | 理由 | 规则 ID |
|---------|------|------|---------|
| K 线历史 | PostgreSQL 分区表 | 时序查询、分区裁剪（依据 `TDS-020`、决策 D3） | `DB-014` |
| 订单记录 | PostgreSQL 普通表 | 事务一致性、关联查询 | `DB-015` |
| 信号记录 | PostgreSQL 普通表 | 审计追溯 | `DB-016` |
| 仓位快照 | PostgreSQL + Redis | PG 持久化，Redis 实时缓存 | `DB-017` |
| 最新行情 | Redis | 低延迟读取（< 1ms，依据 `TDS-025`） | `DB-018` |
| 深度快照 | Redis Sorted Set | 时序快照、TTL 过期（依据 `TDS-026`、`TDS-176`） | `DB-019` |

---

## 2. 命名约定

### 2.1 表命名

| 规则 | 要求 | 规则 ID |
|------|------|---------|
| 表名 | snake_case，复数 | `DB-020` |
| 限界上下文前缀 | 表名按上下文分组前缀（可选） | `DB-021` |
| 关联表 | `{表A}_{表B}`，按字母序 | `DB-022` |
| 分区表 | 主表名 + `_YYYYMM` 后缀（K 线按月分区） | `DB-023` |

示例：

```
orders              # 订单表
order_fills         # 订单成交关联表
signals             # 信号表
positions           # 仓位表
candles_15m         # 15 分钟 K 线主表（分区父表）
candles_15m_202601  # 2026 年 1 月分区
candles_15m_202602  # 2026 年 2 月分区
```

> **规则 `DB-024`**：表名禁止使用数据库保留字（`order`、`user`、`group` 等）。`order` 用 `orders`，`user` 用 `users`。

### 2.2 列命名

| 规则 | 要求 | 规则 ID |
|------|------|---------|
| 列名 | snake_case | `DB-025` |
| 主键 | `id`（UUID 或 BIGSERIAL） | `DB-026` |
| 外键 | `{引用表单数}_id`（如 `order_id`） | `DB-027` |
| 时间戳 | `_at` 后缀（`created_at`、`updated_at`、`filled_at`） | `DB-028` |
| 布尔列 | `is_`/`has_` 前缀（`is_active`、`has_filled`） | `DB-029` |
| 金额 | `_amount` 后缀或明确单位（`size`、`fee_amount`） | `DB-030` |

### 2.3 索引命名

| 规则 | 要求 | 规则 ID |
|------|------|---------|
| 普通索引 | `idx_{表名}_{列名}` | `DB-031` |
| 唯一索引 | `udx_{表名}_{列名}` | `DB-032` |
| 复合索引 | `idx_{表名}_{列A}_{列B}` | `DB-033` |
| BRIN 索引 | `brin_{表名}_{列名}` | `DB-034` |
| 外键索引 | `fkx_{表名}_{列名}` | `DB-035` |

### 2.4 约束命名

| 规则 | 要求 | 规则 ID |
|------|------|---------|
| 主键约束 | `pk_{表名}` | `DB-036` |
| 外键约束 | `fk_{表名}_{引用表}` | `DB-037` |
| 唯一约束 | `uq_{表名}_{列名}` | `DB-038` |
| 检查约束 | `ck_{表名}_{约束描述}` | `DB-039` |

---

## 3. 表设计规范

### 3.1 通用列约定

> **规则 `DB-040`**：每张业务表必须包含以下标准列：

| 列名 | 类型 | 说明 |
|------|------|------|
| `id` | UUID (PK) | 主键，应用层生成 |
| `created_at` | TIMESTAMPTZ | 创建时间，默认 `now()` |
| `updated_at` | TIMESTAMPTZ | 更新时间，触发器自动更新 |

> **规则 `DB-041`**：所有时间戳列使用 `TIMESTAMPTZ`（带时区），禁止 `TIMESTAMP`（无时区）。应用层统一用 UTC。

> **规则 `DB-042`**：主键使用 UUID（`gen_random_uuid()`），不用自增整数。理由：分布式安全、可应用层预生成、无顺序泄露。

### 3.2 K 线表设计（分区表）

> 依据 `TDS-020`、决策 D3。K 线按月分区。

```sql
-- K 线主表（分区父表）
CREATE TABLE candles_15m (
    id            UUID        DEFAULT gen_random_uuid(),
    symbol        VARCHAR(32) NOT NULL,
    interval      VARCHAR(8)  NOT NULL,
    open_time     TIMESTAMPTZ NOT NULL,
    close_time    TIMESTAMPTZ NOT NULL,
    open_price    NUMERIC(20,8) NOT NULL,
    high_price    NUMERIC(20,8) NOT NULL,
    low_price     NUMERIC(20,8) NOT NULL,
    close_price   NUMERIC(20,8) NOT NULL,
    volume        NUMERIC(20,8) NOT NULL,
    volume_quote  NUMERIC(20,8) NOT NULL,
    confirm       BOOLEAN     NOT NULL DEFAULT false,
    created_at    TIMESTAMPTZ DEFAULT now(),
    CONSTRAINT pk_candles_15m PRIMARY KEY (id, open_time)
) PARTITION BY RANGE (open_time);

-- 月分区示例
CREATE TABLE candles_15m_202601 PARTITION OF candles_15m
    FOR VALUES FROM ('2026-01-01') TO ('2026-02-01');
```

| 规则 | 要求 | 规则 ID |
|------|------|---------|
| 分区策略 | K 线按 `open_time` 月度 RANGE 分区 | `DB-043` |
| 分区键 | `open_time` 必须包含在主键中 | `DB-044` |
| 分区创建 | 提前创建未来 3 个月的分区（定时任务） | `DB-045` |
| 分区裁剪 | 查询必须包含 `open_time` 范围条件，触发分区裁剪 | `DB-046` |

> **规则 `DB-047`**：`confirm` 字段标记 K 线是否已闭合。信号引擎只使用 `confirm = true` 的 K 线（依据 `PRD-057`、`TDS-104`）。

> **规则 `DB-048`**：K 线表不使用 ORM 查询热点路径（行情写入用批量 SQL），仅历史查询用 ORM（依据 `TDS-051`）。

### 3.3 订单表设计

```sql
CREATE TABLE orders (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    exchange_order_id  VARCHAR(64),  -- OKX 返回的订单 ID
    symbol          VARCHAR(32) NOT NULL,
    side            VARCHAR(8)  NOT NULL,  -- buy / sell
    order_type      VARCHAR(16) NOT NULL,  -- limit / market
    size            NUMERIC(20,8) NOT NULL,
    price           NUMERIC(20,8),         -- 限价单价格，市价单 NULL
    filled_size     NUMERIC(20,8) NOT NULL DEFAULT 0,
    avg_fill_price  NUMERIC(20,8),
    status          VARCHAR(20) NOT NULL,  -- pending / submitted / partial_fill / filled / cancelled / rejected
    reduce_only     BOOLEAN     NOT NULL DEFAULT false,
    leverage        INTEGER,
    fee             NUMERIC(20,8) NOT NULL DEFAULT 0,
    error_code      VARCHAR(32),
    error_message   TEXT,
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    updated_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    submitted_at    TIMESTAMPTZ,
    filled_at       TIMESTAMPTZ,
    cancelled_at    TIMESTAMPTZ,
    CONSTRAINT ck_orders_side CHECK (side IN ('buy', 'sell')),
    CONSTRAINT ck_orders_status CHECK (status IN (
        'pending', 'submitted', 'partial_fill', 'filled', 'cancelled', 'rejected'
    ))
);
```

> **规则 `DB-049`**：订单表的状态列必须用 CHECK 约束限定合法值，与订单状态机一致（依据 `TDS-081`）。

> **规则 `DB-050`**：金额/价格列使用 `NUMERIC(20,8)`，不用 `FLOAT`/`DOUBLE`（浮点精度问题会导致资金计算错误）。

### 3.4 信号表设计

```sql
CREATE TABLE signals (
    id              UUID        PRIMARY KEY DEFAULT gen_random_uuid(),
    symbol          VARCHAR(32) NOT NULL,
    direction       VARCHAR(8)  NOT NULL,  -- long / short / neutral
    strength        NUMERIC(5,4) NOT NULL, -- 0.0000 ~ 1.0000
    interval_1h     VARCHAR(8)  NOT NULL,  -- 1H 周期信号
    interval_15m    VARCHAR(8)  NOT NULL,  -- 15m 周期信号
    indicators      JSONB       NOT NULL,  -- 指标快照
    candle_time     TIMESTAMPTZ NOT NULL,  -- 触发 K 线时间
    created_at      TIMESTAMPTZ NOT NULL DEFAULT now(),
    CONSTRAINT ck_signals_direction CHECK (direction IN ('long', 'short', 'neutral'))
);
```

> **规则 `DB-051`**：信号表用 `JSONB` 存储指标快照（依据 `TDS-023`），支持灵活的指标组合查询。

---

## 4. 索引规范

> 依据 `TDS-171`~`TDS-174`。

### 4.1 索引类型选择

| 场景 | 索引类型 | 理由 | 规则 ID |
|------|---------|------|---------|
| K 线时间范围查询 | BRIN | 时序数据，BRIN 索引体积小、性能优（依据 `TDS-021`） | `DB-060` |
| 订单状态查询 | B-tree | 等值/范围查询 | `DB-061` |
| 订单 ID 查询 | 主键索引（B-tree） | 主键自带 | `DB-062` |
| JSONB 字段查询 | GIN | JSONB 键值查询 | `DB-063` |
| 唯一约束 | 唯一索引 | 数据完整性 | `DB-064` |

### 4.2 必需索引

```sql
-- K 线：按 symbol + open_time 查询（分区裁剪 + 符号过滤）
CREATE INDEX brin_candles_15m_open_time ON candles_15m
    USING BRIN (open_time) WITH (pages_per_range = 32);
CREATE INDEX idx_candles_15m_symbol_time ON candles_15m (symbol, open_time);

-- 订单：按状态查询未完成订单
CREATE INDEX idx_orders_status ON orders (status);
CREATE INDEX idx_orders_symbol_time ON orders (symbol, created_at);
CREATE INDEX udx_orders_exchange_order_id ON orders (exchange_order_id)
    WHERE exchange_order_id IS NOT NULL;

-- 信号：按时间范围查询
CREATE INDEX idx_signals_candle_time ON signals (candle_time);
CREATE INDEX idx_signals_symbol_direction ON signals (symbol, direction);
```

> **规则 `DB-065`**：K 线表必须有 `(symbol, open_time)` 复合索引 + `open_time` 的 BRIN 索引（依据 `TDS-172`）。

> **规则 `DB-066`**：所有外键列必须有索引（`fkx_` 前缀），避免关联查询全表扫描。

> **规则 `DB-067`**：禁止创建冗余索引。如已有 `(symbol, open_time)` 复合索引，不再单独创建 `(symbol)` 索引。

> **规则 `DB-068`**：索引变更必须通过 Alembic 迁移脚本，不在应用代码中 `CREATE INDEX`（依据 `DB-013`）。

---

## 5. SQLAlchemy 2.0 async 模型规范

> 依据 `MASTER-033`、`TDS-016`~`TDS-019`。

### 5.1 模型定义

> **规则 `DB-070`**：ORM 模型定义在 `adapters/database/models.py`（依据 `DIR-025`）。ORM 模型是适配器层的持久化表示，不等于领域实体。

```python
# adapters/database/models.py
"""SQLAlchemy ORM 模型定义。

依据 MASTER-033 使用 SQLAlchemy 2.0 async 风格。
ORM 模型 ↔ 领域实体的映射在 mappers.py 中定义（依据 DIR-025）。
"""

from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import String, Numeric, Boolean, DateTime, func
from sqlalchemy.dialects.postgresql import UUID as PGUUID
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    """ORM 基类。"""


class OrderModel(Base):
    """订单 ORM 模型。"""

    __tablename__ = "orders"

    id: Mapped[UUID] = mapped_column(PGUUID, primary_key=True, default=uuid4)
    exchange_order_id: Mapped[str | None] = mapped_column(String(64))
    symbol: Mapped[str] = mapped_column(String(32), nullable=False)
    side: Mapped[str] = mapped_column(String(8), nullable=False)
    # ... 其他列
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now()
    )
```

> **规则 `DB-071`**：使用 SQLAlchemy 2.0 的 `DeclarativeBase` + `Mapped` + `mapped_column` 类型注解风格，禁止 1.x 的 `Column()` 旧风格。

> **规则 `DB-072`**：ORM 模型与领域实体分离。ORM 模型在 `adapters/database/models.py`，领域实体在 `domain/order/entities.py`。映射在 `adapters/database/mappers.py`（依据 `ARCH-062`、`DIR-025`）。

```python
# adapters/database/mappers.py
"""ORM 模型 ↔ 领域实体映射。"""

from adapters.database.models import OrderModel
from domain.order.entities import Order
from domain.order.value_objects import OrderId, OrderSide


def model_to_entity(model: OrderModel) -> Order:
    """ORM 模型 → 领域实体。"""
    return Order(
        id=OrderId(str(model.id)),
        symbol=model.symbol,
        side=OrderSide(model.side),
        # ...
    )


def entity_to_model(entity: Order) -> OrderModel:
    """领域实体 → ORM 模型。"""
    return OrderModel(
        id=UUID(entity.id.value),
        symbol=entity.symbol,
        side=entity.side.value,
        # ...
    )
```

> **规则 `DB-073`**：映射函数必须双向定义（`model_to_entity` + `entity_to_model`），放在 `mappers.py`。领域层不知道 ORM 模型的存在（依据 `ARCH-060`）。

### 5.2 AsyncSession 使用

> **规则 `DB-074`**：所有数据库操作使用 `AsyncSession`，禁止同步 `Session`（依据 `MASTER-031`、`TDS-010`、`CODE-060`）。

```python
# adapters/database/repositories/order_repository.py
"""订单仓储实现。"""

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select

from adapters.database.models import OrderModel
from adapters.database.mappers import model_to_entity, entity_to_model
from domain.order.entities import Order
from domain.order.value_objects import OrderId
from ports.repository_port import RepositoryPort


class OrderRepository(RepositoryPort[Order]):
    """订单仓储：OrderPort 的持久化实现。依据 ARCH-048。"""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def save(self, entity: Order) -> Order:
        model = entity_to_model(entity)
        self._session.add(model)
        await self._session.flush()
        return model_to_entity(model)

    async def get_by_id(self, entity_id: str) -> Order | None:
        stmt = select(OrderModel).where(OrderModel.id == UUID(entity_id))
        result = await self._session.execute(stmt)
        model = result.scalar_one_or_none()
        return model_to_entity(model) if model else None
```

> **规则 `DB-075`**：仓储实现 `RepositoryPort` 接口（依据 `ARCH-048`）。用例层依赖 `RepositoryPort`，不依赖 `OrderRepository`（依据 `ARCH-061`）。

### 5.3 连接池

> 依据 `TDS-174`。

> **规则 `DB-076`**：连接池配置：`min_size=5`、`max_size=20`、`pool_timeout=30`。连接池健康检查间隔 300s。配置通过 `DatabaseConfig` 注入。

---

## 6. Alembic 迁移规范

> 依据 `TDS-037`、`DIR-083`。

### 6.1 迁移规则

> **规则 `DB-080`**：所有 Schema 变更必须通过 Alembic 迁移脚本，禁止手动 `ALTER TABLE`。迁移脚本提交到版本库。

> **规则 `DB-081`**：迁移脚本命名：`{序号}_{描述}.py`，如 `003_add_index_on_signals.py`。序号连续递增。

> **规则 `DB-082`**：每个迁移脚本必须包含 `upgrade()` 和 `downgrade()` 函数，支持双向迁移。`downgrade()` 不得为空（除非是初始 schema）。

> **规则 `DB-083`**：破坏性迁移（删列、改类型）必须分两步：先发布新版本兼容旧 Schema，再在确认无依赖后执行破坏性变更。

### 6.2 迁移流程

```
1. 修改 ORM 模型（adapters/database/models.py）
2. 生成迁移脚本：alembic revision --autogenerate -m "描述"
3. 检查生成的脚本（autogenerate 可能遗漏约束/索引）
4. 补充手动迁移逻辑（数据迁移、索引创建）
5. 本地测试：alembic upgrade head → alembic downgrade -1 → alembic upgrade head
6. 提交迁移脚本
7. CI 执行迁移测试
8. 部署时自动执行 alembic upgrade head
```

> **规则 `DB-084`**：迁移脚本必须在测试环境验证 `upgrade → downgrade → upgrade` 往返成功，确保可回滚。

> **规则 `DB-085`**：生产环境迁移前必须备份（依据 `TDS-166`）。大表迁移（> 100 万行）使用 `CREATE TABLE ... AS SELECT` + 重命名策略，避免长时间锁表。

### 6.3 分区维护

> **规则 `DB-086`**：K 线分区表通过定时任务（cron / APScheduler）提前创建未来 3 个月的分区。分区创建脚本在 `alembic/versions/` 中维护模板。

```python
# 分区创建脚本示例
CREATE TABLE candles_15m_202604 PARTITION OF candles_15m
    FOR VALUES FROM ('2026-04-01') TO ('2026-05-01');
```

---

## 7. Redis 使用规范

> 依据 `MASTER-035`、`TDS-025`~`TDS-028`、`TDS-175`~`TDS-178`。

### 7.1 数据结构选择

| 场景 | 数据结构 | Key 格式 | TTL | 规则 ID |
|------|---------|---------|-----|---------|
| 最新价 | String | `price:{symbol}` | 60s | `DB-090` |
| 深度快照 | Sorted Set | `orderbook:{symbol}` | 10s | `DB-091` |
| 最近成交 | List | `trades:{symbol}` | 300s | `DB-092` |
| 订单缓存 | Hash | `order:{order_id}` | 300s | `DB-093` |
| 仓位缓存 | Hash | `position:{symbol}` | 60s | `DB-094` |
| 分布式锁 | String (SET NX EX) | `lock:{resource}` | 30s | `DB-095` |
| K 线内存缓存 | List / Stream | `candles:{symbol}:{interval}` | 无（环形） | `DB-096` |

> **规则 `DB-097`**：Redis Key 必须用 `{类型}:{标识}` 格式，冒号分隔层级。如 `price:XRP-USDT-SWAP`。

> **规则 `DB-098`**：缓存数据必须设置 TTL，禁止永久缓存行情数据（会导致脏数据）。TTL 值从配置注入（依据 `CODE-102`）。

### 7.2 分布式锁

> 依据 `TDS-028`、`TDS-048`。

> **规则 `DB-099`**：分布式锁使用 `SET key value NX EX 30`（原子操作）。锁的 value 包含持有者标识（实例 ID + 时间戳），释放锁时验证持有者（Lua 脚本原子操作）。

```python
# 加锁
await redis.set(lock_key, lock_value, nx=True, ex=30)

# 释放锁（Lua 脚本保证原子性）
LUA_UNLOCK = """
if redis.call("get", KEYS[1]) == ARGV[1] then
    return redis.call("del", KEYS[1])
else
    return 0
end
"""
```

> **规则 `DB-100`**：锁的持有时间不超过 30 秒。长时间操作（如对账）需续期（watchdog）或拆分为短操作。

### 7.3 Pub/Sub

> 依据 `TDS-027`、`TDS-041`。

> **规则 `DB-101`**：组件间事件广播使用 Redis Pub/Sub。频道命名：`events:{上下文}:{事件类型}`，如 `events:market:candle_closed`、`events:order:filled`。

> **规则 `DB-102`**：Pub/Sub 消息使用 JSON 序列化，包含 `event_type`、`timestamp`、`trace_id`、`payload`。消息大小不超过 1MB，大消息拆分或存数据库后传 ID。

> **规则 `DB-103`**：Pub/Sub 消费者必须处理"消息丢失"（Redis Pub/Sub 不保证持久化）。关键事件（订单成交）同时写数据库 + 发布事件，消费者通过数据库对账补偿（依据 `TDS-053`）。

---

## 8. 事务规范

### 8.1 事务原则

> **规则 `DB-110`**：数据库事务在适配器层（Repository）管理，用例层编排事务边界。领域层不感知事务。

> **规则 `DB-111`**：事务范围最小化。不在事务中执行网络 IO（OKX API 调用），避免长事务锁竞争。

```python
# 用例层编排事务边界
class PlaceOrderUseCase:
    async def execute(self, request: OrderRequest) -> Order:
        # 1. 风控检查（无事务）
        risk_result = await self._risk_port.check_order(request)

        # 2. 提交订单到交易所（网络 IO，无事务）
        order = await self._order_port.place_order(request)

        # 3. 持久化订单（事务）
        async with self._session_factory() as session:
            repo = OrderRepository(session)
            await repo.save(order)
            await session.commit()  # 事务提交

        return order
```

> **规则 `DB-112`**：禁止在数据库事务中调用 OKX API（网络延迟会导致长事务）。先完成网络操作，再持久化。

### 8.2 隔离级别

> **规则 `DB-113`**：默认隔离级别 `READ COMMITTED`。对账等需要一致性快照的场景使用 `REPEATABLE READ`。禁止 `SERIALIZABLE`（性能影响大，趋势跟踪不需要）。

### 8.3 批量写入

> 依据 `TDS-051`、`TDS-171`。

> **规则 `DB-114`**：K 线批量写入：每 10 条或每 5 秒批量提交（依据 `TDS-051`）。批量写入用 `session.add_all()` + 单次 `commit()`。

> **规则 `DB-115`**：批量写入用 `asyncio.Semaphore` 控制并发（依据 `TDS-047`、`CODE-066`），禁止无限制并发写入。

---

## 9. 数据安全与备份

> 依据 `TDS-166`~`TDS-169`。

### 9.1 备份策略

| 项目 | 频率 | 保留 | 规则 ID |
|------|------|------|---------|
| PostgreSQL 全量备份 | 每日 02:00 | 30 天 | `DB-120` |
| PostgreSQL WAL 归档 | 实时 | 7 天 | `DB-121` |
| 配置文件备份 | 每次变更 | 10 版本 | `DB-122` |
| 回滚脚本 | — | 随时可用 | `DB-123` |

> **规则 `DB-124`**：备份必须验证可恢复性。每月执行一次恢复演练（恢复到测试环境，验证数据完整性）。

### 9.2 数据脱敏

> **规则 `DB-125`**：测试环境不得使用生产数据。如需测试数据，使用脱敏后的副本（移除真实订单 ID、金额模糊化）。

> **规则 `DB-126`**：日志中不记录完整 SQL（可能包含参数值）。慢查询日志只记录 SQL 模板和执行时间（依据 `CODE-090`）。

### 9.3 连接安全

> **规则 `DB-127`**：生产环境数据库连接必须使用 SSL/TLS。连接字符串中的密码通过 `SecretProvider` 获取，不硬编码（依据 `TDS-135`、决策 D4）。

> **规则 `DB-128`**：数据库账号最小权限原则：应用账号只有 DML 权限（INSERT/UPDATE/SELECT/DELETE），DDL 权限仅迁移账号持有。

---

## 10. 合规检查清单

> Code Review（`AI-100`）+ Architecture Review（`AI-101`）对照本文件检查：

| 检查项 | 规则 ID |
|--------|---------|
| 命名约定 | `DB-020`~`DB-039` |
| 表设计规范 | `DB-040`~`DB-051` |
| 索引规范 | `DB-060`~`DB-068` |
| ORM 模型规范 | `DB-070`~`DB-076` |
| 迁移规范 | `DB-080`~`DB-086` |
| Redis 规范 | `DB-090`~`DB-103` |
| 事务规范 | `DB-110`~`DB-115` |
| 数据安全 | `DB-120`~`DB-128` |

---

*本文件定义"数据怎么存"。编码规范见 `04_CODING_STANDARD.md`，目录规范见 `05_DIRECTORY_STANDARD.md`，API 规范见 `07_API_STANDARD.md`。OKX API 详细规范见 `08_OKX_API_STANDARD.md`。*
