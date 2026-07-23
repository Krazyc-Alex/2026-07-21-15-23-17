# 14_SECURITY_STANDARD — 安全规范

> **本文件定义 XPR 量化交易平台的安全架构、密钥管理、网络传输安全、认证授权、输入验证、日志脱敏、依赖安全与应急响应。**
>
> 前置文件：`XPR_MASTER_SPEC.md`、`00_AI_DEVELOPMENT_SPEC.md`（第 2 节红线）、`01_PROJECT_REQUIREMENTS.md`（第 3.3 节）
>
> **优先级**：4（依据 `MASTER-000` 第 7 节，仅次于 MASTER/AI/RISK）

---

## 文档元信息

| 项目 | 值 |
|------|-----|
| 文件 ID | `SEC-000` |
| 版本 | 1.0.0 |
| 状态 | ACTIVE |
| 最后更新 | 2026-07-21 |
| 优先级 | 4（依据 `MASTER-000` 第 7 节） |

---

## 1. 安全架构总览

### 1.1 安全分层

```
┌─────────────────────────────────────────────────────┐
│  外部网络（互联网）                                    │
│  ── TLS 1.2+ 加密传输 ──                             │
├─────────────────────────────────────────────────────┤
│  nginx（反向代理 + TLS 终止 + 限流）                  │
├─────────────────────────────────────────────────────┤
│  Dashboard API（JWT 认证 + RBAC 授权）               │
├─────────────────────────────────────────────────────┤
│  内部网络（Docker network: xpr-internal）             │
│  ── 交易引擎 ↔ PostgreSQL ↔ Redis ──                │
├─────────────────────────────────────────────────────┤
│  密钥层（Docker secrets / SecretProvider）            │
│  ── 密钥不落盘、不日志、不代码 ──                     │
├─────────────────────────────────────────────────────┤
│  OKX API（出站 HTTPS/WSS + HMAC-SHA256 签名）        │
└─────────────────────────────────────────────────────┘
```

> **规则 `SEC-010`**：安全设计遵循纵深防御原则——每一层都有独立的安全措施，单层失效不导致系统被攻破。

> **规则 `SEC-011`**：安全优先于功能（依据 `AI-011`）。当安全与功能/性能冲突时，选择安全。

> **规则 `SEC-012`**：所有安全相关代码必须经过 Security Review 角色（`AI-102`）审查，审查清单包括：无硬编码密钥、API 签名正确、输入校验完整、日志不含敏感信息。

### 1.2 威胁模型

| 威胁 | 风险 | 防护措施 | 规则 ID |
|------|------|---------|---------|
| API 密钥泄露 | 资金被盗 | Docker secrets + 不日志 + 不代码 | `SEC-020` |
| 中间人攻击 | 数据篡改 | TLS 1.2+ + 证书校验 | `SEC-021` |
| 重放攻击 | 重复下单 | 时间戳 + clOrdId 幂等 + 签名 | `SEC-022` |
| SQL 注入 | 数据泄露 | 参数化查询 + ORM | `SEC-023` |
| 未授权访问 | 误操作 | JWT 认证 + RBAC 授权 | `SEC-024` |
| 日志泄露密钥 | 密钥暴露 | 自动脱敏过滤器 | `SEC-025` |
| 依赖漏洞 | 已知 CVE 利用 | pip-audit + safety 定期扫描 | `SEC-026` |
| 容器逃逸 | 宿主机被攻破 | 非 root + 只读 fs + 资源限制 | `SEC-027` |
| 暴力破解 | Dashboard 被入侵 | 限流 + 失败锁定 | `SEC-028` |
| 内部威胁 | 误操作/恶意操作 | 审计日志 + 二次确认 | `SEC-029` |

---

## 2. 密钥管理

### 2.1 密钥清单与存储

