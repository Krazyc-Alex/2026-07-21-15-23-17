# 12_DEPLOY_STANDARD — 部署规范

> **本文件定义 XPR 量化交易平台的部署架构、容器编排、环境管理、密钥注入、健康检查、回滚与 K8s 迁移策略。**
>
> 前置文件：`XPR_MASTER_SPEC.md`、`02_TECHNICAL_DESIGN.md`（第 7 节）、`03_SYSTEM_ARCHITECTURE.md`（第 6 节）

---

## 文档元信息

| 项目 | 值 |
|------|-----|
| 文件 ID | `DEPLOY-000` |
| 版本 | 1.0.0 |
| 状态 | ACTIVE |
| 最后更新 | 2026-07-21 |
| 优先级 | 5（依据 `MASTER-000` 第 7 节） |

---

## 1. 部署架构总览

### 1.1 部署拓扑

```
┌──────────────────────────────────────────────────────────┐
│                    Docker Host                            │
│                                                           │
│  ┌──────────────────┐    ┌──────────────────┐           │
│  │  xpr-trader       │    │  xpr-dashboard    │           │
│  │  交易引擎（主进程） │    │  Dashboard API    │           │
│  │  内部网络 only     │    │  :8080 → nginx    │           │
│  └────┬──────┬──────┘    └────┬──────┬──────┘           │
│       │      │                  │      │                  │
│       │      └──────┬───────────┘      │                  │
│       │             │                   │                  │
│  ┌────▼─────┐  ┌────▼─────────┐  ┌─────▼──────┐          │
│  │  Redis    │  │  PostgreSQL  │  │   nginx     │          │
│  │  :6379    │  │  :5432       │  │  :443/:80   │          │
│  └───────────┘  └──────────────┘  └─────────────┘          │
│                                                           │
│  Volumes: pg_data / redis_data / logs/ / secrets/         │
└──────────────────────────────────────────────────────────┘
         │                              │
         ▼                              ▼
    OKX WebSocket                  OKX REST API
    (行情/账户推送)                 (订单/查询)
```

> **规则 `DEPLOY-010`**：生产部署使用 Docker Compose 单机架构（依据决策 D2、`TDS-029`~`TDS-032`）。一条命令部署全栈（`docker compose -f docker-compose.prod.yml up -d`，依据 `TDS-160`）。

> **规则 `DEPLOY-011`**：交易引擎（`xpr-trader`）与 Dashboard（`xpr-dashboard`）独立容器，可独立重启（依据 `ARCH-080`）。

> **规则 `DEPLOY-012`**：交易引擎不暴露外部端口，仅通过 Docker 内部网络与 Redis/PostgreSQL 通信（依据 `ARCH-081`）。

> **规则 `DEPLOY-013`**：Dashboard 通过 nginx 反向代理对外暴露，nginx 负责 TLS 终止与请求限流。

### 1.2 容器职责

| 容器 | 职责 | 依赖 | 规则 ID |
|------|------|------|---------|
| `xpr-trader` | 交易引擎主进程：行情接收→信号→策略→风控→下单 | Redis、PostgreSQL、OKX API | `DEPLOY-014` |
| `xpr-dashboard` | Dashboard API + WebSocket 推送 | Redis（只读）、PostgreSQL（只读） | `DEPLOY-015` |
| `postgres` | PostgreSQL 15+，持久化存储 | Volume `pg_data` | `DEPLOY-016` |
| `redis` | Redis 7+，缓存/队列/分布式锁 | Volume `redis_data` | `DEPLOY-017` |
| `nginx` | 反向代理 + TLS 终止 | `xpr-dashboard` | `DEPLOY-018` |

> **规则 `DEPLOY-019`**：Dashboard 不直接访问 OKX API（依据 `ARCH-084`）。Dashboard 仅从 Redis/PostgreSQL 读取数据展示。

---

## 2. Dockerfile 规范

### 2.1 多阶段构建

