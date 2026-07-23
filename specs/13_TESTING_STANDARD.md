# 13_TEST_STANDARD — 测试规范

> **本文件定义 XPR 量化交易平台的测试策略、测试金字塔、单元/集成/资金安全/性能测试规范、覆盖率要求与 CI 集成。**
>
> 前置文件：`XPR_MASTER_SPEC.md`、`00_AI_DEVELOPMENT_SPEC.md`（第 5-6 节）、`01_PROJECT_REQUIREMENTS.md`（第 3.4 节）

---

## 文档元信息

| 项目 | 值 |
|------|-----|
| 文件 ID | `TEST-000` |
| 版本 | 1.0.0 |
| 状态 | ACTIVE |
| 最后更新 | 2026-07-21 |
| 优先级 | 5（依据 `MASTER-000` 第 7 节） |

---

## 1. 测试策略总览

### 1.1 测试金字塔

```
                    ┌───────────┐
                    │   E2E     │  10%  — 端到端流程测试（模拟盘全链路）
                    ├───────────┤
                    │ 集成测试   │  20%  — 组件间交互 + 真实 PG/Redis
                    ├───────────┤
                    │ 单元测试   │  70%  — 领域逻辑/策略/风控/信号
                    └───────────┘
```

> **规则 `TEST-010`**：测试覆盖比例遵循金字塔模型：单元 70% / 集成 20% / E2E 10%。禁止倒金字塔（大量 E2E + 少量单元）。

> **规则 `TEST-011`**：每个 Milestone 的代码必须配套测试，未测试的代码不得合并（依据 `AI-026`）。

> **规则 `TEST-012`**：所有测试必须在 CI 流水线中自动执行，全绿方可合并（依据 `AI-136`、`AI-105`）。

### 1.2 覆盖率要求

| 覆盖类型 | 最低要求 | 规则 ID |
|---------|---------|---------|
| 行覆盖率 | ≥ 90% | `TEST-013` |
| 分支覆盖率 | ≥ 85% | `TEST-014` |
| 领域层覆盖率 | 100% | `TEST-015` |
| 风控引擎覆盖率 | 100% | `TEST-016` |
| 资金安全关键路径 | 100% | `TEST-017` |

> **规则 `TEST-018`**：CI 流水线使用 `pytest-cov` 生成覆盖率报告，低于阈值则构建失败（依据 `AI-136`）。

### 1.3 测试框架

| 工具 | 用途 | 版本约束 | 规则 ID |
|------|------|---------|---------|
| pytest | 测试框架 | 8.x+ | `TEST-020` |
| pytest-asyncio | 异步测试 | 0.23+ | `TEST-021` |
| pytest-cov | 覆盖率 | 5.x+ | `TEST-022` |
| testcontainers | 集成测试容器 | 4.x+ | `TEST-023` |
| respx | HTTP mock | 0.21+ | `TEST-024` |
| freezegun | 时间 mock | 1.x+ | `TEST-025` |

> **规则 `TEST-026`**：测试框架统一使用 pytest + pytest-asyncio（依据 `AI-134`、`TDS-036`）。

### 1.4 pyproject.toml 测试配置

```toml
[tool.pytest.ini_options]
asyncio_mode = "auto"
testpaths = ["tests"]
python_files = ["test_*.py"]
python_classes = ["Test*"]
python_functions = ["test_*"]
addopts = [
    "--strict-markers",
    "--cov=xpr",
    "--cov-report=term-missing",
    "--cov-report=html",
    "--cov-report=xml",
    "--cov-fail-under=90",
    "--cov-branch",
    "-ra",
]
markers = [
    "unit: 单元测试",
    "integration: 集成测试",
    "fund_safety: 资金安全测试",
    "performance: 性能测试",
    "slow: 慢测试（可跳过）",
    "okx_mock: OKX API 模拟测试",
]

[tool.coverage.run]
source = ["xpr"]
omit = [
    "xpr/entry/*",       # 入口层不单独测试（集成测试覆盖）
    "xpr/tests/*",
    "*/migrations/*",
]

[tool.coverage.report]
exclude_lines = [
    "pragma: no cover",
    "if TYPE_CHECKING:",
    "raise NotImplementedError",
    "if __name__ == .__main__.:",
]
```

> **规则 `TEST-027`**：pyproject.toml 中配置测试标记（markers），测试必须标注所属类别（`@pytest.mark.unit` / `@pytest.mark.integration` / `@pytest.mark.fund_safety`）。

