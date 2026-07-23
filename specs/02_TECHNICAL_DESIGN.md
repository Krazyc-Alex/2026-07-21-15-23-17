# 02_TECHNICAL_DESIGN — 技术设计文档（TDS）

> **本文件定义 XPR 量化交易平台"怎么搭"——技术选型理由、异步架构、数据流、组件设计、配置管理、异常恢复、部署与性能设计。**
>
> 前置文件：`XPR_MASTER_SPEC.md`、`01_PROJECT_REQUIREMENTS.md`

---

## 文档元信息

| 项目 | 值 |
|------|-----|
| 文件 ID | `TDS-000` |
| 版本 | 1.0.0 |
| 状态 | ACTIVE |
| 最后更新 | 2026-07-21 |

---

## 1. 技术选型理由

### 1.1 语言：Python 3.12

| 维度 | 理由 | 规则 ID |
|------|------|---------|
| 生态 | ccxt / aiohttp / sqlalchemy / pandas / numpy 生态成熟 | `TDS-001` |
| 异步 | 3.12 的 asyncio 性能稳定，TaskGroup 提升异常管理 | `TDS-002` |
| 类型 | type hint + mypy --strict 可达到接近静态语言的类型安全 | `TDS-003` |
| 可读性 | 团队/AI 均熟悉，降低维护成本 | `TDS-004` |
| 交易适配 | 趋势跟踪非高频，Python 性能足够（信号延迟 < 100ms 要求可达） | `TDS-005` |

> **规则 `TDS-006`**：不使用 Cython / Rust 扩展优化，除非性能测试证明 Python 纯实现无法满足 `PRD-131`~`PRD-133` 的延迟要求，且经架构审查批准。

### 1.2 异步框架：AsyncIO

| 维度 | 理由 | 规则 ID |
|------|------|---------|
| 单线程并发 | 订单路径无锁竞争，避免多线程状态一致性问题 | `TDS-007` |
| IO 密集适配 | 量化系统 IO 密集（网络/数据库/缓存），异步收益最大 | `TDS-008` |
| OKX WS 原生 | aiohttp / websockets 库与 AsyncIO 无缝集成 | `TDS-009` |

> **规则 `TDS-010`**：所有 IO 操作（网络/磁盘/数据库/Redis）必须使用 async 接口。禁止在事件循环中调用同步阻塞函数（依据 `MASTER-031`、`PRD-137`）。
>
> **规则 `TDS-011`**：CPU 密集任务（指标计算、回测撮合）如耗时 > 50ms，必须使用 `asyncio.to_thread()` 或进程池卸载，避免阻塞事件循环。

### 1.3 Web 框架：FastAPI

| 维度 | 理由 | 规则 ID |
|------|------|---------|
| 原生异步 | 基于 Starlette + AsyncIO | `TDS-012` |
| 类型驱动 | Pydantic 模型 + type hint 自动校验/文档 | `TDS-013` |
| 轻量 | 不引入重型 ORM/中间件，适合 Dashboard + 管理 API | `TDS-014` |
| WebSocket | 原生支持 WS 推送（Dashboard 实时更新） | `TDS-015` |

### 1.4 ORM：SQLAlchemy 2.0 async

| 维度 | 理由 | 规则 ID |
|------|------|---------|
| 成熟 | Python 生态最成熟的 ORM | `TDS-016` |
| async 原生 | 2.0 提供 AsyncSession / AsyncEngine | `TDS-017` |
| 表达式 | 支持复杂查询（分区表裁剪、窗口函数） | `TDS-018` |
| 迁移 | Alembic 集成成熟 | `TDS-019` |

### 1.5 数据库：PostgreSQL 15+

| 维度 | 理由 | 规则 ID |
|------|------|---------|
| 分区表 | 原生 declarative partitioning，K 线按月分区 | `TDS-020` |
| 性能 | BRIN 索引适合时序数据，查询性能优于 MySQL | `TDS-021` |
| 可靠性 | MVCC + WAL，崩溃恢复成熟 | `TDS-022` |
| JSON | 支持/jsonb，存储灵活的信号/风控上下文 | `TDS-023` |