```dockerfile
# ── Stage 1: Builder ──
FROM python:3.12-slim AS builder

WORKDIR /build

# 系统依赖（编译用，不进入最终镜像）
RUN apt-get update && apt-get install -y --no-install-recommends \
    build-essential libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# 安装 poetry
RUN pip install --no-cache-dir poetry==1.8.3

# 复制依赖声明
COPY pyproject.toml poetry.lock ./

# 安装依赖到虚拟环境
RUN poetry config virtualenvs.create true \
    && poetry config virtualenvs.in-project true \
    && poetry install --no-dev --no-root

# ── Stage 2: Runtime ──
FROM python:3.12-slim AS runtime

# 运行时系统依赖
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 curl tini \
    && rm -rf /var/lib/apt/lists/*

# 非 root 用户
RUN useradd -m -u 1000 xpr
USER xpr
WORKDIR /app

# 从 builder 复制虚拟环境
COPY --from=builder --chown=xpr:xpr /build/.venv /app/.venv
ENV PATH="/app/.venv/bin:$PATH"

# 复制应用代码
COPY --chown=xpr:xpr . .

# 入口
ENTRYPOINT ["/usr/bin/tini", "--"]
CMD ["python", "-m", "xpr.entry.main"]
```

> **规则 `DEPLOY-020`**：Dockerfile 必须使用多阶段构建，最终镜像不含编译工具（依据 `TDS-163`）。

> **规则 `DEPLOY-021`**：最终镜像以非 root 用户运行（`USER xpr`）。禁止以 root 运行容器。

> **规则 `DEPLOY-022`**：使用 `tini` 作为 PID 1 进程，正确处理信号转发与僵尸进程回收。Docker 使用 SIGTERM 触发优雅停机（依据 `TDS-043`）。

> **规则 `DEPLOY-023`**：基础镜像使用 `python:3.12-slim`（依据 `MASTER-030`）。禁止使用 `python:3.12` 完整镜像（体积过大）。

> **规则 `DEPLOY-024`**：依赖安装基于 `pyproject.toml` + `poetry.lock`，确保可复现构建（依据 `AI-131`、`TDS-038`）。

### 2.2 镜像标签策略

| 标签格式 | 用途 | 规则 ID |
|---------|------|---------|
| `xpr-trader:{version}` | 正式发布（如 `1.0.0`） | `DEPLOY-025` |
| `xpr-trader:{version}-{git_sha}` | 精确追踪（如 `1.0.0-a1b2c3d`） | `DEPLOY-026` |
| `xpr-trader:latest` | 开发环境便捷引用 | `DEPLOY-027` |
| `xpr-trader:paper` | 模拟盘专用 | `DEPLOY-028` |
| `xpr-trader:live` | 实盘专用 | `DEPLOY-029` |

> **规则 `DEPLOY-030`**：生产环境禁止使用 `latest` 标签，必须使用精确版本号（依据 `AI-029` 禁止模糊引用）。

---

## 3. Docker Compose 编排

### 3.1 生产编排文件

