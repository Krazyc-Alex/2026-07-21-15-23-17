# 08_OKX_API_STANDARD — OKX API 接入规范

> **本文件定义 XPR 量化交易平台与 OKX 交易所的全部对接规范——V5 REST/WS 协议、签名、限频、频道订阅、XRP-USDT-SWAP 专属参数、错误码处理、重连与状态恢复、消息完整性保证。**
>
> OKX 适配器（`adapters/okx/`）是本文件的唯一落地实现，实现 `OrderPort`、`MarketDataPort`、`AccountPort` 三个端口接口（依据 `ARCH-040`~`ARCH-046`、`MASTER-026`）。
>
> 前置文件：`XPR_MASTER_SPEC.md`、`00_AI_DEVELOPMENT_SPEC.md`、`01_PROJECT_REQUIREMENTS.md`、`02_TECHNICAL_DESIGN.md`、`03_SYSTEM_ARCHITECTURE.md`

---

## 文档元信息

| 项目 | 值 |
|------|-----|
| 文件 ID | `OKX-000` |
| 版本 | 1.0.0 |
| 状态 | ACTIVE |
| 最后更新 | 2026-07-21 |
| 优先级 | 仅次于 `MASTER-000`、`AI-000`、`RISK-000`、`SEC-000` |
| 适用范围 | OKX V5 REST API + WebSocket（公有/私有频道） |

> **规则 `OKX-001`**：本系统使用 OKX V5 API（依据 `MASTER-021`）。原生 OKX V5 优先，CCXT 仅作为降级备用，且备用路径必须独立测试（依据 `MASTER-026`）。

---

## 1. OKX V5 API 概述

### 1.1 端点与环境

| 环境 | 基础域名 | 用途 | 规则 ID |
|------|---------|------|---------|
| 实盘（live） | `https://www.okx.com` | 真实资金交易 | `OKX-010` |
| 模拟盘（demo） | `https://www.okx.com`（header `x-simulated-trading: 1`） | 模拟环境交易 | `OKX-011` |
| WebSocket 实盘公有 | `wss://ws.okx.com:8443/ws/v5/public` | 公有频道行情 | `OKX-012` |
| WebSocket 实盘私有 | `wss://ws.okx.com:8443/ws/v5/private` | 私有频道账户/订单 | `OKX-013` |
| WebSocket 模拟公有 | `wss://wspap.okx.com:8443/ws/v5/public?brokerId=9999` | 模拟公有频道 | `OKX-014` |
| WebSocket 模拟私有 | `wss://wspap.okx.com:8443/ws/v5/private?brokerId=9999` | 模拟私有频道 | `OKX-015` |

> **规则 `OKX-016`**：实盘与模拟环境凭证物理隔离，不可混用（依据 `PRD-107`、`PRD-155`、`TDS-134`）。环境由配置 `env` 字段决定，DI 容器注入对应端点（依据 `ARCH-066`）。

> **规则 `OKX-017`**：所有 OKX 接口调用必须经过 `OKXRestClient` 或 `OKXWebSocketClient` 封装。禁止在适配器外直接构造 HTTP/WS 请求调用 OKX。

### 1.2 适配器目录与端口映射

```
adapters/okx/
├── rest_client.py     # OKXRestClient —— 实现 OrderPort（ARCH-040）、AccountPort（ARCH-045）
├── ws_client.py        # OKXWebSocketClient —— 实现 MarketDataPort（ARCH-043）
├── signer.py           # Signer —— HMAC-SHA256 签名
├── time_sync.py        # TimeSync —— 服务器对时
├── rate_limiter.py     # RateLimiter —— 令牌桶限频
├── dto.py              # OKX DTO ↔ 领域模型映射
└── error_codes.py      # OKX 错误码分类表
```

| 规则 ID | 要求 |
|---------|------|
| `OKX-018` | OKX 适配器只能依赖领域层、端口接口和基础设施层（依据 `ARCH-062`），禁止 import 用例层/入口层 |

---

## 2. 认证与签名

### 2.1 API 凭证