> **规则 `TDS-024`**：K 线历史数据当前使用 PostgreSQL 分区表（依据决策 D3）。当单表数据量超过 1 亿行或查询延迟超过 500ms 时，启动 ClickHouse 迁移评估。

### 1.6 缓存/队列：Redis

| 维度 | 理由 | 规则 ID |
|------|------|---------|
| 延迟 | 读写 < 1ms，满足行情缓存要求 | `TDS-025` |
| 数据结构 | Sorted Set 适合深度快照，Hash 适合最新价 | `TDS-026` |
| Pub/Sub | 组件间事件广播（行情 → 策略 → 风控） | `TDS-027` |
| 分布式锁 | 防止多实例重复下单 | `TDS-028` |

### 1.7 容器化：Docker + Docker Compose

| 维度 | 理由 | 规则 ID |
|------|------|---------|
| 一致性 | 开发/测试/生产环境一致 | `TDS-029` |
| 隔离 | 交易引擎/数据库/缓存/Dashboard 独立容器 | `TDS-030` |
| 起步简单 | Compose 单机够跑，不过早 K8s（依据决策 D2） | `TDS-031` |
| 扩展预留 | Compose → K8s 迁移成本低（容器镜像不变） | `TDS-032` |

### 1.8 工具链

| 工具 | 用途 | 规则 ID |
|------|------|---------|
| ruff format | 代码格式化（替代 black + isort） | `TDS-033` |
| ruff check | Lint | `TDS-034` |
| mypy --strict | 静态类型检查 | `TDS-035` |
| pytest + pytest-asyncio | 单元/集成/资金安全测试 | `TDS-036` |
| Alembic | 数据库迁移 | `TDS-037` |
| poetry | 依赖管理 | `TDS-038` |

---

## 2. 异步架构设计

### 2.1 事件循环模型

```
┌─────────────────────────────────────────────────────────────┐
│                    Main Event Loop                           │
│                                                              │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐   │
│  │ WS 公有   │  │ WS 私有   │  │ 策略循环  │  │ Dashboard │   │
│  │ 行情接收  │  │ 账户接收  │  │ 信号→风控 │  │  API/WS  │   │
│  │ Task     │  │ Task     │  │ →下单    │  │  Task    │   │
│  └────┬─────┘  └────┬─────┘  └────┬─────┘  └────┬─────┘   │
│       │             │             │             │           │
│       ▼             ▼             ▼             ▼           │
│  ┌─────────────────────────────────────────────────────┐   │
│  │              Redis Pub/Sub (事件总线)                 │   │
│  └─────────────────────────────────────────────────────┘   │
│       │             │             │             │           │
│       ▼             ▼             ▼             ▼           │
│  ┌──────────┐  ┌──────────┐  ┌──────────┐  ┌──────────┐   │
│  │ 行情管理  │  │ 仓位管理  │  │ 风控引擎  │  │ 监控采集  │   │
│  │ Task     │  │ Task     │  │ Task     │  │ Task     │   │
│  └──────────┘  └──────────┘  └──────────┘  └──────────┘   │
│                                                              │
│  ┌─────────────────────────────────────────────────────┐   │
│  │  CPU 密集任务 → asyncio.to_thread() / ProcessPool     │   │
│  │  （指标计算、回测撮合、数据批量写入）                    │   │
│  └─────────────────────────────────────────────────────┘   │
└─────────────────────────────────────────────────────────────┘
```

> **规则 `TDS-040`**：系统运行时只有**一个主事件循环**。所有组件作为该循环上的 Task 运行，通过 Redis Pub/Sub 或内存事件总线通信。

> **规则 `TDS-041`**：组件间通信优先使用事件驱动（发布/订阅），避免直接函数调用导致的耦合。例外：风控检查是同步调用（策略 → 风控 → 订单），因为风控结果必须阻塞下单决策。

### 2.2 Task 生命周期管理