```yaml
# docker-compose.prod.yml
version: "3.9"

services:
  xpr-trader:
    build:
      context: .
      dockerfile: Dockerfile
    image: xpr-trader:${VERSION}
    container_name: xpr-trader
    restart: unless-stopped
    env_file:
      - .env.prod
    secrets:
      - okx_api_key
      - okx_api_secret
      - okx_passphrase
      - db_password
      - redis_password
    volumes:
      - ./logs:/app/logs
      - ./config:/app/config:ro
    networks:
      - xpr-internal
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_healthy
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:9090/health"]
      interval: 30s
      timeout: 5s
      retries: 3
      start_period: 30s
    stop_grace_period: 30s
    deploy:
      resources:
        limits:
          cpus: "2.0"
          memory: 2G
        reservations:
          cpus: "0.5"
          memory: 512M

  xpr-dashboard:
    build:
      context: .
      dockerfile: Dockerfile.dashboard
    image: xpr-dashboard:${VERSION}
    container_name: xpr-dashboard
    restart: unless-stopped
    env_file:
      - .env.prod
    volumes:
      - ./logs:/app/logs
      - ./config:/app/config:ro
    networks:
      - xpr-internal
    depends_on:
      postgres:
        condition: service_healthy
      redis:
        condition: service_healthy
    healthcheck:
      test: ["CMD", "curl", "-f", "http://localhost:8080/health"]
      interval: 30s
      timeout: 5s
      retries: 3
    deploy:
      resources:
        limits:
          cpus: "1.0"
          memory: 512M

  postgres:
    image: postgres:15-alpine
    container_name: xpr-postgres
    restart: unless-stopped
    environment:
      POSTGRES_DB: xpr
      POSTGRES_USER: xpr
      POSTGRES_PASSWORD_FILE: /run/secrets/db_password
    secrets:
      - db_password
    volumes:
      - pg_data:/var/lib/postgresql/data
      - ./scripts/init-db.sql:/docker-entrypoint-initdb.d/init.sql:ro
    networks:
      - xpr-internal
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U xpr -d xpr"]
      interval: 10s
      timeout: 5s
      retries: 5

  redis:
    image: redis:7-alpine
    container_name: xpr-redis
    restart: unless-stopped
    command: redis-server --requirepass $(cat /run/secrets/redis_password) --appendonly yes
    secrets:
      - redis_password
    volumes:
      - redis_data:/data
    networks:
      - xpr-internal
    healthcheck:
      test: ["CMD", "redis-cli", "-a", "$(cat /run/secrets/redis_password)", "ping"]
      interval: 10s
      timeout: 5s
      retries: 5

  nginx:
    image: nginx:alpine
    container_name: xpr-nginx
    restart: unless-stopped
    ports:
      - "443:443"
      - "80:80"
    volumes:
      - ./nginx/nginx.conf:/etc/nginx/nginx.conf:ro
      - ./nginx/certs:/etc/nginx/certs:ro
    networks:
      - xpr-internal
    depends_on:
      - xpr-dashboard

secrets:
  okx_api_key:
    file: ./secrets/okx_api_key.txt
  okx_api_secret:
    file: ./secrets/okx_api_secret.txt
  okx_passphrase:
    file: ./secrets/okx_passphrase.txt
  db_password:
    file: ./secrets/db_password.txt
  redis_password:
    file: ./secrets/redis_password.txt

volumes:
  pg_data:
  redis_data:

networks:
  xpr-internal:
    driver: bridge
```

> **规则 `DEPLOY-040`**：所有服务配置 `restart: unless-stopped`，异常自动重启（依据 `TDS-161`）。

> **规则 `DEPLOY-041`**：敏感配置通过 Docker secrets 注入，不进入镜像、不进入环境变量明文（依据 `TDS-162`、决策 D4、`PRD-151`）。

> **规则 `DEPLOY-042`**：所有服务配置 healthcheck，依赖服务使用 `condition: service_healthy` 确保启动顺序（依据 `TDS-164`）。

> **规则 `DEPLOY-043`**：交易引擎配置 `stop_grace_period: 30s`，确保优雅停机有足够时间完成"停止策略→等待订单→对账→关闭连接"（依据 `TDS-043`）。

> **规则 `DEPLOY-044`**：所有服务配置资源限制（CPU + 内存），防止单容器耗尽宿主机资源。

> **规则 `DEPLOY-045`**：容器间通信使用 Docker 内部网络（`xpr-internal`），仅 nginx 暴露外部端口（依据 `ARCH-084`）。

> **规则 `DEPLOY-046`**：PostgreSQL 和 Redis 使用 Docker Volume 持久化数据（依据 `ARCH-082`）。

### 3.2 开发编排文件

```yaml
# docker-compose.dev.yml
version: "3.9"

services:
  postgres:
    image: postgres:15-alpine
    ports:
      - "5432:5432"
    environment:
      POSTGRES_DB: xpr_dev
      POSTGRES_USER: xpr
      POSTGRES_PASSWORD: xpr_dev_pass
    volumes:
      - pg_dev_data:/var/lib/postgresql/data

  redis:
    image: redis:7-alpine
    ports:
      - "6379:6379"
    volumes:
      - redis_dev_data:/data

volumes:
  pg_dev_data:
  redis_dev_data:
```

> **规则 `DEPLOY-050`**：开发环境仅启动 PostgreSQL + Redis，交易引擎本地直接运行（`python -m xpr.entry.main`），便于调试。

> **规则 `DEPLOY-051`**：开发环境使用弱密码，生产环境必须使用强密码 + Docker secrets（依据 `TDS-165`）。

> **规则 `DEPLOY-052`**：开发环境数据库与生产数据库物理隔离，不得共享数据卷（依据 `TDS-165`）。

---

## 4. 环境管理

### 4.1 四环境定义