| 凭证 | 用途 | 来源 | 规则 ID |
|------|------|------|---------|
| `api_key` | 标识账户 | OKX 后台创建 | `OKX-020` |
| `secret_key` | HMAC 签名密钥 | OKX 后台创建 | `OKX-021` |
| `passphrase` | API 密码短语 | 创建时设置 | `OKX-022` |

> **规则 `OKX-023`**：三组凭证通过 `SecretProvider` 接口获取（依据 `TDS-135`、`MASTER-039`），当前实现为 `.env + Docker secrets`。凭证不得出现在代码、日志、镜像中（依据 `PRD-151`、`PRD-154`）。

### 2.2 REST 签名算法

OKX V5 REST 签名规则：

```
timestamp = ISO8601 格式（如 2026-07-21T12:00:00.000Z），UTC
method = HTTP 方法大写（GET / POST / DELETE）
request_path = 完整请求路径（含 query string）
body = 请求体 JSON 字符串（GET 为空字符串）

prehash = timestamp + method + request_path + body
signature = Base64( HMAC-SHA256(prehash, secret_key) )
```

请求头：

```
OK-ACCESS-KEY: <api_key>
OK-ACCESS-SIGN: <signature>
OK-ACCESS-TIMESTAMP: <timestamp>
OK-ACCESS-PASSPHRASE: <passphrase>
Content-Type: application/json
x-simulated-trading: 1   # 仅模拟盘
```

| 规则 ID | 要求 |
|---------|------|
| `OKX-024` | 签名算法严格遵循上述规则，与 OKX 官方文档一致（依据 `TDS-061`） |
| `OKX-025` | 签名实现必须有测试向量验证——使用 OKX 官方文档示例输入，断言输出签名一致 |
| `OKX-026` | `Signer` 类是纯函数式实现，不持有可变状态，可单元测试 |

签名器接口示例（领域层无关，适配器内部实现）：

```python
# adapters/okx/signer.py
import hmac
import hashlib
import base64
from datetime import datetime, timezone

class OKXSigner:
    """OKX V5 HMAC-SHA256 签名器（满足 OKX-024、OKX-025、OKX-026）。"""

    def __init__(self, api_key: str, secret_key: str, passphrase: str) -> None:
        self._api_key = api_key
        self._secret_key = secret_key
        self._passphrase = passphrase

    def sign(
        self, timestamp: str, method: str, request_path: str, body: str
    ) -> dict[str, str]:
        """生成签名请求头。返回含 KEY/SIGN/TIMESTAMP/PASSPHRASE 的字典。"""
        prehash = f"{timestamp}{method}{request_path}{body}"
        mac = hmac.new(
            self._secret_key.encode("utf-8"),
            prehash.encode("utf-8"),
            hashlib.sha256,
        )
        signature = base64.b64encode(mac.digest()).decode("utf-8")
        return {
            "OK-ACCESS-KEY": self._api_key,
            "OK-ACCESS-SIGN": signature,
            "OK-ACCESS-TIMESTAMP": timestamp,
            "OK-ACCESS-PASSPHRASE": self._passphrase,
        }
```

### 2.3 WebSocket 认证

私有频道连接后必须发送登录消息：

```json
{
  "op": "login",
  "args": [
    {
      "apiKey": "<api_key>",
      "passphrase": "<passphrase>",
      "timestamp": "<unix_seconds>",
      "sign": "<Base64(HMAC-SHA256(timestamp + 'GET' + '/users/self/verify', secret_key))>"
    }
  ]
}
```

> **规则 `OKX-027`**：私有频道登录签名使用 `timestamp + 'GET' + '/users/self/verify'` 作为 prehash（与 REST 签名不同）。登录成功前不得订阅私有频道（依据 `TDS-073`）。

> **规则 `OKX-028`**：登录失败（code != 0）视为 CRITICAL 事件，记录日志并触发重连流程，不得静默忽略。

### 2.4 时间同步

| 规则 ID | 要求 |
|---------|------|
| `OKX-029` | 客户端时间与 OKX 服务器时间偏差必须 < 100ms（依据 `TDS-062`） |
| `OKX-030` | 启动时调用 `GET /api/v5/public/time` 获取服务器时间，计算偏移量；运行时每 10 分钟校准一次 |