> **规则 `TEST-028`**：覆盖率排除入口层（`xpr/entry/`）和迁移脚本，入口层由集成测试覆盖。

---

## 2. 单元测试规范

### 2.1 单元测试原则

> **规则 `TEST-030`**：单元测试遵循 FIRST 原则：
> - **F**ast：单个测试 < 100ms
> - **I**ndependent：测试间无依赖，可任意顺序执行
> - **R**epeatable：重复执行结果一致
> - **S**elf-validating：自动判定 pass/fail，无需人工检查
> - **T**imely：测试代码与生产代码同步编写

> **规则 `TEST-031`**：单元测试不依赖外部服务（数据库/Redis/网络）。所有外部依赖通过 mock/fixture 替换。

> **规则 `TEST-032`**：每个 public 函数/方法至少有：1 个正常路径测试 + 1 个边界测试 + 1 个异常路径测试（依据 `AI-012` 先考虑异常路径）。

### 2.2 命名约定

| 类型 | 命名格式 | 示例 | 规则 ID |
|------|---------|------|---------|
| 测试文件 | `test_{module_name}.py` | `test_order_engine.py` | `TEST-033` |
| 测试类 | `Test{ClassName}` | `TestOrderEngine` | `TEST-034` |
| 测试方法 | `test_{action}_{condition}_{expected}` | `test_submit_order_when_balance_insufficient_raises_error` | `TEST-035` |

### 2.3 断言规范

> **规则 `TEST-036`**：使用 pytest 原生 `assert` 语句，禁止 `self.assertEqual` 等 unittest 风格。

> **规则 `TEST-037`**：异常测试使用 `pytest.raises`，并验证异常类型和异常消息。

```python
# 正确示例
async def test_submit_order_when_balance_insufficient_raises_error() -> None:
    """余额不足时下单应抛出 InsufficientBalanceError。"""
    # Arrange
    engine = OrderEngine(balance=Decimal("100"))
    request = OrderRequest(size=Decimal("1000"), price=Decimal("0.5"))

    # Act & Assert
    with pytest.raises(InsufficientBalanceError, match="余额不足"):
        await engine.submit(request)
```

### 2.4 Mock 与 Fixture

> **规则 `TEST-040`**：外部依赖通过 `unittest.mock.AsyncMock` / `unittest.mock.MagicMock` 替换。禁止在单元测试中连接真实数据库或网络。

> **规则 `TEST-041`**：共享测试数据通过 pytest fixture 提供。fixture 按 scope 分层：
> - `function` scope：每个测试独立，默认
> - `module` scope：模块内共享（如配置对象）
> - `session` scope：全局共享（如 mock 服务器）

```python
# tests/conftest.py

import pytest
from unittest.mock import AsyncMock
from xpr.domain.order.entities import Order
from xpr.domain.order.value_objects import OrderRequest, OrderSide

@pytest.fixture
def sample_order_request() -> OrderRequest:
    """标准订单请求。"""
    return OrderRequest(
        symbol="XRP-USDT-SWAP",
        side=OrderSide.BUY,
        size=Decimal("10"),
        price=Decimal("0.5"),
        order_type="limit",
    )

@pytest.fixture
def mock_okx_rest_client() -> AsyncMock:
    """OKX REST 客户端 mock。"""
    client = AsyncMock()
    client.place_order.return_value = {
        "ordId": "123456789",
        "sCode": "0",
        "sMsg": "Order placed",
    }
    return client

@pytest.fixture
def mock_redis() -> AsyncMock:
    """Redis 客户端 mock。"""
    redis = AsyncMock()
    redis.get.return_value = None
    redis.set.return_value = True
    redis.ping.return_value = True
    return redis
```

### 2.5 参数化测试

> **规则 `TEST-042`**：多输入场景使用 `@pytest.mark.parametrize`，避免重复代码。

```python
@pytest.mark.parametrize(
    "price, size, expected_margin",
    [
        (Decimal("0.50"), Decimal("10"), Decimal("5.0")),    # 正常
        (Decimal("0.50"), Decimal("100"), Decimal("50.0")),  # 大单
        (Decimal("1.00"), Decimal("1"), Decimal("1.0")),     # 小单
        (Decimal("0.01"), Decimal("1000"), Decimal("10.0")), # 低价大单
    ],
    ids=["normal", "large", "small", "low_price_large"]
)
def test_margin_calculation(
    price: Decimal, size: Decimal, expected_margin: Decimal
) -> None:
    """保证金计算应正确。"""
    margin = calculate_margin(price, size, leverage=10)
    assert margin == expected_margin
```