| 环境 | 用途 | OKX 环境 | 编排文件 | 配置文件 | 规则 ID |
|------|------|---------|---------|---------|---------|
| `dev` | 本地开发 | 无连接 / mock | `docker-compose.dev.yml` | `config/dev.yaml` | `DEPLOY-060` |
| `test` | 自动化测试 | OKX demo（只读） | —（pytest 内启动） | `config/test.yaml` | `DEPLOY-061` |
| `paper` | 模拟盘 | OKX demo（交易） | `docker-compose.paper.yml` | `config/paper.yaml` | `DEPLOY-062` |
| `live` | 实盘 | OKX live（交易） | `docker-compose.prod.yml` | `config/live.yaml` | `DEPLOY-063` |

> **规则 `DEPLOY-064`**：每个环境使用独立的配置文件和凭证，物理隔离（依据 `TDS-165`）。dev/test 环境不得使用 live 凭证。

> **规则 `DEPLOY-065`**：paper 与 live 的 OKX 凭证存储在不同的 secrets 文件中，物理隔离（依据 `PRD-155`、`TDS-134`）。

> **规则 `DEPLOY-066`**：环境通过 `ENV` 环境变量指定（`dev`/`test`/`paper`/`live`），应用启动时读取并加载对应配置（依据 `TDS-130`）。

> **规则 `DEPLOY-067`**：`live` 环境启动时必须显式确认（启动脚本要求输入 `CONFIRM_LIVE` 环境变量为 `I_UNDERSTAND_THE_RISK`），防止误启动实盘（依据决策 D6）。

### 4.2 配置文件结构

```
config/
├── default.yaml          # 默认配置（所有环境共享）
├── dev.yaml              # 开发覆盖
├── test.yaml             # 测试覆盖
├── paper.yaml            # 模拟盘覆盖
└── live.yaml             # 实盘覆盖
```

```yaml
# config/default.yaml 示例
database:
  host: postgres
  port: 5432
  db_name: xpr
  pool_min: 5
  pool_max: 20

redis:
  host: redis
  port: 6379

okx:
  base_url: https://www.okx.com
  ws_url: wss://ws.okx.com:8443
  symbol: XRP-USDT-SWAP

risk:
  max_daily_loss_pct: 5.0
  max_drawdown_pct: 15.0
  circuit_breaker_threshold: 3

strategy:
  timeframe_fast: 15m
  timeframe_slow: 1H

logging:
  level: INFO
  format: json
  rotation:
    max_size_mb: 100
    backup_count: 30
```

```yaml
# config/live.yaml 覆盖示例
okx:
  base_url: https://www.okx.com
  ws_url: wss://ws.okx.com:8443

risk:
  max_daily_loss_pct: 3.0    # 实盘加严
  max_drawdown_pct: 10.0     # 实盘加严

logging:
  level: WARNING              # 实盘减少日志量
```

> **规则 `DEPLOY-068`**：配置按优先级覆盖：`default.yaml` < 环境配置文件 < 环境变量 < Docker secrets（依据 `TDS-130`）。

> **规则 `DEPLOY-069`**：`live` 环境的风控阈值必须比 `paper` 更严格（依据 `RISK-170`、决策 D6）。

---

## 5. 密钥管理

### 5.1 密钥清单

| 密钥 | 用途 | 存储方式 | 规则 ID |
|------|------|---------|---------|
| OKX API Key | OKX REST/WS 认证 | Docker secret / .env | `DEPLOY-080` |
| OKX API Secret | HMAC-SHA256 签名 | Docker secret / .env | `DEPLOY-081` |
| OKX Passphrase | OKX V5 口令 | Docker secret / .env | `DEPLOY-082` |
| DB Password | PostgreSQL 连接 | Docker secret | `DEPLOY-083` |
| Redis Password | Redis 认证 | Docker secret | `DEPLOY-084` |
| JWT Secret | Dashboard 认证 | Docker secret | `DEPLOY-085` |
| TLS Private Key | nginx HTTPS | 文件挂载（只读） | `DEPLOY-086` |

> **规则 `DEPLOY-087`**：所有密钥通过 `SecretProvider` 接口获取，当前实现为 `.env + Docker secrets`，未来可替换为 Vault 实现而不改业务代码（依据 `TDS-135`、决策 D4、`MASTER-010` 端口抽象）。

> **规则 `DEPLOY-088`**：密钥文件权限为 `0400`（仅 owner 可读），禁止 `0644` 或更高权限。

