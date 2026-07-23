# 07_API_STANDARD — API 规范

> **本文件定义 XPR 量化交易平台的 API 规范——REST API 设计、内部 Dashboard API、OKX API 调用约定、请求/响应格式、错误码体系、版本管理、认证鉴权、WebSocket 推送、限频与幂等性。**
>
> 本文件将 `MASTER-032`（FastAPI）、`TDS-012`~`TDS-015`（FastAPI 选型）、`ARCH-040`~`ARCH-053`（端口定义）的 API 相关设计落地为规范。OKX V5 API 的详细规范（签名、重连、频道）见 `08_OKX_API_STANDARD.md`。
>
> 前置文件：`XPR_MASTER_SPEC.md`、`00_AI_DEVELOPMENT_SPEC.md`、`02_TECHNICAL_DESIGN.md`、`03_SYSTEM_ARCHITECTURE.md`、`06_DATABASE_STANDARD.md`

---

## 文档元信息

| 项目 | 值 |
|------|-----|
| 文件 ID | `API-000` |
| 版本 | 1.0.0 |
| 状态 | ACTIVE |
| 最后更新 | 2026-07-21 |

---

## 1. API 总览

### 1.1 API 分类

| 类别 | 技术 | 用途 | 规则 ID |
|------|------|------|---------|
| Dashboard REST API | FastAPI（依据 `MASTER-032`） | 管理操作：查订单/仓位/风控/监控 | `API-010` |
| Dashboard WebSocket | FastAPI WebSocket | 实时推送：行情/订单/仓位/告警 | `API-011` |
| OKX REST API | aiohttp（调用方） | 下单/查询/账户（依据 `MASTER-021`） | `API-012` |
| OKX WebSocket | websockets（调用方） | 行情/账户推送（依据 `MASTER-021`） | `API-013` |
| 内部端口接口 | Python ABC | 用例层 ↔ 适配器层抽象边界（依据 `ARCH-031`） | `API-014` |

### 1.2 设计原则

> **规则 `API-015`**：Dashboard REST API 遵循 RESTful 风格：资源用名词、操作用 HTTP 方法、状态码语义化。

> **规则 `API-016`**：所有 API（Dashboard + OKX 调用）必须 async（依据 `MASTER-031`、`TDS-010`、`CODE-060`）。Dashboard 用 FastAPI async 路由，OKX 调用用 aiohttp async client。

> **规则 `API-017`**：Dashboard API 是只读为主的管理接口，写操作（紧急停止/手动撤单）需要二次确认。交易核心路径（信号→策略→风控→下单）不经过 Dashboard API，由内部事件驱动。

---

## 2. Dashboard REST API 设计

### 2.1 路由组织

> 依据 `DIR-031`。路由按资源分组在 `entry/dashboard/routes/` 下。

```
/api/v1/orders          # 订单管理
/api/v1/positions       # 仓位查询
/api/v1/risk            # 风控状态
/api/v1/monitoring      # 监控指标
/api/v1/config          # 配置管理
/api/v1/backtest        # 回测触发
```

> **规则 `API-020`**：所有 Dashboard API 路径以 `/api/v1/` 前缀开头。版本号在路径中显式声明（依据 `API-040`）。

> **规则 `API-021`**：资源路径用复数名词（`/orders` 非 `/order`）。单个资源用 `/{id}`（`/orders/{order_id}`）。

### 2.2 HTTP 方法语义

| 方法 | 语义 | 幂等 | 规则 ID |
|------|------|------|---------|
| GET | 查询资源 | 是 | `API-022` |
| POST | 创建资源 | 否 | `API-023` |
| PUT | 全量更新资源 | 是 | `API-024` |
| PATCH | 部分更新资源 | 否 | `API-025` |
| DELETE | 删除/撤销资源 | 是 | `API-026` |

> **规则 `API-027`**：禁止用 GET 执行写操作（如 `GET /orders/cancel/{id}`）。写操作用 POST/DELETE。

### 2.3 路由定义示例