### 2.6 领域层测试

> **规则 `TEST-045`**：领域层测试为纯单元测试，无任何外部依赖（依据 `ARCH-060` 领域层零外部依赖）。覆盖率达 100%（依据 `TEST-015`）。

> **规则 `TEST-046`**：领域实体、值对象、领域事件的测试覆盖：
> - 创建验证（非法参数抛异常）
> - 状态转换（合法/非法转换）
> - 业务规则计算（如保证金、盈亏）
> - 不变量检查（如仓位不为负）

```python
class TestOrderStateMachine:
    """订单状态机测试。"""

    def test_pending_to_submitted_is_valid(self) -> None:
        """PENDING → SUBMITTED 转换合法。"""
        sm = OrderStateMachine(state=OrderState.PENDING)
        sm.transition(OrderState.SUBMITTED)
        assert sm.state == OrderState.SUBMITTED

    def test_filled_to_pending_raises_error(self) -> None:
        """FILLED → PENDING 非法转换应抛异常。"""
        sm = OrderStateMachine(state=OrderState.FILLED)
        with pytest.raises(InvalidStateTransition, match="非法状态转换"):
            sm.transition(OrderState.PENDING)

    @pytest.mark.parametrize(
        "from_state, to_state, valid",
        [
            (OrderState.PENDING, OrderState.SUBMITTED, True),
            (OrderState.SUBMITTED, OrderState.PARTIAL_FILL, True),
            (OrderState.PARTIAL_FILL, OrderState.FILLED, True),
            (OrderState.SUBMITTED, OrderState.CANCELLED, True),
            (OrderState.FILLED, OrderState.CANCELLED, False),
            (OrderState.CANCELLED, OrderState.FILLED, False),
        ],
    )
    def test_state_transitions(
        self, from_state: OrderState, to_state: OrderState, valid: bool
    ) -> None:
        """所有状态转换组合的合法性。"""
        sm = OrderStateMachine(state=from_state)
        if valid:
            sm.transition(to_state)
            assert sm.state == to_state
        else:
            with pytest.raises(InvalidStateTransition):
                sm.transition(to_state)
```

---

## 3. 集成测试规范

### 3.1 集成测试原则

> **规则 `TEST-050`**：集成测试验证组件间交互，使用真实 PostgreSQL + Redis（通过 testcontainers 启动）。

> **规则 `TEST-051`**：集成测试不连接真实 OKX API，使用 mock server 模拟 OKX REST/WS 响应。

> **规则 `TEST-052`**：每个集成测试在独立的数据库 schema 或独立的事务中运行，测试后回滚，确保测试间无数据污染。

### 3.2 testcontainers 配置

```python
# tests/conftest.py（集成测试 fixture）

import pytest
import pytest_asyncio
from testcontainers.postgres import PostgresContainer
from testcontainers.redis import RedisContainer
from sqlalchemy.ext.asyncio import create_async_engine, AsyncSession

@pytest.fixture(scope="session")
def postgres_container() -> PostgresContainer:
    """PostgreSQL 测试容器。"""
    with PostgresContainer("postgres:15-alpine") as pg:
        yield pg

@pytest.fixture(scope="session")
def redis_container() -> RedisContainer:
    """Redis 测试容器。"""
    with RedisContainer("redis:7-alpine") as redis:
        yield redis

@pytest_asyncio.fixture
async def db_session(postgres_container: PostgresContainer) -> AsyncSession:
    """每个测试独立的数据库会话。"""
    engine = create_async_engine(postgres_container.get_connection_url())
    async with AsyncSession(engine) as session:
        await session.execute("CREATE SCHEMA IF NOT EXISTS test")
        yield session
        await session.rollback()
    await engine.dispose()
```

> **规则 `TEST-053`**：集成测试 fixture 使用 `scope="session"` 启动容器，避免每个测试重新创建。

> **规则 `TEST-054`**：集成测试标记为 `@pytest.mark.integration`，CI 中可独立执行（`pytest -m integration`）。

### 3.3 关键集成测试场景

| 测试场景 | 验证内容 | 规则 ID |
|---------|---------|---------|
| 订单全生命周期 | 创建→提交→部分成交→全部成交→对账 | `TEST-055` |
| WS 断线重连 | 断线→重连→订阅恢复→消息序号补单 | `TEST-056` |
| 风控检查链 | 12 道检查逐条触发→拒绝+日志 | `TEST-057` |
| K 线写入+查询 | WS 接收→批量写入→分区裁剪查询 | `TEST-058` |
| Redis 缓存一致性 | 行情缓存→策略读取→风控读取 | `TEST-059` |
| 仓位对账 | WS 推送 vs REST 查询→偏差检测→修复 | `TEST-060` |
| 配置热更新 | Redis PubSub→风控参数更新→即时生效 | `TEST-061` |