```python
# adapters/okx/time_sync.py

class TimeSync:
    """OKX 服务器时间同步器（满足 OKX-029、OKX-030）。"""

    def __init__(self, http_client: aiohttp.ClientSession) -> None:
        self._client = http_client
        self._offset_ms: int = 0  # server_time - local_time

    async def sync(self) -> None:
        """从 OKX 获取服务器时间，更新偏移量。"""
        resp = await self._client.get("/api/v5/public/time")
        data = await resp.json()
        server_ts = int(data["data"][0]["ts"])  # 毫秒
        local_ts = int(time.time() * 1000)
        self._offset_ms = server_ts - local_ts

    def now_iso(self) -> str:
        """返回对齐后的 ISO8601 时间戳（用于签名）。"""
        aligned_ms = int(time.time() * 1000) + self._offset_ms
        return datetime.fromtimestamp(aligned_ms / 1000, tz=timezone.utc).strftime(
            "%Y-%m-%dT%H:%M:%S.%fZ"
        )
```

---

## 3. REST API 限频规则

### 3.1 限频模型

OKX V5 限频基于"每秒请求数 + 每 2 秒请求数"双窗口，按端点分组。关键端点限频：

| 端点组 | 路径前缀 | 每 2 秒 | 规则 ID |
|--------|---------|---------|---------|
| 行情（公有） | `/api/v5/market/*` | 20（部分） | `OKX-040` |
| 账户 | `/api/v5/account/*` | 10 | `OKX-041` |
| 订单 | `/api/v5/trade/*` | 100（下单）/ 60（查询） | `OKX-042` |
| 仓位 | `/api/v5/account/positions` | 10 | `OKX-043` |
| 账单 | `/api/v5/account/bills` | 5 | `OKX-044` |

> **规则 `OKX-045`**：限频器采用令牌桶算法（依据 `TDS-044`、`AI-071`），按端点组独立配置桶容量与填充速率。请求发送前必须先 `acquire()` 令牌，无令牌时等待，不得直接发送（避免触发 OKX 封禁）。

> **规则 `OKX-046`**：收到 HTTP 429（限频）时，立即停止该端点组的请求，按指数退避等待后重试（依据 `AI-070`、`TDS-141`）。连续 429 触发风控告警（`PRD-046` API 健康检查）。

> **规则 `OKX-047`**：限频使用率（已用/容量）作为指标暴露（依据 `TDS-201`）。使用率 > 80% 触发 WARNING 告警（依据 `TDS-214`）。

> **规则 `OKX-048`**：限频配置必须可热更新（不重启生效），从 Redis 读取最新配置（依据 `PRD-034` 风控参数热更新机制延伸）。

限频器接口示例：

```python
# adapters/okx/rate_limiter.py

class TokenBucketRateLimiter:
    """按端点组的令牌桶限频器（满足 OKX-045~048）。"""

    def __init__(self) -> None:
        self._buckets: dict[str, asyncio.Semaphore] = {}

    def configure(self, endpoint_group: str, capacity: int) -> None:
        """配置某端点组的桶容量。"""
        self._buckets[endpoint_group] = asyncio.Semaphore(capacity)

    async def acquire(self, endpoint_group: str) -> None:
        """获取令牌，无令牌时阻塞等待。"""
        bucket = self._buckets.get(endpoint_group)
        if bucket is None:
            raise ConfigurationError(f"未配置端点组限频: {endpoint_group}")
        await bucket.acquire()
```

---

## 4. 公有频道 WebSocket

### 4.1 频道列表

XRP-USDT-SWAP 需订阅的公有频道：

| 频道 | 订阅参数 | 用途 | 规则 ID |
|------|---------|------|---------|
| `candle{interval}` | `XRP-USDT-SWAP`, `15m` / `1H` | K 线推送（含未闭合当前根） | `OKX-050` |
| `books` | `XRP-USDT-SWAP` | 深度快照（增量+全量） | `OKX-051` |
| `trades` | `XRP-USDT-SWAP` | 最近成交 | `OKX-052` |
| `mark-price` | `XRP-USDT-SWAP` | 标记价格（强平/未实现盈亏） | `OKX-053` |
| `funding-rate` | `XRP-USDT-SWAP` | 资金费率（每 8 小时） | `OKX-054` |
| `tickers` | `XRP-USDT-SWAP` | Ticker（24h 统计） | `OKX-055` |