```python
# entry/dashboard/routes/orders.py
"""订单管理 API 路由。"""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, status

from entry.dashboard.schemas.orders import OrderResponse, CancelOrderRequest
from ports.order_port import OrderPort

router = APIRouter(prefix="/api/v1/orders", tags=["订单管理"])


@router.get("", response_model=list[OrderResponse])
async def list_orders(
    status_filter: str | None = None,
    limit: int = 50,
    order_port: OrderPort = Depends(get_order_port),
) -> list[OrderResponse]:
    """查询订单列表。

    Args:
        status_filter: 按状态过滤（pending/submitted/filled/...）。
        limit: 返回数量上限，默认 50，最大 200。

    Returns:
        订单列表，按创建时间倒序。
    """
    orders = await order_port.get_open_orders()
    # ... 过滤、转换
    return [OrderResponse.from_entity(o) for o in orders]


@router.delete("/{order_id}", status_code=status.HTTP_204_NO_CONTENT)
async def cancel_order(
    order_id: UUID,
    confirm: bool = False,
    order_port: OrderPort = Depends(get_order_port),
) -> None:
    """撤销订单。需要 confirm=true 二次确认。

    Raises:
        HTTPException 400: confirm 参数为 false。
        HTTPException 404: 订单不存在。
    """
    if not confirm:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="需要 confirm=true 确认撤单操作",
        )
    success = await order_port.cancel_order(OrderId(str(order_id)))
    if not success:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=f"订单不存在或已撤销: {order_id}",
        )
```

> **规则 `API-028`**：每个路由函数必须有完整 docstring（依据 `CODE-032`），包含功能说明、`Args`、`Returns`、`Raises`。

> **规则 `API-029`**：路由函数依赖通过 `Depends()` 注入端口接口，不直接 import 适配器实现（依据 `ARCH-065`、`ARCH-064`）。

> **规则 `API-030`**：写操作（撤单/紧急停止/配置修改）必须要求二次确认参数（`confirm=true`），防止误操作。

---

## 3. 请求与响应格式

### 3.1 请求格式

> **规则 `API-031`**：Dashboard API 请求体使用 JSON 格式，Pydantic 模型校验。Query 参数用基本类型（str/int/bool）。

```python
# entry/dashboard/schemas/orders.py
"""订单 API Schema 定义。"""

from datetime import datetime
from uuid import UUID

from pydantic import BaseModel, Field


class CancelOrderRequest(BaseModel):
    """撤单请求。"""

    order_id: UUID = Field(..., description="订单 ID")
    confirm: bool = Field(..., description="二次确认，必须为 true")
```

> **规则 `API-032`**：所有 API Schema 用 Pydantic BaseModel，定义在 `entry/dashboard/schemas/`（依据 `DIR-031`）。Schema 与领域实体分离，用 `from_entity()` 转换。

> **规则 `API-033`**：Schema 字段必须有 `Field(..., description=...)` 描述，FastAPI 自动生成 OpenAPI 文档。

### 3.2 响应格式

> **规则 `API-034`**：成功响应直接返回资源对象（或列表），HTTP 状态码 200/201/204。不包装额外信封（`{"code": 0, "data": ...}`），用 HTTP 状态码表达语义。

```json
// GET /api/v1/orders/{id} 成功响应（200）
{
    "id": "550e8400-e29b-41d4-a716-446655440000",
    "symbol": "XRP-USDT-SWAP",
    "side": "buy",
    "order_type": "limit",
    "size": "100",
    "price": "0.5234",
    "status": "filled",
    "filled_size": "100",
    "avg_fill_price": "0.5230",
    "created_at": "2026-07-21T10:30:00Z",
    "filled_at": "2026-07-21T10:30:02Z"
}
```

> **规则 `API-035`**：金额字段返回字符串（避免 JSON 浮点精度丢失），如 `"size": "100"` 而非 `"size": 100.0`。与数据库 `NUMERIC` 类型一致（依据 `DB-050`）。

> **规则 `API-036`**：时间字段返回 ISO 8601 UTC 格式（`2026-07-21T10:30:00Z`），带 `Z` 后缀。

### 3.3 分页

> **规则 `API-037`**：列表 API 支持分页，参数：`limit`（默认 50，最大 200）、`offset`（默认 0）。响应头返回 `X-Total-Count` 总数。

> **规则 `API-038`**：时间范围查询参数用 `start_time` / `end_time`（ISO 8601 格式），对应数据库 `created_at` 或 `open_time` 列。

---

## 4. 错误码体系

### 4.1 HTTP 状态码使用