```
启动序列：
1. 加载配置（ConfigLoader）
2. 初始化日志（LoggingConfigurator）
3. 连接 PostgreSQL + Redis
4. 启动 OKX REST 客户端
5. 启动 OKX WebSocket 客户端（公有 + 私有）
6. 启动行情管理器
7. 启动风控引擎
8. 启动信号引擎
9. 启动策略引擎
10. 启动 Dashboard API
11. 启动监控采集器
12. 进入主循环

停止序列（优雅停机）：
1. 停止策略引擎（不再开新仓）
2. 等待已有订单完成/超时撤单
3. 关闭 WebSocket
4. 最终仓位对账
5. 关闭 Redis / PostgreSQL
6. 刷新日志
7. 退出
```

> **规则 `TDS-042`**：使用 `asyncio.TaskGroup`（Python 3.11+）管理所有 Task。任一 Task 异常退出时，TaskGroup 会取消其他 Task 并传播异常，确保无静默失败。

> **规则 `TDS-043`**：优雅停机必须完成"停止策略 → 等待订单 → 对账 → 关闭连接"序列，不得直接 kill 进程。Docker 使用 SIGTERM 触发优雅停机，超时 30 秒后 SIGKILL。

### 2.3 并发控制

| 场景 | 机制 | 规则 ID |
|------|------|---------|
| OKX API 限频 | 令牌桶（token bucket），按 OKX 限频规则配置 | `TDS-044` |
| 订单提交串行化 | `asyncio.Lock`，同一时刻只有一个订单在提交 | `TDS-045` |
| 风控检查串行化 | 风控检查无锁，但订单提交有锁，间接串行化 | `TDS-046` |
| 数据库写入 | 连接池控制并发，K 线批量写入用 `asyncio.Semaphore` | `TDS-047` |
| 多实例防护 | Redis 分布式锁，确保同一标的只有一个实例交易 | `TDS-048` |

> **规则 `TDS-049`**：订单提交必须串行化（`asyncio.Lock`），防止并发下单导致仓位/保证金计算竞态。

---

## 3. 数据流设计

### 3.1 行情数据流

```
OKX WebSocket
    │
    ▼
OKXWebSocketClient（公有频道）
    │
    ├── K 线推送 �──→ MarketDataManager
    │                   ├── 校验（时间戳/异常值）
    │                   ├── Redis 缓存（最新 K 线）
    │                   ├── PostgreSQL 写入（批量，异步队列）
    │                   └── 发布事件 → 信号引擎
    │
    ├── 深度推送 ──→ MarketDataManager
    │                   └── Redis 缓存（深度快照，Sorted Set）
    │
    ├── 成交推送 ──→ MarketDataManager
    │                   └── Redis 缓存（最近成交）
    │
    ├── 标记价格 ──→ MarketDataManager
    │                   └── Redis 缓存 → 风控引擎（价差检查）
    │
    └── 资金费率 ──→ MarketDataManager
                        └── Redis 缓存 → 风控引擎（资金费率检查）
```

> **规则 `TDS-050`**：行情数据从 WS 接收到 Redis 缓存的延迟必须 < 5ms。从 WS 接收到信号发布的延迟必须 < 100ms（依据 `PRD-132`）。

> **规则 `TDS-051`**：K 线写入 PostgreSQL 不得阻塞行情接收。使用异步写入队列，批量提交（每 10 条或每 5 秒）。

### 3.2 订单数据流

```
信号引擎
    │  信号事件
    ▼
策略引擎
    │  策略决策（开仓/平仓/止损/止盈）
    ▼
风控引擎（12 道检查）
    │  通过 → 继续；失败 → 拒绝 + 日志
    ▼
OrderEngine
    │  创建订单实体 → 状态机
    ▼
OKXRestClient
    │  签名 + 提交
    ▼
OKX 服务端
    │
    ▼
OKXWebSocketClient（私有频道）
    │  订单状态推送
    ▼
OrderEngine
    │  状态更新 → 仓位更新 → 对账
    ▼
策略引擎
    │  策略状态更新
    ▼
Dashboard / 监控
```

> **规则 `TDS-052`**：订单路径（策略 → 风控 → 下单）为同步调用链（`await` 串联），确保风控检查在订单提交前完成。