> **规则 `DEPLOY-089`**：密钥不得出现在以下位置：代码、Dockerfile、docker-compose.yml、日志、错误消息、Git 仓库（依据 `AI-029`、`PRD-151`、`TDS-133`）。

> **规则 `DEPLOY-090`**：`.env` 文件必须在 `.gitignore` 中，不得提交到 Git 仓库。提供 `.env.example` 作为模板（不含真实值）。

### 5.2 密钥轮换

> **规则 `DEPLOY-091`**：OKX API 密钥每 90 天轮换一次。轮换流程：
> 1. 在 OKX 创建新 API Key
> 2. 更新 Docker secrets 文件
> 3. 重启 `xpr-trader` 容器（`docker compose restart xpr-trader`）
> 4. 验证新密钥可用
> 5. 在 OKX 删除旧 API Key

> **规则 `DEPLOY-092`**：密钥轮换期间使用 Redis 分布式锁确保只有一个实例运行，避免新旧密钥混用（依据 `TDS-048`）。

---

## 6. 健康检查

### 6.1 健康检查端点

| 端点 | 方法 | 响应 | 规则 ID |
|------|------|------|---------|
| `/health` | GET | `{"status": "healthy"}` / `{"status": "unhealthy", "reason": "..."}` | `DEPLOY-100` |
| `/ready` | GET | `{"status": "ready"}` / `{"status": "not_ready"}` | `DEPLOY-101` |
| `/metrics` | GET | Prometheus 格式指标 | `DEPLOY-102` |

> **规则 `DEPLOY-103`**：健康检查 `/health` 验证以下组件可用性：
> - PostgreSQL 连接（`SELECT 1`）
> - Redis 连接（`PING`）
> - OKX WebSocket 连接状态
> - 主事件循环存活

> **规则 `DEPLOY-104`**：就绪检查 `/ready` 在应用完成启动序列（`TDS-042` 启动序列全部完成）后返回 `ready`，之前返回 `not_ready`。

> **规则 `DEPLOY-105`**：Docker healthcheck 使用 `/health` 端点，间隔 30 秒，超时 5 秒，连续 3 次失败标记为 unhealthy（依据 `TDS-164`）。

### 6.2 健康检查实现

```python
# entry/health.py

from fastapi import APIRouter, status
from fastapi.responses import JSONResponse
from infrastructure.di.container import DIContainer

router = APIRouter()

@router.get("/health")
async def health_check() -> JSONResponse:
    """健康检查：验证所有依赖组件可用。"""
    checks = {}
    overall = "healthy"

    # PostgreSQL
    try:
        db = DIContainer.get_db_session()
        await db.execute("SELECT 1")
        checks["postgres"] = "ok"
    except Exception as e:
        checks["postgres"] = f"error: {type(e).__name__}"
        overall = "unhealthy"

    # Redis
    try:
        redis = DIContainer.get_redis()
        await redis.ping()
        checks["redis"] = "ok"
    except Exception as e:
        checks["redis"] = f"error: {type(e).__name__}"
        overall = "unhealthy"

    # OKX WebSocket
    ws_client = DIContainer.get_ws_client()
    checks["okx_ws"] = "connected" if ws_client.is_connected() else "disconnected"
    if checks["okx_ws"] == "disconnected":
        overall = "unhealthy"

    http_status = status.HTTP_200_OK if overall == "healthy" else status.HTTP_503_SERVICE_UNAVAILABLE
    return JSONResponse(
        status_code=http_status,
        content={"status": overall, "checks": checks}
    )
```

> **规则 `DEPLOY-106`**：健康检查端点不要求认证，但 `/metrics` 端点要求认证或仅内部网络可访问。

---

## 7. 日志管理

### 7.1 日志输出

> **规则 `DEPLOY-110`**：日志同时输出到 stdout 和文件（依据 `ARCH-083`）。
> - stdout：Docker logs 采集
> - 文件：按 100MB + 按天轮转，保留 30 天（依据 `TDS-190`）

> **规则 `DEPLOY-111`**：日志格式为 JSON，含 `timestamp`/`level`/`module`/`trace_id`/上下文字段（依据 `TDS-190`）。

> **规则 `DEPLOY-112`**：日志目录通过 Volume 挂载（`./logs:/app/logs`），容器重启不丢失日志。