| 密钥 | 用途 | 存储方式 | 轮换周期 | 规则 ID |
|------|------|---------|---------|---------|
| OKX API Key | OKX 认证 | Docker secret | 90 天 | `SEC-030` |
| OKX API Secret | HMAC-SHA256 签名 | Docker secret | 90 天 | `SEC-031` |
| OKX Passphrase | OKX V5 口令 | Docker secret | 90 天 | `SEC-032` |
| DB Password | PostgreSQL 连接 | Docker secret | 180 天 | `SEC-033` |
| Redis Password | Redis 认证 | Docker secret | 180 天 | `SEC-034` |
| JWT Secret | Dashboard 认证 | Docker secret | 90 天 | `SEC-035` |
| TLS Private Key | HTTPS | 文件（0400 权限） | 365 天 | `SEC-036` |

> **规则 `SEC-037`**：所有密钥通过 `SecretProvider` 接口获取，当前实现为 `.env + Docker secrets`，未来可替换为 Vault 实现而不改业务代码（依据 `TDS-135`、决策 D4、`MASTER-010`）。

> **规则 `SEC-038`**：密钥文件权限为 `0400`（仅 owner 可读），禁止 `0644` 或更高权限。

> **规则 `SEC-039`**：密钥不得出现在以下任何位置（依据 `AI-029`、`PRD-151`、`TDS-133`）：
> - 源代码
> - Dockerfile
> - docker-compose.yml
> - 日志文件
> - 错误消息 / 异常堆栈
> - Git 仓库（包括 commit history）
> - 环境变量明文（必须通过 Docker secrets 注入）
> - 镜像层

> **规则 `SEC-040`**：`.env` 文件必须在 `.gitignore` 中。提供 `.env.example` 作为模板（不含真实值）。CI 中检查 `.env` 不被提交。

> **规则 `SEC-041`**：paper 与 live 的 OKX 凭证存储在不同的 secrets 文件中，物理隔离（依据 `PRD-155`、`TDS-134`）。

### 2.2 SecretProvider 接口

```python
# ports/secret_provider.py

from abc import ABC, abstractmethod

class SecretProvider(ABC):
    """密钥提供者端口：抽象密钥获取方式。"""

    @abstractmethod
    async def get_secret(self, key: str) -> str:
        """获取密钥值。密钥不出现在返回值的日志中。"""
        ...


# infrastructure/secrets/env_secret_provider.py

class EnvSecretProvider(SecretProvider):
    """从环境变量 / Docker secrets 读取密钥。"""

    async def get_secret(self, key: str) -> str:
        value = os.environ.get(key)
        if value is None:
            # 尝试 Docker secrets 文件
            secret_path = Path(f"/run/secrets/{key}")
            if secret_path.exists():
                value = secret_path.read_text().strip()
        if value is None:
            raise SecretNotFoundError(f"密钥 {key} 未找到")
        return value


# infrastructure/secrets/vault_secret_provider.py（预留）

class VaultSecretProvider(SecretProvider):
    """从 HashiCorp Vault 读取密钥（未来实现）。"""
    ...
```

> **规则 `SEC-042`**：`SecretProvider` 接口定义在 `ports/` 目录，不含技术细节（依据 `ARCH-053`）。切换密钥源（.env → Vault）只需替换实现，不改业务代码。

### 2.3 密钥轮换

> **规则 `SEC-043`**：OKX API 密钥每 90 天轮换一次（依据 `DEPLOY-091`）。轮换流程：
> 1. 在 OKX 创建新 API Key（旧 Key 保留）
> 2. 更新 Docker secrets 文件
> 3. 重启 `xpr-trader` 容器
> 4. 验证新密钥可用（健康检查 + 小额测试单）
> 5. 在 OKX 删除旧 API Key

> **规则 `SEC-044`**：密钥轮换期间使用 Redis 分布式锁确保只有一个实例运行（依据 `TDS-048`），避免新旧密钥混用。

> **规则 `SEC-045`**：密钥轮换操作必须记录审计日志（操作人、时间、旧 Key 末 4 位、新 Key 末 4 位，依据 `PRD-156`）。

---

## 3. 网络传输安全

### 3.1 TLS 配置

> **规则 `SEC-050`**：所有外部网络通信必须使用 TLS 1.2+ 加密（依据 `PRD-153` 防重放要求）。

> **规则 `SEC-051`**：nginx TLS 配置：
> - 协议：TLS 1.2 + TLS 1.3（禁用 TLS 1.0/1.1）
> - 密码套件：仅强密码（AES-GCM, ChaCha20-Poly1305）
> - HSTS：启用（`max-age=31536000; includeSubDomains`）
> - 证书：Let's Encrypt 或商业证书