> **规则 `TDS-053`**：订单状态更新通过 WS 推送，同时每 10 秒 REST 轮询对账。WS 与 REST 状态不一致时以 REST 为准，记录 ERROR 日志。

### 3.3 回测数据流

```
PostgreSQL / CSV
    │
    ▼
BacktestEngine
    │  按时间逐根 K 线推进
    ├──→ MarketDataSimulator（模拟行情推送）
    │        │
    │        ▼
    │    信号引擎（与实盘同一实例）
    │        │
    │        ▼
    │    策略引擎（与实盘同一实例）
    │        │
    │        ▼
    │    风控引擎（与实盘同一实例）
    │        │
    │        ▼
    │    MatchingEngine（模拟撮合：限价按深度，市价按滑点）
    │        │
    │        ▼
    │    PositionTracker（模拟仓位/盈亏）
    │        │
    │        ▼
    └──→ 绩效统计器 → 回测报告
```

> **规则 `TDS-054`**：回测引擎通过依赖注入替换行情数据源（`MarketDataPort`）和订单撮合器（`OrderPort`）为模拟实现，策略/风控/信号引擎代码零改动（依据 `PRD-080`、`MASTER-010`）。

---

## 4. 组件设计

### 4.1 OKX REST 客户端 `TDS-060`

```
OKXRestClient
├── 签名器（Signer）
│   └── HMAC-SHA256(timestamp + method + path + body, secret_key)
├── 时间同步器（TimeSync）
│   └── 定期与 OKX 服务器对时，偏差 < 100ms
├── 限频器（RateLimiter）
│   └── 令牌桶，按 OKX V5 限频规则
├── 重试器（Retrier）
│   └── 指数退避（AI-070），可重试/不可重试异常分类
├── 账户接口（AccountAPI）
│   └── 余额 / 仓位 / 账单
├── 订单接口（OrderAPI）
│   └── 下单 / 撤单 / 改单 / 查询 / 批量
└── 行情接口（MarketAPI）
    └── K 线 / 深度 / 成交 / 标记价格 / 资金费率
```

| 规则 ID | 要求 |
|---------|------|
| `TDS-061` | 签名算法与 OKX 官方文档一致，通过测试向量验证 |
| `TDS-062` | 时间戳与服务器同步，偏差 < 100ms |
| `TDS-063` | 限频按 OKX 规则排队，不触发封禁（依据 `AI-071`） |
| `TDS-064` | 重试覆盖超时/5xx/429，不可重试异常正确抛出（依据 `AI-070`） |
| `TDS-065` | 所有接口有集成测试（OKX 模拟环境） |

### 4.2 OKX WebSocket 客户端 `TDS-070`

```
OKXWebSocketClient
├── 连接管理器（ConnectionManager）
│   ├── 公有频道连接
│   ├── 私有频道连接（签名认证）
│   ├── 自动重连（指数退避 + 状态恢复）
│   └── 心跳保活（ping/pong，30 秒超时）
├── 订阅管理器（SubscriptionManager）
│   └── 频道订阅/取消订阅/状态恢复
├── 消息分发器（MessageDispatcher）
│   └── 按频道路由到处理器
└── 消息校验器（MessageValidator）
    └── 序号校验 + 补单机制
```

| 规则 ID | 要求 |
|---------|------|
| `TDS-071` | 断线后 5 秒内开始重连，重连后自动恢复所有订阅 |
| `TDS-072` | 心跳超时检测（30 秒无 pong 触发重连） |
| `TDS-073` | 私有频道登录签名正确 |
| `TDS-074` | 消息不丢失（序号校验 + REST 补单） |
| `TDS-075` | 重连次数、消息延迟有指标暴露 |

### 4.3 订单引擎 `TDS-080`