> **规则 `DEPLOY-113`**：敏感字段自动脱敏（API key/secret/passphrase/password/token），不得出现在日志中（依据 `TDS-192`、`PRD-154`）。

### 7.2 日志收集（可选）

```
容器 stdout
    │
    ▼
Docker logs driver (json-file)
    │
    ├── docker logs xpr-trader     # 直接查看
    └── (可选) Fluent Bit / Filebeat → Loki / ELK
```

> **规则 `DEPLOY-114`**：生产环境 Docker logs driver 配置 `max-size: 100m, max-file: 10`，防止单容器日志占满磁盘。

---

## 8. 数据持久化

### 8.1 Volume 规划

| Volume | 挂载点 | 用途 | 备份频率 | 规则 ID |
|--------|--------|------|---------|---------|
| `pg_data` | `/var/lib/postgresql/data` | PostgreSQL 数据 | 每日 02:00 | `DEPLOY-120` |
| `redis_data` | `/data` | Redis AOF 持久化 | 每日 02:30 | `DEPLOY-121` |
| `./logs` | `/app/logs` | 应用日志 | 不备份（轮转） | `DEPLOY-122` |
| `./config` | `/app/config` (ro) | 配置文件 | 每次变更 | `DEPLOY-123` |
| `./secrets` | `/run/secrets` | Docker secrets | 不备份 | `DEPLOY-124` |

> **规则 `DEPLOY-125`**：配置文件以只读方式挂载（`:ro`），容器内进程不得修改配置文件。

### 8.2 备份与恢复

```bash
# PostgreSQL 全量备份
docker exec xpr-postgres pg_dump -U xpr xpr | gzip > backups/pg_xpr_$(date +%Y%m%d_%H%M%S).sql.gz

# PostgreSQL 恢复
gunzip -c backups/pg_xpr_20260721_020000.sql.gz | docker exec -i xpr-postgres psql -U xpr -d xpr

# Redis 备份（RDB 快照）
docker exec xpr-redis redis-cli -a $REDIS_PASSWORD SAVE
docker cp xpr-redis:/data/dump.rdb backups/redis_$(date +%Y%m%d_%H%M%S).rdb
```

> **规则 `DEPLOY-126`**：PostgreSQL 全量备份每日 02:00 执行，保留 30 天（依据 `TDS-166`）。

> **规则 `DEPLOY-127`**：PostgreSQL WAL 归档实时启用，保留 7 天（依据 `TDS-167`）。

> **规则 `DEPLOY-128`**：备份脚本必须有恢复验证流程：恢复到临时实例 + 执行一致性检查 + 记录验证结果。

> **规则 `DEPLOY-129`**：回滚脚本随时可用（依据 `TDS-169`）。回滚操作必须记录审计日志（依据 `PRD-156`）。

---

## 9. 部署流程

### 9.1 首次部署

```
1. 准备宿主机（Docker + Docker Compose 安装）
2. 克隆代码仓库
3. 创建 secrets 文件（OKX/DB/Redis/JWT）
4. 创建 .env.prod 文件（ENV=live, VERSION=x.x.x）
5. 创建 TLS 证书（nginx/certs/）
6. docker compose -f docker-compose.prod.yml build
7. docker compose -f docker-compose.prod.yml up -d
8. 验证健康检查（curl http://localhost:8080/health）
9. 验证 OKX 连接（Dashboard 状态页）
10. 启动交易引擎（确认 ENV=live 后）
```

> **规则 `DEPLOY-130`**：首次部署必须有部署检查清单，逐项确认后启动交易。

### 9.2 更新部署

```
1. 构建新镜像（新版本号）
2. docker compose -f docker-compose.prod.yml build
3. docker compose -f docker-compose.prod.yml up -d xpr-trader  # 滚动更新交易引擎
4. 验证健康检查
5. 验证交易功能正常
6. 如异常 → 回滚（DEPLOY-134）
```

> **规则 `DEPLOY-131`**：更新部署采用滚动更新策略：先更新 `xpr-trader`，验证健康后再更新 `xpr-dashboard`。

> **规则 `DEPLOY-132`**：更新前必须备份当前镜像标签（`docker tag xpr-trader:current xpr-trader:rollback`），确保可回滚。

> **规则 `DEPLOY-133`**：更新部署期间使用 Redis 分布式锁确保交易引擎单实例运行（依据 `TDS-048`、`ARCH-085`）。