---

## 4. OKX API 模拟测试

### 4.1 Mock Server

> **规则 `TEST-070`**：OKX API 测试使用 mock server（基于 `respx` 或 `aiohttp.test_utils`），模拟 OKX REST/WS 响应。

> **规则 `TEST-071`**：mock server 覆盖以下 OKX 接口：
> - REST：下单/撤单/改单/查询/账户/仓位/行情
> - WS：公有频道（K线/深度/成交/标记价/资金费率）
> - WS：私有频道（订单/仓位/账户）

> **规则 `TEST-072`**：mock server 支持模拟以下场景：
> - 正常响应
> - 限频响应（429）
> - 服务器错误（5xx）
> - 认证失败（401）
> - 签名错误（签名校验失败）
> - 超时
> - 断线
> - 部分成交

```python
# tests/mocks/okx_mock_server.py

import respx
from httpx import Response

class OKXMockServer:
    """OKX API mock server。"""

    @respx.mock
    def setup_place_order_success(self) -> None:
        """模拟下单成功。"""
        respx.post("https://www.okx.com/api/v5/trade/order").respond(
            status_code=200,
            json={
                "code": "0",
                "msg": "",
                "data": [{
                    "ordId": "123456789",
                    "clOrdId": "xpr-20260721-001",
                    "sCode": "0",
                    "sMsg": "Order placed",
                }],
            }
        )

    @respx.mock
    def setup_rate_limit_error(self) -> None:
        """模拟限频响应。"""
        respx.post("https://www.okx.com/api/v5/trade/order").respond(
            status_code=429,
            json={"code": "50011", "msg": "Rate limit exceeded", "data": []}
        )

    @respx.mock
    def setup_auth_error(self) -> None:
        """模拟认证失败。"""
        respx.post("https://www.okx.com/api/v5/trade/order").respond(
            status_code=401,
            json={"code": "50102", "msg": "Invalid API key", "data": []}
        )
```

> **规则 `TEST-073`**：OKX 签名测试使用测试向量验证，确保 HMAC-SHA256 签名与 OKX 官方文档一致（依据 `TDS-061`、`PRD-152`）。

```python
# 签名测试向量
@pytest.mark.parametrize(
    "timestamp, method, path, body, expected_sign",
    [
        ("2026-07-21T12:00:00.000Z", "POST", "/api/v5/trade/order",
         '{"instId":"XRP-USDT-SWAP","tdMode":"cross","side":"buy"}',
         "expected_hmac_sha256_hex"),
    ]
)
def test_okx_signature(
    timestamp: str, method: str, path: str, body: str, expected_sign: str
) -> None:
    """OKX HMAC-SHA256 签名应与官方文档一致。"""
    signer = OKXSigner(api_secret="test_secret")
    sign = signer.generate(timestamp, method, path, body)
    assert sign == expected_sign
```

### 4.2 WebSocket 模拟

> **规则 `TEST-074`**：WS 测试使用 `websockets` 库的测试工具或自建 mock WS server，模拟 OKX 推送消息。

> **规则 `TEST-075`**：WS 模拟覆盖以下场景：
> - 正常消息推送（K线/深度/成交/订单/仓位）
> - 连接断开
> - 重连成功
> - 消息序号缺失（补单触发）
> - 心跳超时

---

## 5. 风控测试规范

### 5.1 风控检查全覆盖

> **规则 `TEST-080`**：风控引擎 12 道检查（`PRD-037`~`PRD-048`）每道必须有独立的单元测试，验证：
> - 正常通过场景
> - 阈值触发拒绝场景
> - 边界值场景（恰好等于阈值）
> - 异常输入场景（依据 `RISK-` 规范）