```
OrderEngine
├── 订单状态机（OrderStateMachine）
│   └── PENDING → SUBMITTED → PARTIAL_FILL → FILLED / CANCELLED / REJECTED
├── 订单仓库（OrderRepository）
│   └── 数据库持久化 + Redis 缓存
├── 仓位管理器（PositionManager）
│   └── 持仓量 / 均价 / 保证金 / 未实现盈亏 / 已实现盈亏
├── 对账器（Reconciler）
│   └── WS 推送 vs REST 轮询，偏差检测 + 修复
└── 超时处理器（TimeoutHandler）
    └── 订单超时自动撤单（可配置）
```

| 规则 ID | 要求 |
|---------|------|
| `TDS-081` | 订单状态机转换严格，非法转换抛异常 |
| `TDS-082` | 部分成交正确累计 |
| `TDS-083` | WS 与 REST 状态对账偏差可检测并修复 |
| `TDS-084` | 订单超时（可配置）自动撤单 |
| `TDS-085` | OKX 永续参数正确：`tdMode`、`posSide=net`、`reduceOnly` |

### 4.4 风控引擎 `TDS-090`

```
RiskEngine
├── 检查链（CheckChain）
│   ├── BalanceCheck
│   ├── MarginCheck
│   ├── PositionLimitCheck
│   ├── DailyLossCheck
│   ├── MaxDrawdownCheck
│   ├── FundingRateCheck
│   ├── SpreadCheck
│   ├── VolatilityCheck
│   ├── SlippageCheck
│   ├── ApiHealthCheck
│   ├── ConnectionStateCheck
│   └── StrategyStateCheck
├── 熔断器（CircuitBreaker）
│   └── 触发条件 → 停止开新仓
├── 紧急停止器（EmergencyStop）
│   └── 一键平仓 + 禁止开仓
└── 参数管理器（RiskParamManager）
    └── 热更新（Redis pub/sub）
```

| 规则 ID | 要求 |
|---------|------|
| `TDS-091` | 每笔订单经过全部 12 道检查，任一失败即拒绝 |
| `TDS-092` | 风控检查延迟 < 5ms（依据 `PRD-131`） |
| `TDS-093` | 熔断触发后 0 新仓，已有仓位按策略管理 |
| `TDS-094` | 紧急停止可一键执行（平仓 + 禁开仓） |
| `TDS-095` | 风控参数变更不重启即生效 |

### 4.5 信号引擎 `TDS-100`

```
SignalEngine
├── 指标库（IndicatorLibrary）
│   ├── EMA / RSI / MACD / ATR / ADX / BollingerBands
│   └── 指标接口（IndicatorPort）—— 新指标实现接口即可注册
├── 信号生成器（SignalGenerator）
│   ├── 多指标组合 → 方向（LONG/SHORT/NEUTRAL）+ 强度（0-1）
│   └── 双周期对齐（1H 定方向，15m 找入场）
├── 信号过滤器（SignalFilter）
│   ├── 资金费率过滤
│   └── 波动率过滤
└── 事件发布器（SignalPublisher）
    └── 发布到事件总线 → 策略引擎消费
```

| 规则 ID | 要求 |
|---------|------|
| `TDS-101` | 指标计算结果与参考库（talib）一致 |
| `TDS-102` | 双周期信号对齐逻辑正确（大周期定方向，小周期找入场） |
| `TDS-103` | 信号延迟 < 100ms（依据 `PRD-132`） |
| `TDS-104` | 信号只使用已闭合 K 线（依据 `PRD-057`） |

### 4.6 策略引擎 `TDS-110`

```
StrategyEngine
├── 策略基类（StrategyBase）
│   ├── on_signal(signal) → 策略决策
│   ├── on_tick(tick) → 管理持仓（止损/止盈/移动止损）
│   └── state → WAIT_SIGNAL / OPEN_POSITION / MANAGE_POSITION / CLOSE
├── 趋势策略（TrendFollowingStrategy）
│   ├── 入场逻辑（双周期信号 + 过滤条件）
│   ├── 出场逻辑（止损/止盈/移动止损）
│   └── 仓位 sizing（ATR / 固定比例）
├── 策略编排器（StrategyOrchestrator）
│   ├── 信号 → 策略决策 → 风控 → 订单
│   └── 订单成交 → 策略状态更新
└── 绩效统计器（PerformanceTracker）
    └── 实时 PnL / 胜率 / 盈亏比 / 回撤
```