```nginx
# nginx/nginx.conf
server {
    listen 443 ssl http2;
    server_name xpr.example.com;

    ssl_certificate /etc/nginx/certs/fullchain.pem;
    ssl_certificate_key /etc/nginx/certs/privkey.pem;
    ssl_protocols TLSv1.2 TLSv1.3;
    ssl_ciphers ECDHE-ECDSA-AES128-GCM-SHA256:ECDHE-RSA-AES128-GCM-SHA256:ECDHE-ECDSA-CHACHA20-POLY1305:ECDHE-RSA-CHACHA20-POLY1305;
    ssl_prefer_server_ciphers off;
    add_header Strict-Transport-Security "max-age=31536000; includeSubDomains" always;

    location / {
        proxy_pass http://xpr-dashboard:8080;
        proxy_set_header Host $host;
        proxy_set_header X-Real-IP $remote_addr;
    }

    location /ws {
        proxy_pass http://xpr-dashboard:8080;
        proxy_http_version 1.1;
        proxy_set_header Upgrade $http_upgrade;
        proxy_set_header Connection "upgrade";
    }
}

server {
    listen 80;
    server_name xpr.example.com;
    return 301 https://$server_name$request_uri;
}
```

> **规则 `SEC-052`**：OKX API 通信使用 HTTPS（`https://www.okx.com`）和 WSS（`wss://ws.okx.com:8443`），禁止 HTTP/WS（依据 `MASTER-021`）。

> **规则 `SEC-053`**：内部网络（Docker network）通信可不加密（同一 Docker host），但 PostgreSQL 和 Redis 必须配置密码认证。

### 3.2 请求限流

> **规则 `SEC-054`**：nginx 配置请求限流，防止暴力破解和 DDoS：
> - API 请求：10 req/s per IP
> - 登录请求：5 req/min per IP
> - 超限返回 429

---

## 4. 认证与授权

### 4.1 Dashboard 认证

> **规则 `SEC-060`**：Dashboard 所有 API 端点（除 `/health` 和 `/ready`）必须经过 JWT 认证。

```python
# entry/auth.py

from fastapi import Depends, HTTPException, status
from fastapi.security import HTTPBearer, HTTPAuthorizationCredentials
import jwt

security = HTTPBearer()

async def verify_token(
    credentials: HTTPAuthorizationCredentials = Depends(security)
) -> User:
    """验证 JWT token。"""
    try:
        payload = jwt.decode(
            credentials.credentials,
            key=await secret_provider.get_secret("JWT_SECRET"),
            algorithms=["HS256"],
        )
        return User(
            id=payload["sub"],
            username=payload["username"],
            role=payload["role"],
        )
    except jwt.ExpiredSignatureError:
        raise HTTPException(status_code=401, detail="Token expired")
    except jwt.InvalidTokenError:
        raise HTTPException(status_code=401, detail="Invalid token")
```

> **规则 `SEC-061`**：JWT token 有效期 1 小时，refresh token 有效期 7 天。token 过期后必须重新认证。

> **规则 `SEC-062`**：登录密码使用 bcrypt 哈希存储（cost factor ≥ 12），禁止明文存储。

> **规则 `SEC-063`**：登录失败 5 次后锁定账户 15 分钟（依据 `SEC-028` 防暴力破解）。

### 4.2 RBAC 授权

| 角色 | 权限 | 规则 ID |
|------|------|---------|
| `viewer` | 查看 Dashboard（只读） | `SEC-064` |
| `operator` | 查看 + 启动/停止策略 + 手动撤单 | `SEC-065` |
| `admin` | 全部权限 + 修改配置 + 紧急平仓 | `SEC-066` |

> **规则 `SEC-067`**：每个 API 端点必须声明所需角色（`@requires_role("admin")`）。角色不足返回 403。

> **规则 `SEC-068`**：以下操作需要二次确认（输入密码或 TOTP）：
> - 紧急平仓
> - 修改风控参数
> - 切换 live/paper 模式
> - 修改用户角色