> **规则 `OKX-056`**：K 线频道订阅必须同时订阅 `15m` 和 `1H` 两个周期（依据 `MASTER-025` 双周期）。未闭合的当前 K 线用于实时展示，但信号生成只使用闭合 K 线（依据 `PRD-057`、`TDS-104`）。

### 4.2 消息格式

OKX WS 消息统一格式：

```json
{
  "arg": { "channel": "candle15m", "instId": "XRP-USDT-SWAP" },
  "data": [ ... ]
}
```

K 线数据格式（data 数组每个元素）：

```
[ts, open, high, low, close, vol, volCcy, volCcyQuote, confirm]
```

| 字段 | 含义 | 规则 ID |
|------|------|---------|
| `ts` | K 线开始时间（毫秒） | `OKX-057` |
| `open/high/low/close` | OHLC | `OKX-058` |
| `vol` | 成交量（张） | `OKX-059` |
| `confirm` | `0`=未闭合，`1`=闭合 | `OKX-060` |

> **规则 `OKX-061`**：接收 K 线后必须检查 `confirm` 字段。`confirm=1` 的 K 线才送入信号引擎；`confirm=0` 仅用于实时展示/Redis 缓存（依据 `PRD-057`、`TDS-104`）。

> **规则 `OKX-062`**：OKX DTO 到领域 `Candle` 值对象的映射在 `adapters/okx/dto.py` 中集中实现，映射逻辑必须有单元测试覆盖（依据 `AI-040`、`ARCH-062`）。

---

## 5. 私有频道 WebSocket

### 5.1 频道列表

| 频道 | 订阅参数 | 用途 | 规则 ID |
|------|---------|------|---------|
| `orders` | `XRP-USDT-SWAP` | 订单状态推送 | `OKX-070` |
| `positions` | `XRP-USDT-SWAP` | 仓位变动推送 | `OKX-071` |
| `account` | `USDT` | 账户余额变动推送 | `OKX-072` |
| `liquidation-warning` | `XRP-USDT-SWAP` | 强平预警推送 | `OKX-073` |

### 5.2 订单状态映射

OKX 订单状态 → 领域订单状态机（依据 `ARCH-020`、`PRD-023`、`TDS-081`）：

| OKX `state` | 含义 | 领域状态 | 规则 ID |
|-------------|------|---------|---------|
| `live` | 待成交 | `PENDING` / `SUBMITTED` | `OKX-074` |
| `partially_filled` | 部分成交 | `PARTIAL_FILL` | `OKX-075` |
| `filled` | 完全成交 | `FILLED` | `OKX-076` |
| `canceled` | 已撤单 | `CANCELLED` | `OKX-077` |
| `mmp_canceled` | 做市商撤单 | `CANCELLED` | `OKX-078` |

> **规则 `OKX-079`**：收到订单状态推送后必须更新本地订单状态机。状态转换必须合法（依据 `TDS-081`），非法转换抛 `IllegalTransitionError`（依据 `AI-060`）。

> **规则 `OKX-080`**：WS 推送的订单状态与 REST 轮询结果不一致时，以 REST 为准并记录 ERROR 日志（依据 `TDS-053`、`TDS-148`）。

---

## 6. XRP-USDT-SWAP 专属参数

### 6.1 合约规格

XRP-USDT 永续合约的关键参数（启动时通过 `GET /api/v5/public/instruments?instType=SWAP&instId=XRP-USDT-SWAP` 获取并缓存）：

| 参数 | 含义 | XRP-USDT-SWAP 典型值 | 规则 ID |
|------|------|---------------------|---------|
| `ctVal` | 合约面值（1 张 = 多少 XRP） | 100 | `OKX-081` |
| `ctValCcy` | 面值币种 | XRP | `OKX-082` |
| `tickSz` | 价格最小变动单位 | 0.0001 | `OKX-083` |
| `lotSz` | 数量最小变动单位（张） | 1 | `OKX-084` |
| `minSz` | 最小下单数量（张） | 1 | `OKX-085` |
| `ctType` | 合约类型 | `linear`（正向合约，U 本位） | `OKX-086` |
| `settleCcy` | 结算币种 | USDT | `OKX-087` |