| 规则 ID | 要求 |
|---------|------|
| `TDS-111` | 策略状态机转换严格 |
| `TDS-112` | 止损/止盈/移动止损触发正确 |
| `TDS-113` | 仓位 sizing 符合风控约束 |
| `TDS-114` | 策略接口三模式统一（依据 `PRD-068`、`MASTER-010`） |

### 4.7 回测引擎 `TDS-120`

```
BacktestEngine
├── 数据加载器（DataLoader）
│   ├── PostgreSQL 加载（按时间范围）
│   └── CSV 加载
├── 事件驱动器（EventDriver）
│   └── 按时间逐根 K 线推进
├── 模拟撮合器（MatchingEngine）
│   ├── 限价单：按深度撮合
│   └── 市价单：按滑点撮合
├── 模拟仓位追踪器（SimPositionTracker）
│   └── 仓位/保证金/盈亏/资金费率
├── 绩效统计器（PerformanceAnalyzer）
│   └── 夏普 / 最大回撤 / 胜率 / 盈亏比 / 收益曲线
└── 报告生成器（ReportGenerator）
    └── 图表 + 数据表
```

| 规则 ID | 要求 |
|---------|------|
| `TDS-121` | 回测使用与实盘相同的 StrategyEngine/RiskEngine/SignalEngine |
| `TDS-122` | 滑点/手续费/资金费模拟可配置 |
| `TDS-123` | 无未来函数（信号只用已闭合 K 线） |
| `TDS-124` | 回测结果可复现（固定随机种子） |

---

## 5. 配置管理设计

### 5.1 配置层级

```
优先级（高 → 低）：
1. 环境变量（ENV）
2. .env 文件（Docker secrets 注入）
3. 环境配置文件（dev / test / paper / live）
4. 默认配置（default.yaml）
```

> **规则 `TDS-130`**：配置加载按优先级覆盖：默认 < 文件 < 环境变量（依据 M2 验收标准）。

### 5.2 配置 Schema

```python
class SystemConfig(BaseModel):
    env: Literal["dev", "test", "paper", "live"]
    database: DatabaseConfig
    redis: RedisConfig
    okx: OKXConfig
    risk: RiskConfig
    strategy: StrategyConfig
    logging: LoggingConfig
    dashboard: DashboardConfig
    monitoring: MonitoringConfig
```

| 规则 ID | 要求 |
|---------|------|
| `TDS-131` | 配置 Schema 用 Pydantic models，含校验 |
| `TDS-132` | 缺失必填配置时启动报错并提示 |
| `TDS-133` | 密钥不出现在日志中（依据 `PRD-154`） |
| `TDS-134` | paper 与 live 环境的交易所凭证物理隔离（依据 `PRD-155`） |

### 5.3 密钥管理

```
开发环境：.env 文件（git ignore）
Docker 环境：Docker secrets / 环境变量注入
预留：Vault 接口（SecretProvider 抽象）
```

> **规则 `TDS-135`**：密钥通过 `SecretProvider` 接口获取，当前实现为 `.env + Docker secrets`，未来可替换为 Vault 实现而不改业务代码（依据决策 D4、`MASTER-010` 端口抽象）。

---

## 6. 异常处理与恢复设计

### 6.1 异常分层（依据 `AI-060`）

```
入口层（Entry）
└── 捕获所有未处理异常 → 记录 CRITICAL + 告警 + 安全降级
    │
用例层（Use Case）
└── 捕获领域异常 → 业务补偿（撤单/降级/熔断）
    │
适配器层（Adapter）
└── DTO 转换异常 → 领域异常
    │
基础设施层（Infrastructure）
└── 技术异常（网络/超时/序列化）→ 领域异常 或 重试
```

### 6.2 异常分类与处理策略