> **规则 `SEC-069`**：所有手动操作（启动/停止/紧急平仓/参数修改）必须记录审计日志（操作人、时间、操作内容、IP，依据 `PRD-156`）。

---

## 5. 输入验证与注入防护

### 5.1 输入验证

> **规则 `SEC-070`**：所有外部输入（API 请求参数、OKX 推送数据、配置文件）必须经过验证后才可使用。

> **规则 `SEC-071`**：API 请求参数使用 Pydantic 模型验证（依据 `TDS-013`），自动拒绝非法类型/范围。

```python
from pydantic import BaseModel, Field, validator

class OrderRequestDTO(BaseModel):
    """下单请求 DTO。"""
    symbol: str = Field(..., pattern=r"^[A-Z]+-USDT-SWAP$")
    side: str = Field(..., pattern=r"^(buy|sell)$")
    size: Decimal = Field(..., gt=0, le=10000)
    price: Decimal = Field(..., gt=0)
    order_type: str = Field(..., pattern=r"^(limit|market)$")

    @validator("size")
    def validate_size_precision(cls, v: Decimal) -> Decimal:
        """数量精度校验（XRP-USDT-SWAP: 1 张 = 10 XRP）。"""
        if v % Decimal("1") != 0:
            raise ValueError("数量必须为整数（张）")
        return v
```

> **规则 `SEC-072`**：OKX 推送数据必须校验字段完整性和值合法性后才能进入业务逻辑（依据 `OKX-180` 消息完整性）。

### 5.2 SQL 注入防护

> **规则 `SEC-073`**：所有数据库查询使用 SQLAlchemy 2.0 ORM 或参数化查询，禁止字符串拼接 SQL（依据 `SEC-023`）。

```python
# 正确：参数化查询
result = await session.execute(
    select(Order).where(Order.cl_ord_id == order_id)
)

# 错误：字符串拼接（SQL 注入风险）
result = await session.execute(
    text(f"SELECT * FROM orders WHERE cl_ord_id = '{order_id}'")
)
```

> **规则 `SEC-074`**：CI 中使用 `bandit` 静态分析工具检测潜在 SQL 注入和其他安全漏洞。

### 5.3 命令注入防护

> **规则 `SEC-075`**：禁止使用 `os.system()` / `subprocess.run(shell=True)`。必须使用 `subprocess.run(shell=False)` + 参数列表。

> **规则 `SEC-076`**：禁止 `eval()` / `exec()` / `pickle.loads()` 处理外部输入。

---

## 6. OKX 签名安全

### 6.1 签名实现

> **规则 `SEC-080`**：OKX API 签名使用 HMAC-SHA256，签名内容为 `timestamp + method + path + body`（依据 `TDS-061`、`OKX-010`）。

```python
# infrastructure/okx/signer.py

import hashlib
import hmac
import base64

class OKXSigner:
    """OKX API 签名器。"""

    def __init__(self, api_secret: str):
        self._secret = api_secret

    def generate(self, timestamp: str, method: str, path: str, body: str = "") -> str:
        """生成 HMAC-SHA256 签名。

        Args:
            timestamp: ISO 8601 时间戳
            method: HTTP 方法（GET/POST/DELETE）
            path: 请求路径（含 query string）
            body: 请求体（GET 为空）

        Returns:
            Base64 编码的签名
        """
        message = f"{timestamp}{method.upper()}{path}{body}"
        mac = hmac.new(
            key=self._secret.encode("utf-8"),
            msg=message.encode("utf-8"),
            digestmod=hashlib.sha256,
        )
        return base64.b64encode(mac.digest()).decode("utf-8")
```

> **规则 `SEC-081`**：签名密钥（API Secret）从 `SecretProvider` 获取，不缓存在内存超过当前请求生命周期（使用后立即清除引用）。

> **规则 `SEC-082`**：签名验证测试使用 OKX 官方测试向量，确保实现正确（依据 `TDS-061`、`TEST-073`）。

### 6.2 防重放攻击

> **规则 `SEC-083`**：每个 OKX API 请求包含时间戳，时间偏差超过 30 秒的请求被拒绝（依据 `PRD-153`）。