> **规则 `API-040`**：Dashboard API 统一使用 `/api/v1/` 前缀。未来版本升级时新增 `/api/v2/`，旧版本保留至少 6 个月（依据 `AI-032` 向后兼容）。

| 状态码 | 含义 | 使用场景 | 规则 ID |
|--------|------|---------|---------|
| 200 OK | 成功 | GET/PUT/PATCH 成功 | `API-041` |
| 201 Created | 创建成功 | POST 创建资源 | `API-042` |
| 204 No Content | 成功无返回 | DELETE 成功 | `API-043` |
| 400 Bad Request | 请求错误 | 参数校验失败、缺少 confirm | `API-044` |
| 401 Unauthorized | 未认证 | 缺少/无效 token | `API-045` |
| 403 Forbidden | 无权限 | 只读模式执行写操作 | `API-046` |
| 404 Not Found | 资源不存在 | 订单/仓位不存在 | `API-047` |
| 409 Conflict | 状态冲突 | 订单已撤销不能再撤 | `API-048` |
| 429 Too Many Requests | 限频 | 超出 API 限频（依据 `AI-071`） | `API-049` |
| 500 Internal Server Error | 服务器错误 | 未预期异常 | `API-050` |
| 503 Service Unavailable | 服务不可用 | 系统熔断/维护中 | `API-051` |

### 4.2 错误响应体

> **规则 `API-052`**：错误响应统一格式：

```json
{
    "error": {
        "code": "ORDER_NOT_FOUND",
        "message": "订单不存在或已撤销",
        "detail": "Order ID 550e8400-... not found",
        "trace_id": "abc123def456"
    }
}
```

| 字段 | 说明 | 规则 ID |
|------|------|---------|
| `error.code` | 机器可读错误码（UPPER_SNAKE） | `API-053` |
| `error.message` | 人类可读错误描述 | `API-054` |
| `error.detail` | 详细信息（可选） | `API-055` |
| `error.trace_id` | 追踪 ID（关联日志，依据 `TDS-191`） | `API-056` |

### 4.3 业务错误码

> **规则 `API-057`**：业务错误码定义在 `entry/dashboard/schemas/errors.py`，用枚举统一管理：

```python
from enum import StrEnum

class ErrorCode(StrEnum):
    """Dashboard API 错误码。"""

    # 订单相关
    ORDER_NOT_FOUND = "ORDER_NOT_FOUND"
    ORDER_ALREADY_CANCELLED = "ORDER_ALREADY_CANCELLED"
    ORDER_NOT_CANCELLABLE = "ORDER_NOT_CANCELLABLE"

    # 风控相关
    RISK_CHECK_FAILED = "RISK_CHECK_FAILED"
    CIRCUIT_BROKEN = "CIRCUIT_BROKEN"

    # 系统相关
    SYSTEM_IN_READONLY = "SYSTEM_IN_READONLY"
    BACKTEST_IN_PROGRESS = "BACKTEST_IN_PROGRESS"
```

---

## 5. 认证与鉴权

### 5.1 Dashboard API 认证

> **规则 `API-060`**：Dashboard API 使用 JWT Bearer Token 认证。Token 通过 `/api/v1/auth/login` 获取，有效期 1 小时（可配置）。

> **规则 `API-061`**：JWT Token 包含 `user_id`、`role`、`exp`。角色分 `admin`（全权限）和 `viewer`（只读）。

> **规则 `API-062`**：认证中间件验证每个请求的 JWT（除 `/api/v1/auth/login` 和健康检查端点）。验证失败返回 401。

```python
# entry/dashboard/auth.py
async def verify_token(
    token: str = Depends(oauth2_scheme),
) -> TokenPayload:
    """验证 JWT Token。依据 API-062。"""
    try:
        payload = decode_jwt(token)
        return TokenPayload(**payload)
    except ExpiredSignatureError:
        raise HTTPException(401, "Token 已过期")
    except InvalidTokenError:
        raise HTTPException(401, "无效 Token")
```

### 5.2 操作权限