| 异常类型 | 处理策略 | 规则 ID |
|---------|---------|---------|
| 网络超时/连接错误 | 重试（指数退避，AI-070） | `TDS-140` |
| OKX 5xx / 429 | 重试（AI-070） | `TDS-141` |
| OKX 4xx（非 429） | 不重试，记录 ERROR + 告警 | `TDS-142` |
| 认证失败 | 不重试，CRITICAL 告警 + 停止交易 | `TDS-143` |
| 签名错误 | 不重试，CRITICAL 告警 + 停止交易 | `TDS-144` |
| 数据库连接失败 | 重试 3 次，失败后熔断 | `TDS-145` |
| Redis 连接失败 | 重试 3 次，降级为直接数据库查询 | `TDS-146` |
| WS 断线 | 自动重连（TDS-071） | `TDS-147` |
| 订单状态不一致 | REST 对账修复 + ERROR 日志 | `TDS-148` |
| 仓位对账偏差 | ERROR 日志 + 告警 + 熔断评估 | `TDS-149` |
| 余额不足 | 风控拒绝（PRD-037） | `TDS-150` |
| 未知异常 | CRITICAL + 告警 + 安全降级（停止开新仓） | `TDS-151` |

> **规则 `TDS-152`**：安全降级的标准动作是"停止开新仓 + 保持已有仓位 + 告警通知人工介入"。不得自动平仓（可能造成更大损失），除非触发紧急停止条件。

### 6.3 恢复流程

```
异常发生
    │
    ▼
分类异常
    │
    ├── 可重试（网络/超时/5xx/429）
    │   └── 重试（指数退避）→ 成功则继续 / 失败则降级
    │
    ├── 不可重试（4xx/认证/签名）
    │   └── CRITICAL 告警 + 停止交易
    │
    └── 数据不一致
        └── REST 对账 → 修复 / 无法修复则告警
```

---

## 7. 部署设计

### 7.1 Docker Compose 架构

```
docker-compose.prod.yml
├── xpr-trader        # 交易引擎（主进程）
├── xpr-dashboard     # Dashboard API + 前端
├── postgres          # PostgreSQL 15
├── redis             # Redis 7
└── (可选) nginx      # 反向代理 + TLS
```

| 规则 ID | 要求 |
|---------|------|
| `TDS-160` | 一条命令部署全栈（`docker compose up -d`） |
| `TDS-161` | 服务异常自动重启（restart: unless-stopped） |
| `TDS-162` | 敏感配置不进入镜像（运行时注入） |
| `TDS-163` | 多阶段构建，镜像最小化 |
| `TDS-164` | 健康检查脚本（healthcheck） |

### 7.2 环境隔离

| 环境 | 用途 | OKX 环境 | 数据库 |
|------|------|---------|--------|
| dev | 本地开发 | 无连接 / mock | 本地 PostgreSQL |
| test | 自动化测试 | OKX demo（只读） | 测试 PostgreSQL |
| paper | 模拟盘 | OKX demo（交易） | 模拟 PostgreSQL |
| live | 实盘 | OKX live（交易） | 生产 PostgreSQL |

> **规则 `TDS-165`**：每个环境使用独立的配置文件和凭证，物理隔离。dev/test 环境不得使用 live 凭证。

### 7.3 备份与恢复

| 项目 | 频率 | 保留 | 规则 ID |
|------|------|------|---------|
| PostgreSQL 全量备份 | 每日 02:00 | 30 天 | `TDS-166` |
| PostgreSQL WAL 归档 | 实时 | 7 天 | `TDS-167` |
| 配置文件备份 | 每次变更 | 10 版本 | `TDS-168` |
| 回滚脚本 | — | 随时可用 | `TDS-169` |

---

## 8. 性能设计

### 8.1 关键路径延迟预算

```
K 线闭合（WS 接收）
    │ < 5ms
    ▼
行情管理器（校验 + 缓存 + 发布）
    │ < 10ms
    ▼
信号引擎（指标计算 + 信号生成）
    │ < 50ms（如超 50ms，卸载到线程池，TDS-011）
    ▼
策略引擎（决策）
    │ < 5ms
    ▼
风控引擎（12 道检查）
    │ < 5ms
    ▼
订单引擎（创建 + 提交）
    │ < 100ms（含 OKX API 往返）
    ▼
OKX 服务端确认
─────────────────────────
总预算：< 200ms（K 线闭合 → 订单提交）
```