> **规则 `DEPLOY-134`**：回滚流程：
> 1. `docker compose -f docker-compose.prod.yml stop xpr-trader`
> 2. `docker tag xpr-trader:rollback xpr-trader:${VERSION}`
> 3. `docker compose -f docker-compose.prod.yml up -d xpr-trader`
> 4. 验证健康检查
> 5. 记录回滚审计日志

### 9.3 优雅停机

```
SIGTERM 信号
    │
    ▼
1. 停止策略引擎（不再开新仓）
2. 等待已有订单完成/超时撤单（最多 25 秒）
3. 最终仓位对账
4. 关闭 OKX WebSocket
5. 关闭 Redis / PostgreSQL 连接
6. 刷新日志
7. 退出
    │
    ▼ （超时 30 秒后）
SIGKILL（强制终止）
```

> **规则 `DEPLOY-135`**：优雅停机必须完成"停止策略→等待订单→对账→关闭连接"序列（依据 `TDS-043`）。Docker `stop_grace_period: 30s` 确保足够时间。

> **规则 `DEPLOY-136`**：`docker compose down` 前必须先 `docker compose stop xpr-trader` 并等待优雅停机完成。禁止直接 `kill` 交易引擎进程。

---

## 10. K8s 迁移预留

### 10.1 迁移策略

当前使用 Docker Compose（依据决策 D2）。架构预留 K8s 扩展，迁移路径如下：

| 组件 | Compose | K8s | 迁移复杂度 | 规则 ID |
|------|---------|-----|-----------|---------|
| 交易引擎 | 1 容器 | StatefulSet（1 replica） | 低 | `DEPLOY-140` |
| Dashboard | 1 容器 | Deployment + Service | 低 | `DEPLOY-141` |
| PostgreSQL | 1 容器 | StatefulSet + PVC | 中 | `DEPLOY-142` |
| Redis | 1 容器 | StatefulSet + PVC | 中 | `DEPLOY-143` |
| nginx | 1 容器 | Ingress Controller | 低 | `DEPLOY-144` |

> **规则 `DEPLOY-145`**：交易引擎设计为单实例运行（分布式锁防多实例，依据 `ARCH-085`）。K8s 扩展时使用 StatefulSet + leader election，不做水平扩展。

> **规则 `DEPLOY-146`**：Docker secrets → K8s Secrets；.env → K8s ConfigMap；Volume → PersistentVolumeClaim。迁移映射提前定义。

### 10.2 Helm Chart 结构预留

```
deploy/helm/
├── Chart.yaml
├── values.yaml
├── values-dev.yaml
├── values-paper.yaml
├── values-live.yaml
└── templates/
    ├── trader-statefulset.yaml
    ├── dashboard-deployment.yaml
    ├── postgres-statefulset.yaml
    ├── redis-statefulset.yaml
    ├── ingress.yaml
    ├── secrets.yaml
    └── configmap.yaml
```

> **规则 `DEPLOY-147`**：Helm chart 结构预留，M16（部署）Milestone 不实现，仅在 M18（优化）或后续迭代中按需启用。

> **规则 `DEPLOY-148`**：容器镜像保持 Compose/K8s 兼容（不依赖 Compose 特有功能），迁移时镜像不变，仅替换编排方式。

---

## 11. 网络安全

### 11.1 网络拓扑

```
外部网络：
  - OKX API（出站 HTTPS/WSS，端口 443）
  - Dashboard 用户（入站 HTTPS，端口 443 → nginx）

内部网络（Docker network: xpr-internal）：
  - xpr-trader → Redis:6379
  - xpr-trader → PostgreSQL:5432
  - xpr-dashboard → Redis:6379（只读缓存）
  - xpr-dashboard → PostgreSQL:5432（只读查询）
  - nginx → xpr-dashboard:8080
```

> **规则 `DEPLOY-150`**：交易引擎和 Dashboard 通过 Docker 内部网络通信，不经过外部网络（依据 `ARCH-084`）。

> **规则 `DEPLOY-151`**：PostgreSQL 和 Redis 不暴露外部端口，仅内部网络可访问。

> **规则 `DEPLOY-152`**：nginx 配置 TLS 1.2+（依据 `SEC-` 安全规范），禁用 HTTP/1.0 和弱密码套件。