> **规则 `OKX-088`**：下单数量必须按 `lotSz` 取整，价格必须按 `tickSz` 取整，数量 ≥ `minSz`。违反的下单请求在领域层校验阶段即拒绝（依据 `PRD-028`、`PRD-190`，避免发送无效订单到 OKX）。

> **注意**：以上"典型值"会随 OKX 调整而变化。系统不得硬编码这些值，必须通过 instruments 接口动态获取并在本地缓存（每小时刷新一次）。下表为校验逻辑，真实值以接口返回为准。

### 6.2 下单参数

XRP-USDT-SWAP 永续合约下单必填参数（依据 `PRD-028`、`TDS-085`）：

| 参数 | 值 | 说明 | 规则 ID |
|------|-----|------|---------|
| `instId` | `XRP-USDT-SWAP` | 合约 ID | `OKX-089` |
| `tdMode` | `cross` / `isolated` | 保证金模式（配置驱动） | `OKX-090` |
| `posSide` | `net` | 单向持仓（依据 `MASTER-023`） | `OKX-091` |
| `side` | `buy` / `sell` | 买卖方向 | `OKX-092` |
| `ordType` | `market` / `limit` / `post_only` | 订单类型 | `OKX-093` |
| `sz` | 张数 | 按 `lotSz` 取整，≥ `minSz` | `OKX-094` |
| `px` | 价格 | 限价单必填，按 `tickSz` 取整 | `OKX-095` |
| `reduceOnly` | `true` / `false` | 仅减仓（平仓时必为 true） | `OKX-096` |
| `clOrdId` | 客户端订单 ID | 幂等性标识（依据 `PRD-027`） | `OKX-097` |
| `tgtCcy` | — | 不适用于 SWAP | `OKX-098` |

> **规则 `OKX-099`**：`posSide` 固定为 `net`（依据 `MASTER-023` 单向持仓）。系统不支持双向持仓模式，配置中禁止出现 `long/short mode`。

> **规则 `OKX-100`**：平仓订单必须设置 `reduceOnly=true`，防止误开反向仓位。开仓订单 `reduceOnly=false`。

---

## 7. 订单接口规范

### 7.1 下单

| 接口 | 方法 | 路径 | 规则 ID |
|------|------|------|---------|
| 普通下单 | POST | `/api/v5/trade/order` | `OKX-101` |
| 批量下单 | POST | `/api/v5/trade/batch-orders` | `OKX-102` |
| 撤单 | DELETE | `/api/v5/trade/order` | `OKX-103` |
| 批量撤单 | DELETE | `/api/v5/trade/batch-orders` | `OKX-104` |
| 改单 | POST | `/api/v5/trade/amend-order` | `OKX-105` |
| 查询订单 | GET | `/api/v5/trade/order` | `OKX-106` |
| 查询未成交 | GET | `/api/v5/trade/orders-pending` | `OKX-107` |

> **规则 `OKX-108`**：下单接口返回的 `ordId` 必须与本地 `Order` 实体绑定。`clOrdId`（客户端订单 ID）作为幂等键，重复 `clOrdId` 的请求 OKX 会拒绝（依据 `PRD-027` 幂等性、`API-` 幂等性设计）。

> **规则 `OKX-109`**：订单提交必须串行化（`asyncio.Lock`），同一时刻只有一个订单在提交（依据 `TDS-045`、`TDS-049`），防止并发下单导致仓位/保证金竞态。

### 7.2 响应处理

下单成功响应：

```json
{
  "code": "0",
  "msg": "",
  "data": [{ "ordId": "123456789", "clOrdId": "client_xxx", "sCode": "0", "sMsg": "" }]
}
```

| 规则 ID | 要求 |
|---------|------|
| `OKX-110` | `code=0` 表示请求成功；`data[0].sCode=0` 表示订单成功。两者都为 0 才视为下单成功 |
| `OKX-111` | `code!=0` 或 `sCode!=0` 时，按错误码分类处理（见第 10 节） |

---

## 8. 行情接口规范