| 风控检查 | 规则依据 | 测试场景 | 规则 ID |
|---------|---------|---------|---------|
| 余额检查 | PRD-037 | 余额充足/不足/边界 | `TEST-081` |
| 保证金检查 | PRD-038 | 保证金充足/不足/边界 | `TEST-082` |
| 持仓上限检查 | PRD-039 | 未超限/超限/边界 | `TEST-083` |
| 日亏检查 | PRD-040 | 未超限/超限/边界 | `TEST-084` |
| 最大回撤检查 | PRD-041 | 未超限/超限/边界 | `TEST-085` |
| 资金费率检查 | PRD-042 | 正常/异常/边界 | `TEST-086` |
| 价差检查 | PRD-043 | 正常/异常/边界 | `TEST-087` |
| 波动率检查 | PRD-044 | 正常/异常/边界 | `TEST-088` |
| 滑点检查 | PRD-045 | 正常/异常/边界 | `TEST-089` |
| API 健康检查 | PRD-046 | 正常/异常/边界 | `TEST-090` |
| 连接状态检查 | PRD-047 | 正常/异常/边界 | `TEST-091` |
| 策略状态检查 | PRD-048 | 正常/异常/边界 | `TEST-092` |

### 5.2 熔断器测试

> **规则 `TEST-093`**：熔断器状态机测试覆盖所有状态转换（NORMAL ↔ TRIPPED），验证：
> - 触发条件正确
> - 熔断后 0 新仓
> - 恢复条件正确
> - 紧急停止执行（3 秒内平仓，依据 `PRD-199`）

```python
class TestCircuitBreaker:
    """熔断器状态机测试。"""

    async def test_circuit_breaks_on_daily_loss_exceeding_threshold(self) -> None:
        """日亏超阈值触发熔断。"""
        breaker = CircuitBreaker(threshold_daily_loss=Decimal("100"))
        breaker.record_loss(Decimal("101"))
        assert breaker.is_tripped() is True

    async def test_no_new_orders_when_circuit_broken(self) -> None:
        """熔断后禁止开新仓。"""
        breaker = CircuitBreaker()
        breaker.trip("日亏超限")
        result = await risk_engine.check_order(sample_order_request)
        assert result.passed is False
        assert "熔断" in result.reason

    async def test_emergency_stop_closes_all_positions_within_3s(self) -> None:
        """紧急停止 3 秒内完成全部平仓。"""
        start = time.monotonic()
        await risk_engine.emergency_stop()
        elapsed = time.monotonic() - start
        assert elapsed < 3.0  # 依据 PRD-199
        assert all(p.size == 0 for p in position_manager.get_all_positions())
```

---

## 6. 资金安全测试

### 6.1 资金安全测试场景

> **规则 `TEST-100`**：资金安全测试是 M5/M6/M8/M9/M11/M13/M14 的硬性验收条件（依据 `PRD-200`）。未通过不得进入下一 Milestone。

> **规则 `TEST-101`**：资金安全测试标记为 `@pytest.mark.fund_safety`，在 CI 中作为独立阶段执行，失败即阻断。

| 测试场景 | 验证内容 | 依据 | 规则 ID |
|---------|---------|------|---------|
| 下单参数校验 | 数量/价格/杠杆边界，拒绝非法参数 | PRD-190 | `TEST-102` |
| 重复下单防护 | clOrdId 幂等性，不产生重复订单 | PRD-191 | `TEST-103` |
| 断线恢复对账 | 重连后仓位/订单与 OKX 一致 | PRD-192 | `TEST-104` |
| 部分成交一致性 | 累计成交量与 OKX 一致 | PRD-193 | `TEST-105` |
| 日亏超限熔断 | 触发后 0 新仓 | PRD-194 | `TEST-106` |
| 回撤超限熔断 | 触发后 0 新仓 | PRD-195 | `TEST-107` |
| 连接异常熔断 | WS 断线超阈值触发熔断 | PRD-196 | `TEST-108` |
| 止损滑点最大亏损 | 滑点下亏损不超过预设上限 | PRD-197 | `TEST-109` |
| 移动止损不回撤 | 移动止损只向有利方向移动 | PRD-198 | `TEST-110` |
| 紧急平仓执行 | 3 秒内完成全部平仓 | PRD-199 | `TEST-111` |

### 6.2 资金安全测试实现