> **规则 `DEPLOY-153`**：出站仅允许 OKX API 域名（`www.okx.com`/`ws.okx.com`），其他出站流量默认拒绝（生产环境防火墙规则）。

---

## 12. 合规对照清单

| 规则 ID | 规则内容 | 依据 | 验证方式 |
|---------|---------|------|---------|
| `DEPLOY-010` | Docker Compose 单机架构 | D2, TDS-029~032 | `docker-compose.prod.yml` 存在且可执行 |
| `DEPLOY-011` | 交易引擎与 Dashboard 独立容器 | ARCH-080 | Compose 文件定义独立 service |
| `DEPLOY-012` | 交易引擎不暴露外部端口 | ARCH-081 | Compose 文件无 `ports` 映射 |
| `DEPLOY-013` | nginx 反向代理 + TLS | — | nginx.conf 配置 TLS |
| `DEPLOY-019` | Dashboard 不直接访问 OKX API | ARCH-084 | 代码无 OKX import in dashboard |
| `DEPLOY-020` | 多阶段 Dockerfile | TDS-163 | Dockerfile 含 `AS builder` / `AS runtime` |
| `DEPLOY-021` | 非 root 用户运行 | — | Dockerfile 含 `USER xpr` |
| `DEPLOY-022` | tini 作为 PID 1 | TDS-043 | Dockerfile ENTRYPOINT 含 tini |
| `DEPLOY-030` | 生产禁止 latest 标签 | AI-029 | Compose 文件使用 `${VERSION}` |
| `DEPLOY-040` | restart: unless-stopped | TDS-161 | Compose 文件所有 service 配置 |
| `DEPLOY-041` | Docker secrets 注入密钥 | D4, TDS-162, PRD-151 | Compose 文件 `secrets:` 段 |
| `DEPLOY-042` | healthcheck 全配置 | TDS-164 | Compose 文件所有 service 含 healthcheck |
| `DEPLOY-043` | stop_grace_period: 30s | TDS-043 | Compose 文件 xpr-trader 配置 |
| `DEPLOY-044` | 资源限制 | — | Compose 文件 `deploy.resources` |
| `DEPLOY-064` | 环境物理隔离 | TDS-165 | 独立配置文件 + 独立 secrets |
| `DEPLOY-065` | paper/live 凭证隔离 | PRD-155, TDS-134 | 独立 secrets 文件 |
| `DEPLOY-067` | live 启动确认 | D6 | 启动脚本检查 `CONFIRM_LIVE` |
| `DEPLOY-069` | live 风控加严 | RISK-170, D6 | live.yaml 阈值 < paper.yaml |
| `DEPLOY-087` | SecretProvider 抽象 | TDS-135, D4, MASTER-010 | `SecretProvider` 接口存在 |
| `DEPLOY-089` | 密钥不落盘 | AI-029, PRD-151, TDS-133 | Grep 代码无硬编码密钥 |
| `DEPLOY-090` | .env 在 .gitignore | — | `.gitignore` 含 `.env` |
| `DEPLOY-103` | /health 检查 4 组件 | — | curl /health 返回各组件状态 |
| `DEPLOY-113` | 日志脱敏 | TDS-192, PRD-154 | 日志无明文密钥 |
| `DEPLOY-126` | PG 每日备份 | TDS-166 | cron 脚本存在 |
| `DEPLOY-128` | 备份恢复验证 | — | 验证脚本 + 日志 |
| `DEPLOY-134` | 回滚流程可用 | TDS-169 | 回滚脚本存在 + 审计日志 |
| `DEPLOY-135` | 优雅停机序列 | TDS-043 | 代码实现 SIGTERM handler |
| `DEPLOY-145` | 交易引擎单实例 | ARCH-085 | Redis 分布式锁代码 |
| `DEPLOY-150` | 内部网络通信 | ARCH-084 | Compose 网络配置 |
| `DEPLOY-153` | 出站仅 OKX | — | 防火墙规则文档 |

---

*本文件定义"怎么部署"。技术设计见 `02_TECHNICAL_DESIGN.md`，架构设计见 `03_SYSTEM_ARCHITECTURE.md`，安全规范见 `14_SECURITY_STANDARD.md`，CI/CD 流水线见 `15_CI_CD_STANDARD.md`。*