| 接口 | 方法 | 路径 | 用途 | 规则 ID |
|------|------|------|------|---------|
| 历史 K 线 | GET | `/api/v5/market/candles` | 回测/补数据 | `OKX-120` |
| 历史 K 线（近 2 年） | GET | `/api/v5/market/history-candles` | 长历史回测 | `OKX-121` |
| 深度 | GET | `/api/v5/market/books` | 启动初始深度 | `OKX-122` |
| 最新成交 | GET | `/api/v5/market/trades` | 启动初始成交 | `OKX-123` |
| 标记价格 | GET | `/api/v5/public/mark-price` | 风控价差检查 | `OKX-124` |
| 资金费率 | GET | `/api/v5/public/funding-rate` | 风控资金费率检查 | `OKX-125` |
| 合约信息 | GET | `/api/v5/public/instruments` | 获取 ctVal/tickSz 等 | `OKX-126` |

> **规则 `OKX-127`**：历史 K 线接口 `/api/v5/market/candles` 每次最多返回 300 根，回测数据加载器必须分页拉取（依据 `PRD-072`、`BT-` 数据加载规范）。

> **规则 `OKX-128`**：启动时必须拉取完整深度快照作为 WS 增量深度的基线，否则增量深度无法应用。深度快照与 WS 增量合并逻辑必须有单元测试（依据 `PRD-013` 一致性校验）。

---

## 9. 账户接口规范

| 接口 | 方法 | 路径 | 用途 | 规则 ID |
|------|------|------|------|---------|
| 账户余额 | GET | `/api/v5/account/balance` | 风控余额检查 | `OKX-130` |
| 持仓信息 | GET | `/api/v5/account/positions` | 仓位对账 | `OKX-131` |
| 账单流水 | GET | `/api/v5/account/bills` | 已实现盈亏核算 | `OKX-132` |
| 账户配置 | GET | `/api/v5/account/config` | 持仓模式/杠杆确认 | `OKX-133` |

> **规则 `OKX-134`**：账户配置接口返回的 `posMode` 必须为 `net_mode`。若为 `long_short_mode`，系统拒绝启动并报 CRITICAL 错误（依据 `MASTER-023`、`OKX-099`）。

> **规则 `OKX-135`**：仓位对账时，REST 拉取的持仓必须与本地 `PositionManager` 状态一致。偏差超过阈值触发 ERROR 日志 + 熔断评估（依据 `TDS-149`、`PRD-145`）。

> **规则 `OKX-136`**：账单流水用于核算已实现盈亏，是 `RISK-040`（日亏损限制）检查的数据来源。账单拉取失败时风控应保守拒绝开仓（依据 `PRD-040`）。

---

## 10. 错误码分类与处理

### 10.1 错误码分类

OKX 返回 `code`（外层，请求级）和 `sCode`（内层，订单级）。按处理策略分类：

| 类别 | 错误码示例 | 含义 | 处理策略 | 规则 ID |
|------|-----------|------|---------|---------|
| 成功 | `0` | 请求成功 | 正常流程 | `OKX-140` |
| 限频 | `50011` / HTTP 429 | 请求过频 | 指数退避重试（依据 `AI-070`） | `OKX-141` |
| 服务器错误 | `50001`~`50013`（5xx） | OKX 内部错误 | 指数退避重试（依据 `TDS-141`） | `OKX-142` |
| 认证失败 | `50101`~`50111` | API key/签名/passphrase 错误 | 不重试，CRITICAL 告警 + 停止交易（依据 `TDS-143`） | `OKX-143` |
| 签名错误 | `50102` | 签名校验失败 | 不重试，CRITICAL 告警 + 停止交易（依据 `TDS-144`） | `OKX-144` |
| 参数错误 | `51000`~`51025` | 请求参数非法 | 不重试，ERROR 日志 + 拒绝订单（依据 `TDS-142`） | `OKX-145` |
| 订单不存在 | `51401` / `51404` | 订单已成交/撤单 | REST 对账修复状态（依据 `TDS-148`） | `OKX-146` |
| 余额不足 | `51020` / `51008` | 余额/保证金不足 | 风控拒绝（依据 `PRD-037`、`TDS-150`） | `OKX-147` |
| 持仓超限 | `51010` | 持仓上限 | 风控拒绝（依据 `PRD-039`） | `OKX-148` |
| 未知错误 | 其他 | 未分类 | CRITICAL + 告警 + 安全降级（依据 `TDS-151`） | `OKX-149` |