```python
@pytest.mark.fund_safety
class TestFundSafety:
    """资金安全测试。"""

    async def test_order_parameter_validation(
        self, okx_mock: OKXMockServer, order_engine: OrderEngine
    ) -> None:
        """PRD-190: 非法下单参数必须被拒绝。"""
        # 数量为 0
        with pytest.raises(InvalidOrderParameter):
            await order_engine.submit(OrderRequest(size=Decimal("0"), ...))

        # 数量为负
        with pytest.raises(InvalidOrderParameter):
            await order_engine.submit(OrderRequest(size=Decimal("-1"), ...))

        # 价格为 0
        with pytest.raises(InvalidOrderParameter):
            await order_engine.submit(OrderRequest(price=Decimal("0"), ...))

    async def test_duplicate_order_prevention(
        self, okx_mock: OKXMockServer, order_engine: OrderEngine
    ) -> None:
        """PRD-191: 相同 clOrdId 的重复下单不产生重复订单。"""
        okx_mock.setup_place_order_success()
        request = OrderRequest(cl_ord_id="xpr-20260721-001", ...)

        result1 = await order_engine.submit(request)
        result2 = await order_engine.submit(request)  # 相同 clOrdId

        assert result1.order_id == result2.order_id  # 返回同一订单
        assert order_engine.get_order_count() == 1   # 仅 1 笔订单

    async def test_reconnection_reconciliation(
        self, okx_mock: OKXMockServer, order_engine: OrderEngine, ws_client: OKXWSClient
    ) -> None:
        """PRD-192: 断线重连后仓位/订单与 OKX 一致。"""
        # 模拟断线
        await ws_client.disconnect()
        # 模拟期间 OKX 端有订单成交
        okx_mock.setup_order_filled(order_id="123", fill_price=Decimal("0.51"))
        # 重连
        await ws_client.reconnect()
        # 对账
        await order_engine.reconcile()
        # 验证本地状态与 OKX 一致
        assert order_engine.get_position().size == okx_mock.get_okx_position().size
        assert order_engine.get_position().avg_price == okx_mock.get_okx_position().avg_price

    async def test_emergency_stop_completes_within_3s(
        self, risk_engine: RiskEngine, position_manager: PositionManager
    ) -> None:
        """PRD-199: 紧急停止 3 秒内完成全部平仓。"""
        # 建立仓位
        await position_manager.open_position(size=Decimal("100"), ...)
        # 触发紧急停止
        start = time.monotonic()
        await risk_engine.emergency_stop()
        elapsed = time.monotonic() - start
        # 验证
        assert elapsed < 3.0
        assert position_manager.get_total_position_size() == Decimal("0")

    async def test_trailing_stop_only_moves_in_favorable_direction(
        self, strategy: TrendFollowingStrategy
    ) -> None:
        """PRD-198: 移动止损只向有利方向移动。"""
        # 做多，止损从 0.48 上移到 0.50
        strategy.update_trailing_stop(current_price=Decimal("0.55"))
        assert strategy.get_stop_loss() == Decimal("0.50")
        # 价格回落，止损不下移
        strategy.update_trailing_stop(current_price=Decimal("0.52"))
        assert strategy.get_stop_loss() == Decimal("0.50")  # 不回撤
        # 价格继续上涨，止损继续上移
        strategy.update_trailing_stop(current_price=Decimal("0.58"))
        assert strategy.get_stop_loss() == Decimal("0.53")  # 继续上移
```

> **规则 `TEST-112`**：资金安全测试必须在 PR review 中由 Security Review 角色（`AI-102`）额外审查，确认测试场景真实覆盖资金风险。

---

## 7. 回测引擎测试

### 7.1 回测一致性测试

> **规则 `TEST-120`**：回测一致性测试验证"同一策略代码 + 同一历史数据 = 相同结果"（依据 `PRD-201`、`BT-140`）。

> **规则 `TEST-121`**：回测-实盘一致性测试验证"同一策略代码，仅数据源不同"（依据 `PRD-201`、`TDS-121`）。

```python
@pytest.mark.integration
class TestBacktestConsistency:
    """回测一致性测试。"""

    async def test_same_data_same_result(
        self, backtest_engine: BacktestEngine, historical_data: list[Candle]
    ) -> None:
        """同一数据多次回测结果必须一致。"""
        result1 = await backtest_engine.run(historical_data, seed=42)
        result2 = await backtest_engine.run(historical_data, seed=42)
        assert result1 == result2  # 可复现性

    async def test_no_future_function(
        self, backtest_engine: BacktestEngine, historical_data: list[Candle]
    ) -> None:
        """回测不得使用未来数据。"""
        # 在第 100 根 K 线时，信号只使用前 100 根数据
        backtest_engine.run_until(historical_data, index=100)
        signal = backtest_engine.get_last_signal()
        # 验证信号计算时间戳 <= 第 100 根 K 线闭合时间
        assert signal.candle_close_time <= historical_data[99].close_time
```

### 7.2 指标一致性测试

> **规则 `TEST-122`**：指标计算结果与参考库（talib）一致（依据 `PRD-204`、`TDS-101`）。