| 操作 | admin | viewer | 规则 ID |
|------|-------|--------|---------|
| 查询订单/仓位/信号 | ✓ | ✓ | `API-063` |
| 查询监控指标 | ✓ | ✓ | `API-064` |
| 手动撤单 | ✓ | ✗ | `API-065` |
| 紧急停止 | ✓ | ✗ | `API-066` |
| 修改风控参数 | ✓ | ✗ | `API-067` |
| 触发回测 | ✓ | ✗ | `API-068` |
| 修改系统配置 | ✓ | ✗ | `API-069` |

> **规则 `API-070`**：`viewer` 角色执行写操作返回 403 Forbidden。紧急停止操作即使 `admin` 也需要 `confirm=true`（依据 `API-030`）。

### 5.3 OKX API 认证

> **规则 `API-071`**：OKX REST API 认证使用 HMAC-SHA256 签名（依据 `TDS-061`）。签名材料：`timestamp + method + path + body`。详细签名规范见 `08_OKX_API_STANDARD.md`。

> **规则 `API-072`**：OKX WebSocket 私有频道认证使用签名登录（依据 `TDS-073`）。登录消息包含 API Key + passphrase + 签名。

> **规则 `API-073`**：OKX 凭证通过 `SecretProvider` 获取（依据 `TDS-135`），不在代码中硬编码（依据 `AI-029`）。paper 与 live 凭证物理隔离（依据 `TDS-134`）。

---

## 6. Dashboard WebSocket 推送

### 6.1 连接与订阅

> 依据 `TDS-015`、`ARCH-030`。

```python
# entry/dashboard/ws.py
"""Dashboard WebSocket 推送。"""

from fastapi import WebSocket, WebSocketDisconnect


class ConnectionManager:
    """WebSocket 连接管理器。"""

    def __init__(self) -> None:
        self._connections: dict[str, WebSocket] = {}

    async def connect(self, websocket: WebSocket, client_id: str) -> None:
        """接受 WebSocket 连接。"""
        await websocket.accept()
        self._connections[client_id] = websocket

    async def broadcast(self, channel: str, message: dict) -> None:
        """向所有订阅该频道的连接推送消息。"""
        for client_id, ws in self._connections.items():
            if self._is_subscribed(client_id, channel):
                await ws.send_json({"channel": channel, "data": message})
```

> **规则 `API-080`**：Dashboard WebSocket 连接需要 JWT 认证（连接时传递 token 参数，验证后 accept）。

> **规则 `API-081`**：客户端通过订阅消息选择接收的频道：

```json
// 客户端 → 服务端：订阅
{"action": "subscribe", "channels": ["market", "orders", "positions", "alerts"]}

// 服务端 → 客户端：推送
{"channel": "orders", "event": "order_filled", "data": {...}}
```

### 6.2 推送频道

| 频道 | 事件 | 推送频率 | 规则 ID |
|------|------|---------|---------|
| `market` | 最新价/深度更新 | 实时（节流 1s） | `API-082` |
| `orders` | 订单状态变更 | 事件驱动 | `API-083` |
| `positions` | 仓位/PnL 更新 | 每 5s 或事件驱动 | `API-084` |
| `alerts` | 风控/告警 | 事件驱动 | `API-085` |
| `system` | 系统状态 | 每 10s | `API-086` |

> **规则 `API-087`**：WebSocket 推送消息格式：`{"channel": "...", "event": "...", "data": {...}, "timestamp": "..."}`。

> **规则 `API-088`**：行情频道推送做节流（最多 1 次/秒），避免高频推送压垮前端。订单/告警频道不节流（事件驱动，频率低）。

> **规则 `API-089`**：WebSocket 断线后客户端自动重连，重连后服务端推送全量状态快照（仓位/订单列表），再恢复增量推送。

---

## 7. OKX API 调用约定

> 本节为摘要，详细规范见 `08_OKX_API_STANDARD.md`。

### 7.1 调用封装

> **规则 `API-090`**：OKX REST API 调用封装在 `adapters/okx/rest_client.py`（依据 `DIR-025`），实现 `OrderPort` + `AccountPort` 接口。用例层不直接调用 OKX API。

> **规则 `API-091`**：OKX API 调用必须经过限频器（令牌桶，依据 `TDS-044`、`TDS-063`、`AI-071`）和重试器（指数退避，依据 `AI-070`、`TDS-064`）。

### 7.2 请求/响应映射