> **规则 `OKX-150`**：错误码分类表必须完整覆盖 OKX 文档中所有错误码，集中维护在 `adapters/okx/error_codes.py`，未知码归入"未知错误"类（依据 `AI-060` 异常不静默）。

### 10.2 重试策略

可重试错误（限频/5xx/超时）的重试参数：

| 参数 | 值 | 规则 ID |
|------|-----|---------|
| 最大重试次数 | 3 | `OKX-151` |
| 退避基数 | 1 秒 | `OKX-152` |
| 退避上限 | 30 秒 | `OKX-153` |
| 退避方式 | 指数退避 + 抖动（依据 `AI-070`） | `OKX-154` |

> **规则 `OKX-155`**：重试 3 次仍失败，触发安全降级——停止开新仓 + 告警人工介入（依据 `TDS-152`）。

> **规则 `OKX-156`**：不可重试错误（认证/签名/参数）绝不重试，直接进入对应处理流程。

---

## 11. 重连与状态恢复

### 11.1 WebSocket 重连

| 阶段 | 要求 | 规则 ID |
|------|------|---------|
| 检测断线 | 心跳 30 秒无 pong 触发重连（依据 `TDS-072`） | `OKX-160` |
| 重连启动 | 断线后 5 秒内开始重连（依据 `TDS-071`、`PRD-141`） | `OKX-161` |
| 重连退避 | 指数退避（1s, 2s, 4s, 8s, 16s, 30s 上限），连续失败累计告警 | `OKX-162` |
| 恢复订阅 | 重连成功后自动恢复所有频道订阅（依据 `TDS-071`） | `OKX-163` |
| 恢复登录 | 私有频道重连后重新发送 login 消息（依据 `OKX-027`） | `OKX-164` |
| 状态对账 | 重连后 REST 拉取持仓/订单与本地对账（依据 `PRD-145`、`OKX-135`） | `OKX-165` |

> **规则 `OKX-166`**：重连次数与重连时长作为指标暴露（依据 `TDS-196`、`TDS-075`）。断线超 30 秒触发 CRITICAL 告警（依据 `TDS-211`）。

### 11.2 订阅状态恢复

```python
# adapters/okx/ws_client.py（伪代码）

class OKXWebSocketClient:
    """OKX WebSocket 客户端（满足 OKX-160~166、TDS-070~075）。"""

    def __init__(self, ...) -> None:
        self._subscriptions: set[tuple[str, str]] = set()  # (channel, instId)

    async def _on_reconnect(self) -> None:
        """重连成功后恢复订阅状态。"""
        # 1. 私有频道重新登录
        await self._login()
        # 2. 恢复所有订阅
        for channel, inst_id in self._subscriptions:
            await self._subscribe(channel, inst_id)
        # 3. REST 对账
        await self._reconcile_positions_and_orders()
```

---

## 12. 消息完整性保证

### 12.1 序号校验

OKX WS 推送消息部分频道含 `seqId`（如深度）或可基于时间戳推序。

| 规则 ID | 要求 |
|---------|------|
| `OKX-170` | 含序号的频道必须校验序号连续性。序号不连续视为消息丢失，触发 REST 补单（依据 `TDS-074`、`PRD-142`） |
| `OKX-171` | 不含序号的频道（如 K 线）基于时间戳校验。K 线闭合时间戳必须连续递增，缺口 > 1 根触发补数据（依据 `PRD-017`、`PRD-018`） |

### 12.2 补单机制

| 场景 | 补单方式 | 规则 ID |
|------|---------|---------|
| K 线缺口 | REST 拉取 `/api/v5/market/history-candles` 补齐 | `OKX-172` |
| 订单状态丢失 | REST 查询 `/api/v5/trade/order` 恢复 | `OKX-173` |
| 仓位偏差 | REST 拉取 `/api/v5/account/positions` 对账 | `OKX-174` |
| 深度快照丢失 | 重新拉取全量深度 `/api/v5/market/books` | `OKX-175` |