```python
@pytest.mark.parametrize(
    "indicator, period",
    [
        ("EMA", 12),
        ("EMA", 26),
        ("RSI", 14),
        ("ATR", 14),
        ("ADX", 14),
        ("MACD", (12, 26, 9)),
        ("BollingerBands", (20, 2)),
    ]
)
def test_indicator_matches_talib(indicator: str, period: int | tuple) -> None:
    """自研指标计算结果应与 talib 一致。"""
    data = load_test_data("tests/fixtures/xrp_1h_1000.csv")
    # 自研计算
    xpr_result = xpr_indicators.calculate(indicator, data, period)
    # talib 计算
    talib_result = talib.calculate(indicator, data, period)
    # 允许浮点误差
    assert np.allclose(xpr_result, talib_result, atol=1e-8)
```

---

## 8. 性能测试

### 8.1 性能基准测试

> **规则 `TEST-130`**：性能测试标记为 `@pytest.mark.performance`，验证关键路径延迟满足预算（依据 `TDS-170`、`PRD-131`~`PRD-133`）。

| 测试场景 | 延迟预算 | 规则 ID |
|---------|---------|---------|
| 行情接收→Redis 缓存 | < 5ms | `TEST-131` |
| 信号生成（指标计算+信号判定） | < 50ms | `TEST-132` |
| 风控检查（12 道全检） | < 5ms | `TEST-133` |
| 订单提交（含 OKX API 往返 mock） | < 100ms | `TEST-134` |
| 关键路径总延迟 | < 200ms | `TEST-135` |

```python
@pytest.mark.performance
class TestPerformance:
    """性能基准测试。"""

    async def test_signal_generation_latency(
        self, signal_engine: SignalEngine, benchmark_data: list[Candle]
    ) -> None:
        """信号生成延迟 < 50ms（依据 PRD-132）。"""
        start = time.perf_counter_ns()
        signal = await signal_engine.generate(benchmark_data)
        elapsed_ms = (time.perf_counter_ns() - start) / 1_000_000
        assert elapsed_ms < 50.0, f"信号生成延迟 {elapsed_ms:.2f}ms 超过 50ms 预算"

    async def test_risk_check_latency(
        self, risk_engine: RiskEngine, order_request: OrderRequest
    ) -> None:
        """风控检查延迟 < 5ms（依据 PRD-131）。"""
        start = time.perf_counter_ns()
        await risk_engine.check_order(order_request)
        elapsed_ms = (time.perf_counter_ns() - start) / 1_000_000
        assert elapsed_ms < 5.0, f"风控检查延迟 {elapsed_ms:.2f}ms 超过 5ms 预算"
```

### 8.2 压力测试

> **规则 `TEST-136`**：压力测试验证系统在高负载下的稳定性：
> - 高频行情推送（1000 条/秒）
> - 并发订单提交（串行化验证）
> - 长时间运行（内存不泄漏）

> **规则 `TEST-137`**：压力测试标记为 `@pytest.mark.slow`，可在 CI 中跳过，手动执行。

---

## 9. 测试数据管理

### 9.1 测试数据分类

| 数据类型 | 来源 | 存储位置 | 规则 ID |
|---------|------|---------|---------|
| 历史 K 线 | OKX REST 下载（一次性） | `tests/fixtures/` | `TEST-140` |
| 订单/仓位样本 | 构造 | `tests/fixtures/` | `TEST-141` |
| OKX API 响应样本 | OKX 文档/实际响应 | `tests/fixtures/okx/` | `TEST-142` |
| 风控测试数据 | 构造（含边界值） | `tests/fixtures/risk/` | `TEST-143` |

> **规则 `TEST-144`**：测试数据文件为只读 fixture，测试不得修改 fixture 文件。

> **规则 `TEST-145`**：测试数据不得包含真实 API 密钥或敏感信息（依据 `PRD-151`）。

### 9.2 测试数据生成

> **规则 `TEST-146`**：需要大量随机测试数据时使用固定种子（`random.seed(42)`），确保可复现（依据 `BT-130` 回测可复现性）。

> **规则 `TEST-147`**：K 线测试数据覆盖多种市场状态：趋势上涨/趋势下跌/震荡/极端波动/低波动。

---

## 10. CI 集成

### 10.1 测试阶段