> **规则 `SEC-084`**：下单请求必须包含 `clOrdId`（客户端订单 ID），确保幂等性。相同 `clOrdId` 的重复请求不产生重复订单（依据 `PRD-191`、`OKX-080`）。

> **规则 `SEC-085`**：`clOrdId` 格式：`xpr-{date}-{sequence}`（如 `xpr-20260721-001`），唯一且可追溯。

---

## 7. 日志脱敏

### 7.1 脱敏过滤器

> **规则 `SEC-090`**：日志输出前经过脱敏过滤器，自动屏蔽敏感字段（依据 `TDS-192`、`PRD-154`、`AI-023`）。

| 敏感字段 | 脱敏方式 | 规则 ID |
|---------|---------|---------|
| API Key | 仅显示末 4 位（`****abcd`） | `SEC-091` |
| API Secret | 完全屏蔽（`******`） | `SEC-092` |
| Passphrase | 完全屏蔽（`******`） | `SEC-093` |
| DB Password | 完全屏蔽（`******`） | `SEC-094` |
| Redis Password | 完全屏蔽（`******`） | `SEC-095` |
| JWT Token | 仅显示末 4 位（`****abcd`） | `SEC-096` |
| 请求头 Authorization | 完全屏蔽（`******`） | `SEC-097` |

```python
# infrastructure/logging/sanitizer.py

import re
import logging

SENSITIVE_PATTERNS = {
    "api_key": re.compile(r'(api[_-]?key["\s:=]+)([A-Za-z0-9-]{8,})', re.IGNORECASE),
    "api_secret": re.compile(r'(api[_-]?secret["\s:=]+)([A-Za-z0-9]+)', re.IGNORECASE),
    "passphrase": re.compile(r'(passphrase["\s:=]+)([^\s]+)', re.IGNORECASE),
    "password": re.compile(r'(password["\s:=]+)([^\s]+)', re.IGNORECASE),
    "token": re.compile(r'(token["\s:=]+)([A-Za-z0-9._-]+)', re.IGNORECASE),
}

class SensitiveDataFilter(logging.Filter):
    """日志脱敏过滤器。"""

    def filter(self, record: logging.LogRecord) -> bool:
        msg = str(record.msg)
        for name, pattern in SENSITIVE_PATTERNS.items():
            msg = pattern.sub(r'\1******', msg)
        record.msg = msg
        return True
```

> **规则 `SEC-098`**：异常堆栈中的敏感信息也必须脱敏。异常消息中不得包含密钥值。

> **规则 `SEC-099`**：CI 中检查日志输出代码，确保无明文密钥输出（`grep -r "api_key\|api_secret\|passphrase" --include="*.py"` 排除注释和变量名）。

---

## 8. 依赖安全

### 8.1 依赖扫描

> **规则 `SEC-100`**：CI 中使用 `pip-audit` 和 `safety` 扫描 Python 依赖的已知漏洞（CVE）。

```yaml
# .github/workflows/security.yml（片段）
- name: pip-audit
  run: |
    pip install pip-audit
    pip-audit --strict --desc

- name: safety
  run: |
    pip install safety
    safety check --full-report
```

> **规则 `SEC-101`**：发现高危 CVE（CVSS ≥ 7.0）时 CI 构建失败，必须升级依赖后重新提交。

> **规则 `SEC-102`**：依赖升级在独立 PR 中进行，不与功能变更混合。升级后必须运行全量测试。

### 8.2 依赖锁定

> **规则 `SEC-103`**：依赖版本锁定在 `poetry.lock` 中，确保可复现构建（依据 `AI-131`、`DEPLOY-024`）。

> **规则 `SEC-104`**：禁止安装未在 `pyproject.toml` 中声明的依赖。CI 检查 `poetry.lock` 与 `pyproject.toml` 一致。

---

## 9. 容器安全

### 9.1 容器加固

> **规则 `SEC-110`**：容器以非 root 用户运行（依据 `DEPLOY-021`）。

> **规则 `SEC-111`**：容器文件系统设为只读（`read_only: true`），仅日志目录可写。

```yaml
# docker-compose.prod.yml（安全加固）
services:
  xpr-trader:
    read_only: true
    tmpfs:
      - /tmp
    volumes:
      - ./logs:/app/logs    # 唯一可写目录
    security_opt:
      - no-new-privileges:true
    cap_drop:
      - ALL
    deploy:
      resources:
        limits:
          cpus: "2.0"
          memory: 2G
```