> **规则 `OKX-176`**：补单操作必须限频（不额外占用限频额度），补单失败触发告警，不阻塞主流程。

> **规则 `OKX-177`**：消息丢失与补单事件必须记录日志（WARNING 级别），包含丢失的序号范围与补单结果（依据 `AI-050`、`PRD-174`）。

---

## 13. 测试要求

| 规则 ID | 要求 |
|---------|------|
| `OKX-180` | 签名器必须有测试向量单元测试（`OKX-025`），覆盖 GET/POST/DELETE |
| `OKX-181` | 限频器必须有并发单元测试，验证令牌桶行为 |
| `OKX-182` | DTO 映射必须有单元测试，覆盖所有 OKX 响应字段（`OKX-062`） |
| `OKX-183` | 错误码分类表必须有完整覆盖测试，无遗漏（`OKX-150`） |
| `OKX-184` | 重连流程必须有集成测试，模拟断线→重连→恢复订阅→对账全链路（`OKX-160~165`） |
| `OKX-185` | 补单机制必须有集成测试，模拟消息丢失→检测→REST 补单（`OKX-170~175`） |
| `OKX-186` | 下单参数校验（ctVal/tickSz/lotSz/minSz）必须有边界测试（`OKX-088`、`PRD-190`） |
| `OKX-187` | 私有频道登录签名必须有测试向量验证（`OKX-027`） |
| `OKX-188` | 集成测试使用 OKX 模拟环境（demo），不得使用实盘凭证（依据 `PRD-091`、`TDS-165`） |

> **规则 `OKX-189`**：所有 OKX 集成测试标记为 `@pytest.mark.integration`，CI 中默认运行；实盘相关测试标记 `@pytest.mark.live`，仅手动触发（依据 `TEST-` 测试规范）。

---

## 14. 合规对照

| 本文件规则 | 对齐依据 |
|-----------|---------|
| `OKX-001` V5 优先 | `MASTER-021`、`MASTER-026` |
| `OKX-016` 环境隔离 | `PRD-107`、`PRD-155`、`TDS-134`、`ARCH-066` |
| `OKX-018` 适配器依赖 | `ARCH-062` |
| `OKX-023` 凭证管理 | `TDS-135`、`MASTER-039`、`PRD-151`、`PRD-154` |
| `OKX-024~026` 签名 | `TDS-061` |
| `OKX-027~028` WS 登录 | `TDS-073` |
| `OKX-029~030` 时间同步 | `TDS-062` |
| `OKX-040~048` 限频 | `TDS-044`、`AI-071`、`TDS-141`、`TDS-201`、`TDS-214`、`PRD-034` |
| `OKX-056` 双周期订阅 | `MASTER-025` |
| `OKX-061` 闭合 K 线 | `PRD-057`、`TDS-104` |
| `OKX-074~080` 订单状态 | `ARCH-020`、`PRD-023`、`TDS-081`、`TDS-053`、`TDS-148` |
| `OKX-081~088` 合约规格 | `PRD-028`、`PRD-190` |
| `OKX-089~100` 下单参数 | `PRD-028`、`TDS-085`、`MASTER-023`、`PRD-027` |
| `OKX-109` 订单串行化 | `TDS-045`、`TDS-049` |
| `OKX-127~128` 历史数据 | `PRD-072`、`PRD-013` |
| `OKX-134~136` 账户对账 | `MASTER-023`、`TDS-149`、`PRD-145`、`PRD-040` |
| `OKX-140~156` 错误码 | `AI-070`、`TDS-141~151`、`PRD-037`、`PRD-039` |
| `OKX-160~166` 重连 | `TDS-071`、`TDS-072`、`TDS-196`、`TDS-211`、`PRD-141`、`PRD-145` |
| `OKX-170~177` 完整性 | `TDS-074`、`PRD-142`、`PRD-017`、`PRD-018`、`AI-050`、`PRD-174` |
| `OKX-180~189` 测试 | `AI-040`、`PRD-091`、`TDS-165` |

---

*本文件定义 OKX 对接规范。订单/风控/策略/回测领域规范见 09~11，API 规范见 07，安全规范见 14。*