```
CI Pipeline
    │
    ├── Stage 1: 单元测试（fast）
    │   └── pytest -m "unit" --cov
    │
    ├── Stage 2: 集成测试（medium）
    │   └── pytest -m "integration"
    │
    ├── Stage 3: 资金安全测试（critical）
    │   └── pytest -m "fund_safety"
    │
    ├── Stage 4: 性能测试（slow，可选）
    │   └── pytest -m "performance"
    │
    └── Stage 5: 覆盖率检查
        └── 覆盖率 ≥ 90% 行 / 85% 分支
```

> **规则 `TEST-150`**：CI 流水线按阶段执行测试，前阶段失败则后续阶段不执行（快速失败）。

> **规则 `TEST-151`**：资金安全测试（Stage 3）必须全绿，不得跳过（依据 `PRD-200`）。

> **规则 `TEST-152`**：性能测试（Stage 4）在 PR 中可跳过（`--skip-slow`），但在 release 前必须执行。

> **规则 `TEST-153`**：测试报告（JUnit XML + 覆盖率 HTML）作为 CI 制品归档，供审查参考。

### 10.2 预提交钩子

> **规则 `TEST-154`**：开发者本地提交前应运行快速测试（`pytest -m "unit and not slow"`），确保基本质量。

```bash
# .pre-commit-config.yaml（测试部分）
- repo: local
  hooks:
    - id: pytest-fast
      name: pytest (fast unit tests)
      entry: pytest -m "unit and not slow" -x -q
      language: system
      types: [python]
      pass_filenames: false
```

---

## 11. 合规对照清单

| 规则 ID | 规则内容 | 依据 | 验证方式 |
|---------|---------|------|---------|
| `TEST-010` | 测试金字塔比例 | — | 测试数量统计 |
| `TEST-011` | 每个 Milestone 配套测试 | AI-026 | CI 无未测试代码合并 |
| `TEST-013` | 行覆盖率 ≥ 90% | AI-136 | pytest-cov 报告 |
| `TEST-015` | 领域层覆盖率 100% | ARCH-060 | 覆盖率报告 |
| `TEST-016` | 风控引擎覆盖率 100% | — | 覆盖率报告 |
| `TEST-017` | 资金安全路径覆盖率 100% | PRD-200 | 覆盖率报告 |
| `TEST-026` | pytest + pytest-asyncio | AI-134, TDS-036 | pyproject.toml 配置 |
| `TEST-027` | 测试标记分类 | — | pyproject.toml markers |
| `TEST-031` | 单元测试无外部依赖 | — | 无 PG/Redis/网络 import |
| `TEST-045` | 领域层纯单元测试 | ARCH-060 | 测试文件无 mock 外部服务 |
| `TEST-050` | 集成测试用真实 PG+Redis | — | testcontainers fixture |
| `TEST-051` | 集成测试不连真实 OKX | — | respx/mock server |
| `TEST-057` | 风控检查链集成测试 | PRD-037~048 | 集成测试存在 |
| `TEST-073` | OKX 签名测试向量 | TDS-061, PRD-152 | 签名测试通过 |
| `TEST-080` | 风控 12 道检查全覆盖 | PRD-037~048 | 12 个测试类/方法存在 |
| `TEST-093` | 熔断器状态机测试 | PRD-194~196 | 状态转换测试存在 |
| `TEST-100` | 资金安全测试硬性验收 | PRD-200 | CI 阶段 3 全绿 |
| `TEST-101` | 资金安全标记 fund_safety | — | pyproject.toml marker |
| `TEST-111` | 紧急平仓 3 秒内 | PRD-199 | 性能断言 < 3.0s |
| `TEST-120` | 回测可复现性 | PRD-201, BT-130 | 同数据同结果测试 |
| `TEST-122` | 指标一致性 | PRD-204, TDS-101 | talib 对比测试 |
| `TEST-131~135` | 性能延迟预算 | TDS-170, PRD-131~133 | 性能断言 |
| `TEST-145` | 测试数据无密钥 | PRD-151 | Grep fixture 无密钥 |
| `TEST-146` | 随机种子固定 | BT-130 | seed=42 |
| `TEST-150` | CI 分阶段快速失败 | — | CI 配置 |
| `TEST-151` | 资金安全测试不可跳过 | PRD-200 | CI 配置 |
| `TEST-153` | 测试报告归档 | — | CI 制品 |

---

*本文件定义"怎么测"。编码规范见 `04_CODING_STANDARD.md`，风控规范见 `09_RISK_ENGINE_STANDARD.md`，回测规范见 `11_BACKTEST_STANDARD.md`，CI/CD 流水线见 `15_CI_CD_STANDARD.md`。*