> **规则 `SEC-112`**：容器丢弃所有 Linux capabilities（`cap_drop: ALL`），仅保留必要权限。

> **规则 `SEC-113`**：容器设置 `no-new-privileges`，防止权限提升攻击。

> **规则 `SEC-114`**：基础镜像定期更新，CI 中使用 `trivy` 扫描镜像漏洞。

### 9.2 镜像安全

> **规则 `SEC-115`**：Docker 镜像不包含密钥（依据 `TDS-162`、`DEPLOY-041`）。密钥在运行时通过 Docker secrets 注入。

> **规则 `SEC-116`**：Docker 镜像使用多阶段构建，最终镜像不含编译工具和源代码（依据 `DEPLOY-020`）。

> **规则 `SEC-117`**：禁止使用 `:latest` 标签（依据 `DEPLOY-030`），必须使用精确版本号。

---

## 10. 审计日志

### 10.1 审计日志内容

> **规则 `SEC-120`**：以下操作必须记录审计日志（依据 `PRD-156`）：

| 操作 | 日志内容 | 级别 | 规则 ID |
|------|---------|------|---------|
| 用户登录 | 用户名、IP、时间、成功/失败 | INFO | `SEC-121` |
| 用户登出 | 用户名、时间 | INFO | `SEC-122` |
| 策略启动/停止 | 用户、时间、策略名、模式 | WARNING | `SEC-123` |
| 紧急平仓 | 用户、时间、仓位快照、执行结果 | CRITICAL | `SEC-124` |
| 风控参数修改 | 用户、时间、参数名、旧值、新值 | WARNING | `SEC-125` |
| 模式切换 | 用户、时间、旧模式、新模式 | CRITICAL | `SEC-126` |
| 密钥轮换 | 用户、时间、密钥名、旧末4位、新末4位 | WARNING | `SEC-127` |
| 配置变更 | 用户、时间、配置项、旧值、新值 | INFO | `SEC-128` |
| 失败操作 | 用户、时间、操作、失败原因 | ERROR | `SEC-129` |

> **规则 `SEC-130`**：审计日志独立存储（`logs/audit.log`），不可篡改（追加模式，禁止覆盖）。

> **规则 `SEC-131`**：审计日志保留 365 天，超期归档。

> **规则 `SEC-132`**：审计日志不经过脱敏过滤器（需记录完整操作内容），但密钥值仍需脱敏。

---

## 11. 应急响应

### 11.1 安全事件分级

| 级别 | 描述 | 响应时间 | 规则 ID |
|------|------|---------|---------|
| P0 | 资金安全事件（密钥泄露/异常亏损） | 立即 | `SEC-140` |
| P1 | 安全漏洞被利用（未授权访问/注入） | 1 小时内 | `SEC-141` |
| P2 | 安全漏洞未利用（CVE 发现） | 24 小时内 | `SEC-142` |
| P3 | 安全加固建议 | 一周内 | `SEC-143` |

### 11.2 P0 应急流程

> **规则 `SEC-144`**：P0 级安全事件（如密钥泄露）应急流程：
> 1. **立即停止交易**：触发紧急停止（`RISK-120`~`RISK-125`），平仓 + 禁开仓
> 2. **撤销泄露密钥**：在 OKX 删除泄露的 API Key
> 3. **创建新密钥**：在 OKX 创建新 API Key
> 4. **更新 secrets 文件**：替换 Docker secrets
> 5. **重启容器**：`docker compose restart xpr-trader`
> 6. **审查审计日志**：确认泄露期间的操作是否合法
> 7. **资金对账**：与 OKX 核对余额和仓位
> 8. **记录事件报告**：时间线、影响范围、根因、改进措施

> **规则 `SEC-145`**：P0 事件必须通知项目所有者，由人工决策是否恢复交易（依据 `AI-154` 怀疑资金损失时停止）。

> **规则 `SEC-146`**：P0 事件后必须进行安全审查，确认根因并修复后才可恢复交易。

---

## 12. 合规对照清单