> **规则 `API-092`**：OKX API 响应通过 `adapters/okx/dto.py` 映射为领域实体（依据 `DIR-025`、`ARCH-062`）。映射时校验必填字段，缺失字段抛 `OKXAPIError`。

```python
# adapters/okx/dto.py
def okx_order_to_entity(okx_data: dict[str, Any]) -> Order:
    """OKX 订单响应 → 领域 Order 实体。依据 API-092。"""
    return Order(
        id=OrderId(okx_data["ordId"]),
        symbol=okx_data["instId"],
        side=OrderSide(okx_data["side"]),
        size=Decimal(okx_data["sz"]),
        # ...
    )
```

> **规则 `API-093`**：OKX API 返回的 `code` 字段必须检查。`code == "0"` 为成功，其他为失败，记录 `msg` 并按 `TDS-140`~`TDS-151` 分类处理。

### 7.3 错误处理

| OKX 错误码 | 处理策略 | 规则 ID |
|-----------|---------|---------|
| 5xx / 网络超时 | 重试（指数退避，依据 `AI-070`） | `API-094` |
| 429（限频） | 排队等待，不触发封禁（依据 `AI-071`） | `API-095` |
| 401/403（认证失败） | 不重试，CRITICAL 告警 + 停止交易（依据 `TDS-143`） | `API-096` |
| 4xx（参数错误） | 不重试，ERROR 日志 + 告警（依据 `TDS-142`） | `API-097` |

---

## 8. 限频与幂等性

### 8.1 限频

> **规则 `API-100`**：Dashboard API 限频：每个客户端 60 次/分钟（可配置）。超限返回 429 + `Retry-After` 头。

> **规则 `API-101`**：OKX API 限频：遵守 OKX V5 限频规则（令牌桶，依据 `TDS-044`）。超出时排队等待，不触发 OKX 封禁（依据 `AI-071`）。

> **规则 `API-102`**：限频器实现使用 Redis 计数器（滑动窗口），支持多实例共享限频状态。

### 8.2 幂等性

> **规则 `API-103`**：Dashboard 写操作（撤单/紧急停止）必须幂等。重复调用相同操作返回相同结果（已撤销的订单再撤返回 409 或 204）。

> **规则 `API-104`**：OKX 下单操作通过 `clientOrderId`（客户端订单 ID）保证幂等。重复提交相同 `clientOrderId` 的请求，OKX 返回已有订单而非创建新订单。

```python
# 生成幂等 clientOrderId
import uuid

client_order_id = f"xpr_{uuid.uuid4().hex[:16]}"
```

> **规则 `API-105`**：OKX 下单前先在数据库创建订单记录（状态 `pending`），携带 `clientOrderId`。网络超时后用 `clientOrderId` 查询 OKX 确认订单状态，避免重复下单（依据 `TDS-053`、`TDS-148`）。

---

## 9. API 文档

> **规则 `API-110`**：Dashboard API 使用 FastAPI 自动生成的 OpenAPI 文档（`/docs` Swagger UI + `/redoc` ReDoc）。所有路由必须有 docstring 和 Schema description（依据 `API-028`、`API-033`）。

> **规则 `API-111`**：生产环境关闭 `/docs` 和 `/redoc`（安全考虑），仅开发和测试环境开放。

> **规则 `API-112`**：OpenAPI schema 版本号与 API 版本一致（`v1`）。Schema 变更需要同步更新版本号和迁移文档。

---

## 10. 合规检查清单

> Code Review（`AI-100`）+ Security Review（`AI-102`）对照本文件检查：

| 检查项 | 规则 ID |
|--------|---------|
| REST API 设计规范 | `API-020`~`API-030` |
| 请求/响应格式 | `API-031`~`API-038` |
| 错误码体系 | `API-040`~`API-057` |
| 认证鉴权 | `API-060`~`API-073` |
| WebSocket 推送 | `API-080`~`API-089` |
| OKX 调用约定 | `API-090`~`API-097` |
| 限频与幂等 | `API-100`~`API-105` |
| API 文档 | `API-110`~`API-112` |

---

*本文件定义"接口怎么设计"。OKX V5 API 详细规范（签名/重连/频道/心跳）见 `08_OKX_API_STANDARD.md`，编码规范见 `04_CODING_STANDARD.md`，数据库规范见 `06_DATABASE_STANDARD.md`。*