> **规则 `TDS-170`**：关键路径（行情 → 信号 → 策略 → 风控 → 下单）每个环节都有延迟指标，超阈值告警。总延迟预算 200ms（依据 `PRD-133`）。

### 8.2 数据库性能

| 场景 | 策略 | 规则 ID |
|------|------|---------|
| K 线写入 | 批量写入（10 条/批或 5 秒/批） | `TDS-171` |
| K 线查询 | 分区裁剪 + BRIN 索引 | `TDS-172` |
| 订单查询 | 主键索引 + 状态索引 | `TDS-173` |
| 连接池 | min=5, max=20，健康检查 | `TDS-174` |

### 8.3 Redis 性能

| 场景 | 策略 | 规则 ID |
|------|------|---------|
| 最新价 | String + TTL 60s | `TDS-175` |
| 深度快照 | Sorted Set + TTL 10s | `TDS-176` |
| 订单缓存 | Hash + TTL 300s | `TDS-177` |
| 分布式锁 | SET NX EX | `TDS-178` |

### 8.4 内存管理

| 场景 | 策略 | 规则 ID |
|------|------|---------|
| K 线内存缓存 | 环形缓冲区（最多 500 根），不无限增长 | `TDS-179` |
| 订单内存缓存 | LRU（最多 1000 笔），超出写数据库 | `TDS-180` |
| 信号历史 | 仅保留最近 100 条 | `TDS-181` |
| 回测数据 | 分块加载，不全量读入内存 | `TDS-182` |

---

## 9. 可观测性设计

### 9.1 日志架构

```
应用日志（JSON）
    │
    ├── 文件轮转（按 100MB + 按天）
    ├── stdout（Docker logs 采集）
    └── （可选）ELK / Loki
```

| 规则 ID | 要求 |
|---------|------|
| `TDS-190` | 日志格式 JSON，含 timestamp/level/module/trace_id/上下文（依据 `AI-050`） |
| `TDS-191` | trace_id 贯穿一次请求的所有日志 |
| `TDS-192` | 敏感字段自动脱敏 |
| `TDS-193` | 异步日志不阻塞事件循环 |

### 9.2 指标采集

| 指标 | 类型 | 采集间隔 | 规则 ID |
|------|------|---------|---------|
| 订单延迟 | Histogram | 实时 | `TDS-194` |
| 信号延迟 | Histogram | 实时 | `TDS-195` |
| WS 重连次数 | Counter | 实时 | `TDS-196` |
| WS 消息延迟 | Histogram | 实时 | `TDS-197` |
| 风控检查延迟 | Histogram | 实时 | `TDS-198` |
| PnL | Gauge | 实时 | `TDS-199` |
| 仓位 | Gauge | 实时 | `TDS-200` |
| API 限频使用率 | Gauge | 5s | `TDS-201` |
| 数据库连接池 | Gauge | 5s | `TDS-202` |
| Redis 连接状态 | Gauge | 5s | `TDS-203` |

### 9.3 告警规则

| 告警 | 条件 | 级别 | 规则 ID |
|------|------|------|---------|
| 熔断触发 | circuit_breaker == true | CRITICAL | `TDS-210` |
| WS 断线超时 | ws_disconnected > 30s | CRITICAL | `TDS-211` |
| PnL 异常 | daily_pnl < -threshold | WARNING | `TDS-212` |
| 对账偏差 | reconcile_diff != 0 | ERROR | `TDS-213` |
| API 限频接近 | rate_limit_usage > 80% | WARNING | `TDS-214` |
| 订单延迟超限 | order_latency > 500ms | WARNING | `TDS-215` |
| 数据库连接异常 | db_connections == 0 | CRITICAL | `TDS-216` |
| Redis 连接异常 | redis_connected == false | CRITICAL | `TDS-217` |

---

*本文件定义"怎么搭"。产品需求见 `01_PROJECT_REQUIREMENTS.md`，架构设计见 `03_SYSTEM_ARCHITECTURE.md`。*