| 规则 ID | 规则内容 | 依据 | 验证方式 |
|---------|---------|------|---------|
| `SEC-010` | 纵深防御 | — | 架构审查 |
| `SEC-011` | 安全优先 | AI-011 | 代码审查 |
| `SEC-012` | 安全代码 Security Review | AI-102 | 审查流水线 |
| `SEC-020` | API 密钥保护 | PRD-151 | Docker secrets 配置 |
| `SEC-029` | 内部威胁防护 | PRD-156 | 审计日志 |
| `SEC-037` | SecretProvider 抽象 | TDS-135, D4, MASTER-010 | 接口存在 |
| `SEC-039` | 密钥不落盘 | AI-029, PRD-151, TDS-133 | Grep 代码/日志/镜像 |
| `SEC-040` | .env 在 .gitignore | — | `.gitignore` 检查 |
| `SEC-041` | paper/live 凭证隔离 | PRD-155, TDS-134 | 独立 secrets 文件 |
| `SEC-042` | SecretProvider 在 ports/ | ARCH-053 | 文件位置检查 |
| `SEC-043` | 密钥 90 天轮换 | DEPLOY-091 | 轮换记录 |
| `SEC-050` | TLS 1.2+ | PRD-153 | nginx 配置 |
| `SEC-052` | OKX 通信 HTTPS/WSS | MASTER-021 | 代码 URL 检查 |
| `SEC-054` | nginx 限流 | SEC-028 | nginx.conf 检查 |
| `SEC-060` | JWT 认证 | — | API 端点检查 |
| `SEC-062` | bcrypt 密码哈希 | — | 代码审查 |
| `SEC-063` | 登录失败锁定 | SEC-028 | 代码审查 |
| `SEC-068` | 危险操作二次确认 | — | 代码审查 |
| `SEC-069` | 手动操作审计日志 | PRD-156 | 审计日志检查 |
| `SEC-070` | 输入验证 | — | Pydantic 模型检查 |
| `SEC-073` | 参数化查询 | SEC-023 | bandit 扫描 |
| `SEC-074` | bandit 静态分析 | — | CI 配置 |
| `SEC-075` | 禁止 shell=True | — | bandit 扫描 |
| `SEC-076` | 禁止 eval/exec/pickle | — | bandit 扫描 |
| `SEC-080` | HMAC-SHA256 签名 | TDS-061, OKX-010 | 签名测试 |
| `SEC-082` | 签名测试向量 | TDS-061, TEST-073 | 测试通过 |
| `SEC-083` | 时间戳防重放 | PRD-153 | 代码审查 |
| `SEC-084` | clOrdId 幂等 | PRD-191, OKX-080 | 幂等测试 |
| `SEC-090` | 日志脱敏过滤器 | TDS-192, PRD-154 | 日志检查 |
| `SEC-098` | 异常脱敏 | — | 异常消息检查 |
| `SEC-099` | CI 检查明文密钥 | — | CI 脚本 |
| `SEC-100` | pip-audit + safety | — | CI 配置 |
| `SEC-101` | 高危 CVE 阻断 | — | CI 构建失败 |
| `SEC-103` | poetry.lock 锁定 | AI-131 | lock 文件存在 |
| `SEC-110` | 非 root 运行 | DEPLOY-021 | Dockerfile 检查 |
| `SEC-111` | 只读文件系统 | — | Compose 检查 |
| `SEC-112` | cap_drop ALL | — | Compose 检查 |
| `SEC-115` | 镜像不含密钥 | TDS-162, DEPLOY-041 | 镜像扫描 |
| `SEC-120` | 审计日志 | PRD-156 | 审计日志存在 |
| `SEC-130` | 审计日志不可篡改 | — | 追加模式检查 |
| `SEC-144` | P0 应急流程 | AI-154 | 流程文档存在 |
| `SEC-145` | P0 人工决策 | AI-154 | 流程文档 |

---

*本文件定义"怎么保护"。部署规范见 `12_DEPLOYMENT_STANDARD.md`，OKX 签名见 `08_OKX_API_STANDARD.md`，API 认证见 `07_API_STANDARD.md`，CI/CD 安全扫描见 `15_CI_CD_STANDARD.md`。*
