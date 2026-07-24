# MS-001 WorkBuddy Execution Prompt v1.0
# XPR 量化交易系统 — Milestone 1 唯一施工指令

> **状态**：Approved with P0 Corrections
>
> **审批日期**：2026-07-22
>
> **审批结论**：MS-001 实施计划架构方向正确，DDD 分层合理，端口适配器模式符合长期演进。批准进入编码阶段，但必须先修正 8 个 P0 问题 + 3 个 P1 优化项。
>
> **本文件是 WorkBuddy 的唯一执行指令**。禁止偏离本文件定义的修正方案和执行步骤。

---

## 0. 执行总则

### 0.1 规范读取顺序

```
specs/XPR_MASTER_SPEC.md          ← 唯一入口
    ↓
specs/00_AI_DEVELOPMENT_SPEC.md   ← AI 行为宪法（13 条红线）
    ↓
specs/02_TECHNICAL_DESIGN.md      ← 技术设计（延迟预算、异步架构）
    ↓
specs/03_SYSTEM_ARCHITECTURE.md   ← 系统架构（端口/适配器/依赖矩阵）
    ↓
specs/05_DIRECTORY_STANDARD.md    ← 目录规范
    ↓
specs/04_CODING_STANDARD.md       ← 编码规范
    ↓
specs/16_MILESTONE.md (MS-001)    ← Milestone 定义
    ↓
本文件 (MS-001 WorkBuddy Execution Prompt v1.0)  ← 施工指令
```

### 0.2 绝对禁止事项

| # | 禁止项 | 依据 |
|---|--------|------|
| B1 | 禁止生成 Demo / 占位 / 示例代码 | `AI-020` |
| B2 | 禁止留 TODO / FIXME / HACK 标记 | `AI-021` |
| B3 | 禁止跳过类型提示（任何 public 函数） | `AI-024` |
| B4 | 禁止跳过异常处理 | `AI-026` |
| B5 | 禁止跳过日志（关键路径必须有 structlog 日志） | `AI-025` |
| B6 | 禁止跳过测试（每个模块必须有对应单元测试） | `AI-026` |
| B7 | 禁止领域层 import 第三方库或基础设施层 | `AI-028`、`ARCH-011` |
| B8 | 禁止硬编码常量（交易对/周期/阈值放 constants.py） | `AI-029` |
| B9 | 禁止修改架构分层或目录结构定义 | 用户指令 |
| B10 | 禁止增加规范未定义的功能模块 | 用户指令 |
| B11 | 禁止跳跃执行步骤（Step N 必须验证通过后才能进入 Step N+1） | 本文件 |
| B12 | 禁止使用 `Any` 类型（除 DI 容器内部存储外） | `AI-024`、本文件 P0-005 |

### 0.3 执行规则

```
Step N 执行
    ↓
Step N 全量验证（ruff + mypy + pytest + lint-imports）
    ↓
验证通过 → 进入 Step N+1
验证失败 → 修复 → 重新验证 → 直到通过
    ↓
禁止跳跃
禁止创造额外模块
禁止修改架构
```

---

## 1. P0 修正方案（8 项，必须全部修正）

### P0-001：Python 包路径统一

**问题**：M1 计划代码示例使用 `from domain.shared.types import Symbol`，但 `pyproject.toml` 配置 `packages = [{include = "xpr"}]`，两者冲突。mypy/pytest/Docker 部署均会失败。

**修正方案**：所有 import 必须使用完整包路径 `from xpr.domain.xxx import Yyy`。

**影响范围**：全部 Python 文件（领域层、端口层、基础设施层、入口层、测试文件）。

**修正前**：
```python
from domain.shared.types import Symbol
from domain.order.value_objects import OrderRequest
from infrastructure.di.container import DIContainer
```

**修正后**：
```python
from xpr.domain.shared.types import Symbol
from xpr.domain.order.value_objects import OrderRequest
from xpr.infrastructure.di.container import DIContainer
```

**验证方式**：
```bash
# 无以下模式出现（不含 xpr. 前缀的裸 domain/ports/infrastructure/use_cases/adapters/entry import）
grep -rn "^from domain\.\|^from ports\.\|^from infrastructure\.\|^from use_cases\.\|^from adapters\.\|^from entry\." xpr/ tests/
# 期望输出：空（零匹配）
```

---

### P0-002：tests 目录移出生产包

**问题**：M1 计划将测试放在 `xpr/tests/` 下，但 `packages = [{include = "xpr"}]` 会导致 `pip install xpr` 包含测试代码。Python 项目标准做法是 tests 放在项目根。

**修正方案**：tests 目录从 `xpr/tests/` 移到项目根 `tests/`。

**修正后目录**：
```
project_root/
├── xpr/                    # 生产包（不含测试）
│   ├── domain/
│   ├── ports/
│   ├── infrastructure/
│   ├── use_cases/
│   ├── adapters/
│   └── entry/
├── tests/                  # 测试代码（不打包）
│   ├── __init__.py
│   ├── conftest.py
│   ├── unit/
│   ├── integration/
│   └── fund_safety/
├── specs/
├── deploy/
├── alembic/
├── docs/
├── pyproject.toml
├── README.md
└── Makefile
```

**pyproject.toml 修正**：
```toml
[tool.pytest.ini_options]
testpaths = ["tests"]          # 修正：从 ["xpr/tests"] 改为 ["tests"]
```

**注意**：`05_DIRECTORY_STANDARD.md` 第 1.1 节中 `xpr/tests/` 的定义需同步更新为 `tests/`（项目根）。此更新在 Step 1 执行时完成。

---

### P0-003：Result 类型使用 TypeAlias

**问题**：`Result = Success[T] | Failure[E]` 在 mypy --strict 下可能报警（需要显式 TypeAlias 声明）。

**修正方案**：

```python
# xpr/domain/shared/result.py
"""Result 类型 — 函数式错误处理。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Generic, TypeAlias, TypeVar

T = TypeVar("T")
E = TypeVar("E")


@dataclass(frozen=True)
class Success(Generic[T]):
    """成功结果。

    Attributes:
        value: 成功携带的值。
    """

    value: T


@dataclass(frozen=True)
class Failure(Generic[E]):
    """失败结果。

    Attributes:
        error: 错误对象。
        reason: 人类可读的失败原因。
    """

    error: E
    reason: str


# 显式 TypeAlias 声明，满足 mypy --strict
Result: TypeAlias = Success[T] | Failure[E]
```

**验证方式**：`mypy --strict xpr/domain/shared/result.py` 零错误。

---

### P0-004：DomainEvent 使用 UUID + 自动时间戳

**问题**：`event_id: str` 要求所有事件创建者手动生成 UUID，容易遗漏。领域事件必须天然唯一。

**修正方案**：

```python
# xpr/domain/shared/events.py
"""领域事件基类。"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4


@dataclass(frozen=True)
class DomainEvent:
    """所有领域事件的基类。

    领域事件是已发生的事实，不可变。
    event_id 和 occurred_at 自动生成，子类无需手动设置。

    Attributes:
        event_id: 事件唯一标识（UUID，自动生成）。
        occurred_at: 事件发生时间（UTC，自动生成）。
        aggregate_id: 聚合根 ID。
        context: 附加上下文（可选）。
    """

    event_id: UUID = field(default_factory=uuid4)
    occurred_at: datetime = field(default_factory=lambda: datetime.now(timezone.utc))
    aggregate_id: str = ""
    context: dict[str, Any] = field(default_factory=dict)
```

**子类事件定义模式**：

```python
# xpr/domain/order/events.py
@dataclass(frozen=True)
class OrderSubmitted(DomainEvent):
    """订单已提交交易所。"""

    client_order_id: ClientOrderId = ClientOrderId("")
    exchange_order_id: ExchangeOrderId = ExchangeOrderId("")
    symbol: Symbol = Symbol("")
    side: OrderSide = OrderSide.BUY
```

**验证方式**：
```python
# 测试：创建事件无需手动指定 event_id 和 occurred_at
event = OrderSubmitted(aggregate_id="order-123")
assert isinstance(event.event_id, UUID)
assert event.occurred_at.tzinfo is not None  # UTC
```

---

### P0-005：DI 容器支持类型注册

**问题**：`dict[str, Any]` 的 key 注册方式在企业级系统中不够类型安全。应支持基于类型的注册和解析。

**修正方案**：

```python
# xpr/infrastructure/di/container.py
"""依赖注入容器。

根据运行模式注入对应的端口实现（ARCH-065、ARCH-066）。
支持类型注册（Type-based registration）和字符串注册（string-based alias）。
"""

from __future__ import annotations

from typing import Any, Callable, Type, TypeVar

T = TypeVar("T")


class ServiceNotFoundError(KeyError):
    """请求的服务未注册。"""


class DIContainer:
    """依赖注入容器。

    支持:
    - 类型注册（register[T] → resolve[T]）
    - 工厂注册（register_factory[T] → 延迟创建）
    - 单例缓存

    推荐使用类型注册方式:
        container.register(MarketDataPort, OKXMarketAdapter())
        adapter = container.resolve(MarketDataPort)

    也兼容字符串别名:
        container.register("market", OKXMarketAdapter())
        adapter = container.resolve("market")
    """

    def __init__(self) -> None:
        self._instances: dict[Any, Any] = {}
        self._factories: dict[Any, Callable[[], Any]] = {}

    def register(self, key: Type[T] | str, instance: T) -> None:
        """注册单例实例。

        Args:
            key: 服务标识（类型或字符串别名）。
            instance: 实例对象。

        Raises:
            ValueError: key 已注册。
        """
        if key in self._instances or key in self._factories:
            raise ValueError(f"服务已注册: {key}")
        self._instances[key] = instance

    def register_factory(self, key: Type[T] | str, factory: Callable[[], T]) -> None:
        """注册工厂函数（延迟创建单例）。

        首次 resolve 时调用工厂创建实例并缓存。

        Args:
            key: 服务标识（类型或字符串别名）。
            factory: 工厂函数，返回实例。

        Raises:
            ValueError: key 已注册。
        """
        if key in self._instances or key in self._factories:
            raise ValueError(f"服务已注册: {key}")
        self._factories[key] = factory

    def resolve(self, key: Type[T] | str) -> T:
        """解析服务。

        优先返回已缓存的单例实例。
        若有工厂且未创建，调用工厂创建并缓存。
        若未注册，抛出 ServiceNotFoundError。

        Args:
            key: 服务标识（类型或字符串别名）。

        Returns:
            服务实例。

        Raises:
            ServiceNotFoundError: 服务未注册。
        """
        if key in self._instances:
            return self._instances[key]  # type: ignore[no-any-return]
        if key in self._factories:
            instance = self._factories[key]()
            self._instances[key] = instance
            del self._factories[key]
            return instance  # type: ignore[no-any-return]
        raise ServiceNotFoundError(f"服务未注册: {key}")

    def has(self, key: Type[T] | str) -> bool:
        """检查服务是否已注册。"""
        return key in self._instances or key in self._factories

    def clear(self) -> None:
        """清空所有注册（用于测试）。"""
        self._instances.clear()
        self._factories.clear()
```

**关键变更**：
1. `key` 类型从 `str` 改为 `Type[T] | str`（支持类型注册）
2. `resolve` 返回类型从 `Any` 改为 `T`（类型安全）
3. 重复注册抛出 `ValueError`（防止意外覆盖）
4. 删除 `resolve_typed` 方法（`resolve` 直接支持类型）

**验证方式**：
```python
# 类型注册测试
container.register(MarketDataPort, mock_adapter)
result = container.resolve(MarketDataPort)
assert result is mock_adapter
```

---

### P0-006：OrderRequest 增加 OKX 永续合约必需字段

**问题**：目标交易品种是 `XRP-USDT-SWAP` 永续合约，但 `OrderRequest` 缺少 `leverage`、`margin_mode`、`td_mode`、`position_side` 等 OKX 永续必需参数。M5 接 OKX API 时会重构。

**规范依据**：`PRD-028`（OKX 永续参数正确设置：tdMode、posSide=net、reduceOnly）、`OKX-091`（posSide 固定 net）、`OKX-099`（单向持仓）、`TDS-085`。

**修正方案**：

```python
# xpr/domain/order/value_objects.py（OrderRequest 部分新增字段）

class MarginMode(Enum):
    """保证金模式（OKX tdMode 映射）。"""
    CROSS = "cross"      # 全仓
    ISOLATED = "isolated"  # 逐仓


class TradeMode(Enum):
    """交易模式（OKX tdMode）。"""
    CROSS = "cross"
    ISOLATED = "isolated"
    CASH = "cash"        # 现货（本系统不使用，仅完整映射）


@dataclass(frozen=True)
class OrderRequest:
    """下单请求（值对象）。

    不可变，包含 OKX 永续合约下单所需的全部参数。

    Attributes:
        symbol: 交易对（如 "XRP-USDT-SWAP"）。
        side: 买卖方向（buy/sell）。
        order_type: 限价/市价。
        size: 数量（合约张数）。
        price: 价格（限价单必填，市价单忽略）。
        time_in_force: 有效期。
        reduce_only: 是否只减仓（平仓时 True，开仓时 False）。
        client_order_id: 客户端订单 ID（幂等键）。
        leverage: 杠杆倍数（1-100）。
        margin_mode: 保证金模式（全仓/逐仓）。
        td_mode: 交易模式（OKX tdMode，与 margin_mode 对应）。
        position_side: 持仓方向（单向模式固定 NET，依据 OKX-099）。
    """

    symbol: Symbol
    side: OrderSide
    order_type: OrderType
    size: Quantity
    price: Price | None = None
    time_in_force: TimeInForce = TimeInForce.GTC
    reduce_only: bool = False
    client_order_id: ClientOrderId | None = None
    leverage: int = 1
    margin_mode: MarginMode = MarginMode.CROSS
    td_mode: TradeMode = TradeMode.CROSS
    position_side: PositionSide = PositionSide.NET
```

**注意**：`PositionSide` 引用 `xpr.domain.account.position.PositionSide`，需确保 import 路径正确（见 P0-007）。

---

### P0-007：PositionSide 精确映射 OKX posSide

**问题**：当前 `NET_LONG` / `NET_SHORT` / `NONE` 无法精确映射 OKX 的 `posSide` 参数值（`net` / `long` / `short` / `none`）。

**规范依据**：`OKX-091`（posSide=net 单向持仓）、`OKX-099`（posSide 固定 net）、`MASTER-023`（单向持仓模式）。

**修正方案**：

```python
# xpr/domain/account/position.py
class PositionSide(Enum):
    """仓位方向。

    OKX posSide 参数值映射：
    - net: 单向持仓模式标识（本系统固定使用，依据 OKX-099）
    - long: 多头持仓（双向模式，本系统不使用，但保留映射）
    - short: 空头持仓（双向模式，本系统不使用，但保留映射）
    - none: 无持仓

    本系统使用单向模式（net），posSide 参数固定为 NET。
    Position.side 字段反映实际持仓方向（LONG/SHORT/NONE），
    由持仓数量的正负值推导。
    """

    LONG = "long"
    SHORT = "short"
    NET = "net"
    NONE = "none"
```

**Position 实体调整**：

```python
@dataclass
class Position:
    """仓位。

    单向持仓模式（MASTER-023），多空双向。
    position_side 参数固定 NET（OKX-099）。
    实际持仓方向由 side 字段表示（LONG/SHORT/NONE）。

    Attributes:
        symbol: 交易对。
        side: 实际持仓方向（LONG/SHORT/NONE，NET 仅用于 OKX 参数映射）。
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
        return self.side in (PositionSide.LONG, PositionSide.SHORT) and self.size > 0
```

---

### P0-008：StrategyBase 解耦 Candle 绑定

**问题**：`on_candle(self, candle: Candle)` 将策略基类绑定到 Candle 类型。未来扩展 tick 策略、orderbook 策略、funding 策略时无法复用。

**规范依据**：`STRAT-020`（实现 on_signal 和 on_tick）、`STRAT-021`（on_signal 处理开仓决策，on_tick 处理持仓管理）。

**修正方案**：

保留 `on_signal` 和 `on_tick` 两个抽象方法（符合 `STRAT-020`/`STRAT-021`），同时新增 `MarketEvent` 统一抽象作为未来扩展点。

```python
# xpr/domain/market/events.py
"""行情事件基类。

统一行情事件的抽象，支持未来扩展（tick/orderbook/funding）。
M1 仅定义基类和 CandleClosed 子类，其他子类在后续 Milestone 添加。
"""

from __future__ import annotations

from dataclasses import dataclass
from enum import Enum

from xpr.domain.shared.events import DomainEvent
from xpr.domain.shared.types import Symbol, Timestamp


class MarketEventType(Enum):
    """行情事件类型。"""
    CANDLE_CLOSED = "candle_closed"
    TICK_UPDATED = "tick_updated"
    ORDERBOOK_UPDATED = "orderbook_updated"
    FUNDING_RATE_UPDATED = "funding_rate_updated"


@dataclass(frozen=True)
class MarketEvent(DomainEvent):
    """行情事件基类。

    所有行情事件的统一抽象。策略引擎通过 on_market_event 消费。

    Attributes:
        event_type: 事件类型。
        symbol: 交易对。
        timestamp: 行情时间戳。
    """

    event_type: MarketEventType = MarketEventType.CANDLE_CLOSED
    symbol: Symbol = Symbol("")
    timestamp: Timestamp = Timestamp(0)
```

```python
# xpr/domain/strategy/base.py
"""策略抽象基类。"""

from __future__ import annotations

from abc import ABC, abstractmethod
from typing import Optional

from xpr.domain.strategy.signal import Signal
from xpr.domain.strategy.state import StrategyState
from xpr.domain.market.candle import Candle
from xpr.domain.market.events import MarketEvent
from xpr.domain.order.value_objects import OrderRequest


class StrategyBase(ABC):
    """策略基类（满足 STRAT-010 纯领域逻辑）。

    所有策略继承此类，实现 on_signal 和 on_tick 方法。
    on_market_event 提供统一的行情事件入口，默认委托到 on_tick。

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
    async def on_signal(self, signal: Signal) -> Optional[OrderRequest]:
        """处理交易信号，返回下单请求或 None（依据 STRAT-021）。

        Args:
            signal: 交易信号。
        """

    @abstractmethod
    async def on_tick(self, candle: Candle) -> Optional[OrderRequest]:
        """处理新 K 线闭合，返回下单请求或 None（依据 STRAT-021）。

        Args:
            candle: 已闭合的 K 线。
        """

    async def on_market_event(self, event: MarketEvent) -> Optional[OrderRequest]:
        """统一行情事件入口。

        默认实现：如果是 CANDLE_CLOSED 类型，委托到 on_tick。
        子类可覆盖此方法处理 tick/orderbook/funding 等事件。

        Args:
            event: 行情事件。
        """
        # 默认实现：M1 阶段仅处理 CandleClosed
        # 子类在 M11 实现具体策略时可覆盖
        return None
```

---

## 2. P1 优化方案（3 项，建议实施）

### P1-1：多环境配置文件

**说明**：`paper → small live` 的严格节奏需要环境隔离。

**实施**：

```
deploy/config/
├── default.yaml           # 默认配置（所有环境共享）
├── development.yaml       # 开发环境覆盖
├── paper.yaml             # 模拟盘环境
└── live.yaml              # 实盘环境
```

`default.yaml` 内容（M1 仅框架，具体值在 M2 填充）：

```yaml
# XPR 默认配置
environment: development

trading:
  symbol: "XRP-USDT-SWAP"
  position_mode: "net"
  leverage: 3

okx:
  rest_url: "https://www.okx.com"
  ws_public_url: "wss://ws.okx.com:8443/ws/v5/public"
  ws_private_url: "wss://ws.okx.com:8443/ws/v5/private"

database:
  host: "localhost"
  port: 5432
  name: "xpr"

redis:
  host: "localhost"
  port: 6379

logging:
  level: "INFO"
  format: "json"
```

---

### P1-2：RuntimeMode 运行模式枚举

**说明**：`STRAT-002` 要求三模式统一（回测/模拟/实盘），需要运行模式标识。

**实施**：

```python
# xpr/domain/shared/environment.py
"""运行模式与环境标识。"""

from __future__ import annotations

from enum import Enum


class RuntimeMode(Enum):
    """系统运行模式。

    三模式统一接口（依据 STRAT-002、PRD-068、PRD-001）：
    - BACKTEST: 回测模式（事件驱动引擎，无真实 IO）
    - PAPER: 模拟盘模式（OKX 模拟环境，真实行情模拟下单）
    - LIVE: 实盘模式（OKX 实盘，真实资金）

    运行模式由 DI 容器注入的端口实现决定（ARCH-066）。
    """

    BACKTEST = "backtest"
    PAPER = "paper"
    LIVE = "live"
```

**文件位置**：`xpr/domain/shared/environment.py`（与 `types.py`、`events.py`、`result.py`、`constants.py` 同级）。

---

### P1-3：资金安全上下文

**说明**：量化系统最大风险不是策略，而是重复下单、API 异常、仓位失控。建议独立资金安全上下文。

**实施**：

```
xpr/domain/fund_safety/
├── __init__.py
├── safety_context.py       # FundSafetyContext — 资金安全上下文
├── safety_checks.py        # SafetyCheckResult, SafetyCheckRule (ABC)
└── exceptions.py           # FundSafetyError → DuplicateOrderError / PositionOverflowError / APIAnomalyError
```

**M1 阶段仅定义骨架**：

```python
# xpr/domain/fund_safety/safety_context.py
"""资金安全上下文。

独立于风控引擎（domain/risk/），专注于资金安全：
- 重复下单检测
- API 异常监控
- 仓位失控防护

风控引擎（domain/risk/）关注交易前检查（余额/保证金/回撤等）。
资金安全（domain/fund_safety/）关注交易后异常检测和防护。
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from xpr.domain.shared.types import Symbol


@dataclass
class FundSafetyContext:
    """资金安全上下文。

    贯穿交易全生命周期的资金安全监控上下文。

    Attributes:
        active_orders: 活跃订单 ID 集合（用于重复下单检测）。
        position_snapshot: 仓位快照（用于仓位失控检测）。
        api_call_count: API 调用计数（用于异常频率检测）。
    """

    active_orders: set[str] = field(default_factory=set)
    position_snapshot: dict[Symbol, Any] = field(default_factory=dict)
    api_call_count: int = 0
```

```python
# xpr/domain/fund_safety/safety_checks.py
"""资金安全检查规则。"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass

from xpr.domain.fund_safety.safety_context import FundSafetyContext


@dataclass(frozen=True)
class SafetyCheckResult:
    """资金安全检查结果。

    Attributes:
        passed: 是否通过。
        check_id: 检查项标识。
        reason: 失败原因。
    """

    passed: bool
    check_id: str
    reason: str = ""


class SafetyCheckRule(ABC):
    """资金安全检查规则抽象基类。

    M1 仅定义接口。具体实现在 M9/M14 中完成。
    """

    @property
    @abstractmethod
    def check_id(self) -> str:
        """检查项唯一标识。"""

    @abstractmethod
    async def check(self, context: FundSafetyContext) -> SafetyCheckResult:
        """执行资金安全检查。"""
```

```python
# xpr/domain/fund_safety/exceptions.py
"""资金安全异常层次。"""

from __future__ import annotations


class FundSafetyError(Exception):
    """资金安全异常基类。"""


class DuplicateOrderError(FundSafetyError):
    """重复下单异常。"""


class PositionOverflowError(FundSafetyError):
    """仓位失控异常。"""


class APIAnomalyError(FundSafetyError):
    """API 异常异常。"""
```

**注意**：`domain/fund_safety/` 是新增的限界上下文，需在 `05_DIRECTORY_STANDARD.md` 的领域层目录中补充定义。

---

## 3. 修正后最终目录结构

```
project_root/
│
├── specs/                           # 规范文档（原 XPR/ 重命名）
│   ├── XPR_MASTER_SPEC.md
│   ├── 00_AI_DEVELOPMENT_SPEC.md
│   └── 01-17_*.md
│
├── xpr/                             # Python 生产包
│   ├── __init__.py
│   ├── domain/                      # 领域层（纯 Python，零外部依赖）
│   │   ├── __init__.py
│   │   ├── shared/
│   │   │   ├── __init__.py
│   │   │   ├── types.py             # Symbol, Timestamp, Price, Quantity...
│   │   │   ├── events.py            # DomainEvent 基类（UUID 自动生成）
│   │   │   ├── result.py            # Result[T] (TypeAlias)
│   │   │   ├── environment.py       # RuntimeMode 枚举（P1-2）
│   │   │   └── constants.py         # 领域常量
│   │   ├── order/
│   │   │   ├── __init__.py
│   │   │   ├── value_objects.py     # OrderRequest（含永续字段 P0-006）
│   │   │   ├── entities.py          # Order, Fill
│   │   │   ├── state_machine.py     # OrderStateMachine
│   │   │   ├── events.py            # OrderSubmitted, OrderFilled...
│   │   │   └── exceptions.py        # OrderError 层次
│   │   ├── risk/
│   │   │   ├── __init__.py
│   │   │   ├── rules.py             # RiskCheckResult, RiskRule (ABC)
│   │   │   ├── circuit_breaker.py   # CircuitBreaker
│   │   │   ├── events.py            # RiskTriggered, CircuitBroken
│   │   │   └── exceptions.py        # RiskError 层次
│   │   ├── strategy/
│   │   │   ├── __init__.py
│   │   │   ├── base.py              # StrategyBase（含 on_market_event P0-008）
│   │   │   ├── signal.py            # Signal, SignalDirection
│   │   │   ├── state.py             # StrategyStateMachine
│   │   │   ├── sizing.py            # SizingRule (ABC)
│   │   │   └── exceptions.py        # StrategyError
│   │   ├── market/
│   │   │   ├── __init__.py
│   │   │   ├── candle.py            # Candle, CandleInterval
│   │   │   ├── tick.py              # Tick
│   │   │   ├── orderbook.py         # OrderBook, OrderBookLevel
│   │   │   ├── events.py            # MarketEvent（P0-008）
│   │   │   └── exceptions.py        # MarketDataError
│   │   ├── account/
│   │   │   ├── __init__.py
│   │   │   ├── balance.py           # Balance
│   │   │   ├── position.py          # Position, PositionSide（P0-007）
│   │   │   └── exceptions.py        # AccountError 层次
│   │   └── fund_safety/             # 资金安全上下文（P1-3）
│   │       ├── __init__.py
│   │       ├── safety_context.py    # FundSafetyContext
│   │       ├── safety_checks.py     # SafetyCheckRule (ABC)
│   │       └── exceptions.py        # FundSafetyError 层次
│   ├── ports/                       # 端口接口层（ABC，只 import 领域层）
│   │   ├── __init__.py
│   │   ├── order_port.py
│   │   ├── market_data_port.py
│   │   ├── account_port.py
│   │   ├── risk_port.py
│   │   ├── repository_port.py
│   │   └── notification_port.py
│   ├── use_cases/                   # 用例层（M1 仅目录骨架）
│   │   ├── __init__.py
│   │   ├── strategy/__init__.py
│   │   ├── risk/__init__.py
│   │   ├── order/__init__.py
│   │   └── market/__init__.py
│   ├── adapters/                    # 适配器层（M1 仅目录骨架）
│   │   ├── __init__.py
│   │   ├── okx/__init__.py
│   │   ├── database/__init__.py
│   │   ├── redis/__init__.py
│   │   └── backtest/__init__.py
│   ├── infrastructure/              # 基础设施层
│   │   ├── __init__.py
│   │   ├── di/
│   │   │   ├── __init__.py
│   │   │   └── container.py         # DIContainer（类型注册 P0-005）
│   │   ├── config/__init__.py       # M2 填充
│   │   └── logging/__init__.py      # M3 填充
│   └── entry/                       # 入口层
│       ├── __init__.py
│       ├── bootstrap.py             # 系统启动器骨架
│       ├── cli/__init__.py
│       ├── dashboard/__init__.py
│       └── backtest/__init__.py
│
├── tests/                           # 测试代码（项目根，不打包）
│   ├── __init__.py
│   ├── conftest.py                  # 全局 fixture
│   ├── unit/
│   │   ├── __init__.py
│   │   ├── conftest.py
│   │   ├── domain/
│   │   │   ├── __init__.py
│   │   │   ├── shared/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── test_types.py
│   │   │   │   ├── test_events.py
│   │   │   │   ├── test_result.py
│   │   │   │   └── test_environment.py
│   │   │   ├── order/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── test_value_objects.py
│   │   │   │   ├── test_entities.py
│   │   │   │   ├── test_state_machine.py
│   │   │   │   └── test_events.py
│   │   │   ├── risk/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── test_rules.py
│   │   │   │   └── test_circuit_breaker.py
│   │   │   ├── strategy/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── test_signal.py
│   │   │   │   └── test_state.py
│   │   │   ├── market/
│   │   │   │   ├── __init__.py
│   │   │   │   ├── test_candle.py
│   │   │   │   └── test_market_events.py
│   │   │   ├── account/
│   │   │   │   ├── __init__.py
│   │   │   │   └── test_position.py
│   │   │   └── fund_safety/
│   │   │       ├── __init__.py
│   │   │       └── test_safety_context.py
│   │   └── infrastructure/
│   │       ├── __init__.py
│   │       └── di/
│   │           ├── __init__.py
│   │           └── test_container.py
│   ├── integration/
│   │   ├── __init__.py
│   │   └── conftest.py
│   └── fund_safety/
│       ├── __init__.py
│       └── conftest.py
│
├── deploy/                          # 部署配置
│   ├── docker/
│   │   ├── Dockerfile               # 多阶段构建
│   │   └── docker-compose.dev.yml   # 开发环境 PG + Redis
│   ├── config/                      # 多环境配置（P1-1）
│   │   ├── default.yaml
│   │   ├── development.yaml
│   │   ├── paper.yaml
│   │   └── live.yaml
│   └── scripts/
│       ├── start.sh
│       ├── stop.sh
│       └── healthcheck.sh
│
├── alembic/                         # 数据库迁移（M4 填充）
│   └── .gitkeep
│
├── docs/                            # 设计文档
│   └── M1_IMPLEMENTATION_PLAN.md    # 本文件的上游计划
│
├── pyproject.toml                   # 项目配置
├── .env.example                     # 环境变量模板
├── .gitignore
├── .pre-commit-config.yaml          # pre-commit 钩子
├── Makefile
├── README.md
└── .github/
    └── workflows/
        └── ci.yml                   # CI 流水线
```

**文件数变更**：
- 原 M1 计划：90 个文件
- 修正后：~98 个文件（+fund_safety 4 个 +environment 1 个 +market/events.py 1 个 +多环境配置 3 个 +test_environment/test_market_events/test_safety_context 3 个）

---

## 4. 七步执行流程

### Step 1：项目初始化与目录结构

**操作**：
1. `XPR/` → `specs/`（重命名规范目录）
2. 创建 `xpr/` 包根目录及全部子目录（含 `domain/fund_safety/`、`domain/shared/environment.py`）
3. 创建项目根 `tests/` 目录（**不在 `xpr/` 内**）
4. 创建 `deploy/`、`alembic/`、`docs/`、`.github/workflows/` 目录
5. 创建所有 `__init__.py` 文件（`DIR-060`），每个含模块 docstring
6. 创建 `.gitignore`、`README.md`
7. 更新 `specs/05_DIRECTORY_STANDARD.md` 第 1.1 节：`xpr/tests/` → `tests/`（项目根），补充 `domain/fund_safety/` 目录定义

**验证**：
```bash
# 目录结构与第 3 节完全一致
find xpr/ -type f -name "*.py" | sort
find tests/ -type f -name "*.py" | sort
# xpr/ 下无 tests/ 目录
test ! -d xpr/tests && echo "PASS" || echo "FAIL"
```

---

### Step 2：领域层实现

**操作**：按修正后的代码模式实现 7 个限界上下文（shared + order + risk + strategy + market + account + fund_safety）。

**关键修正点**：
1. **所有 import 使用 `from xpr.domain.xxx import yyy`**（P0-001）
2. `domain/shared/result.py`：使用 `TypeAlias`（P0-003）
3. `domain/shared/events.py`：`event_id: UUID`，`occurred_at` 自动生成（P0-004）
4. `domain/shared/environment.py`：`RuntimeMode` 枚举（P1-2）
5. `domain/order/value_objects.py`：`OrderRequest` 含永续字段（P0-006）
6. `domain/account/position.py`：`PositionSide` 精确映射 OKX（P0-007）
7. `domain/market/events.py`：`MarketEvent` 统一抽象（P0-008）
8. `domain/strategy/base.py`：含 `on_market_event` 方法（P0-008）
9. `domain/fund_safety/`：资金安全骨架（P1-3）

**验证**：
```bash
# 领域层零外部依赖
mypy --strict xpr/domain/
# import-linter domain-isolation 契约
lint-imports
# 无裸 import（不含 xpr. 前缀）
grep -rn "^from domain\.\|^from ports\.\|^from infrastructure\." xpr/domain/
# 期望：零匹配
```

---

### Step 3：端口接口层实现

**操作**：实现 6 个端口 ABC。

**关键点**：
1. 端口只 import `xpr.domain.*` + stdlib（`ARCH-053`）
2. 每个方法有完整 docstring + type hint
3. `OrderPort.place_order` 参数使用修正后的 `OrderRequest`（含永续字段）

**验证**：
```bash
mypy --strict xpr/ports/
# import-linter port-purity 契约
lint-imports
```

---

### Step 4：DI 容器骨架

**操作**：实现修正后的 `DIContainer`（P0-005）。

**关键修正点**：
1. `key` 类型 `Type[T] | str`
2. `resolve` 返回 `T`
3. 重复注册抛 `ValueError`
4. 删除 `resolve_typed` 方法

**验证**：
```bash
pytest tests/unit/infrastructure/di/test_container.py -v
```

**必须通过的测试用例**：
1. 类型注册 → resolve 返回同一实例
2. 字符串注册 → resolve 返回同一实例
3. 工厂注册 → 首次 resolve 调用工厂
4. 工厂结果缓存
5. 未注册 → ServiceNotFoundError
6. 重复注册 → ValueError
7. has() 正确返回
8. clear() 清空

---

### Step 5：工程配置文件

**操作**：
1. `pyproject.toml`：修正 `testpaths = ["tests"]`
2. `.env.example`
3. `Makefile`
4. `.pre-commit-config.yaml`
5. `.github/workflows/ci.yml`

**验证**：
```bash
ruff format --check xpr/ tests/
ruff check xpr/ tests/
mypy --strict xpr/
lint-imports
```

---

### Step 6：Docker 开发环境

**操作**：
1. `deploy/docker/Dockerfile`：多阶段构建（非 root + tini）
2. `deploy/docker/docker-compose.dev.yml`：仅 PG + Redis
3. `deploy/config/`：4 个环境配置文件（P1-1）
4. `deploy/scripts/`：start/stop/healthcheck

**验证**：
```bash
docker compose -f deploy/docker/docker-compose.dev.yml up -d
# PG 健康检查
docker compose -f deploy/docker/docker-compose.dev.yml exec postgres pg_isready
# Redis 健康检查
docker compose -f deploy/docker/docker-compose.dev.yml exec redis redis-cli ping
docker compose -f deploy/docker/docker-compose.dev.yml down
```

---

### Step 7：测试编写

**操作**：
1. `tests/conftest.py`：全局 fixture
2. `tests/unit/`：领域层 + DI 容器单元测试
3. `tests/integration/`、`tests/fund_safety/`：目录骨架 + conftest

**新增测试文件**（相比原 M1 计划）：
- `tests/unit/domain/shared/test_environment.py`：RuntimeMode 枚举测试
- `tests/unit/domain/market/test_market_events.py`：MarketEvent 测试
- `tests/unit/domain/fund_safety/test_safety_context.py`：资金安全上下文测试

**测试规范**：
- AAA 三段式（`CODE-120`）
- 命名 `test_{被测方法}_{场景}`（`CODE-121`）
- 单一行为（`CODE-122`）
- 覆盖率 >= 90%（`CODE-123`）

**验证**：
```bash
pytest -m "unit and not slow" --cov=xpr --cov-report=term-missing --cov-fail-under=90
```

---

## 5. 每步完成后的全量验证

每个 Step 完成后，运行以下全量验证命令。**任一失败则修复后重新验证，不可跳过**：

```bash
# 1. 代码格式
ruff format --check xpr/ tests/

# 2. 代码检查
ruff check xpr/ tests/

# 3. 类型检查
mypy --strict xpr/

# 4. 架构依赖检查
lint-imports

# 5. 单元测试 + 覆盖率
pytest -m "unit and not slow" --cov=xpr --cov-report=term-missing --cov-fail-under=90
```

---

## 6. 验收清单

### 6.1 M1 验收标准（MS-001）

| # | 验收项 | 验证方式 | 通过条件 |
|---|--------|---------|---------|
| AC1 | 目录结构符合修正后定义 | `find xpr/ tests/ -type f` | 与第 3 节完全一致 |
| AC2 | 领域层零外部依赖 | `mypy --strict xpr/domain/` + `lint-imports` | 零错误 |
| AC3 | 所有 import 使用 xpr. 前缀 | `grep` 检查 | 零裸 import |
| AC4 | tests 在项目根（不在 xpr/ 内） | `test ! -d xpr/tests` | PASS |
| AC5 | DI 容器支持类型注册 | `pytest test_container.py` | 全绿 |
| AC6 | OrderRequest 含永续字段 | 代码检查 | leverage/td_mode/position_side 存在 |
| AC7 | PositionSide 映射 OKX | 代码检查 | LONG/SHORT/NET/NONE |
| AC8 | DomainEvent UUID 自动生成 | 单元测试 | event_id 自动填充 |
| AC9 | docker-compose up 启动 PG+Redis | `docker compose up -d` | 无报错 |
| AC10 | CI 流水线骨架运行 | `ruff + mypy + lint-imports + pytest` | 全绿 |
| AC11 | 覆盖率 >= 90% | `pytest --cov-fail-under=90` | 通过 |
| AC12 | StrategyBase 含 on_market_event | 代码检查 | 方法存在 |

### 6.2 P0 修正验收

| P0 | 验收方式 |
|----|---------|
| P0-001 | `grep -rn "^from domain\.\|^from ports\." xpr/ tests/` → 零匹配 |
| P0-002 | `test ! -d xpr/tests` → PASS |
| P0-003 | `mypy --strict xpr/domain/shared/result.py` → 零错误 |
| P0-004 | 单元测试：创建事件无需手动 event_id |
| P0-005 | 单元测试：`container.register(Type, instance)` + `container.resolve(Type)` |
| P0-006 | 代码检查：OrderRequest 含 leverage/margin_mode/td_mode/position_side |
| P0-007 | 代码检查：PositionSide 有 LONG/SHORT/NET/NONE |
| P0-008 | 代码检查：StrategyBase 有 on_market_event + MarketEvent 类存在 |

---

## 7. 红线检查表

编码完成后，对照以下红线逐条检查：

| 红线 | 检查方式 | 通过条件 |
|------|---------|---------|
| `AI-020` 不生成 demo 代码 | 全文件扫描 | 无 demo/placeholder/example 标记 |
| `AI-021` 不留 TODO | `grep -rn "TODO\|FIXME\|HACK" xpr/` | 零匹配 |
| `AI-024` 不跳过类型提示 | `mypy --strict` | 零错误 |
| `AI-025` 不跳过日志 | 关键路径检查 | structlog 日志存在 |
| `AI-026` 不跳过测试 | `pytest --cov-fail-under=90` | 通过 |
| `AI-028` 领域层不 import 基础设施 | `lint-imports` | domain-isolation 通过 |
| `AI-029` 不硬编码 | 代码审查 | 常量在 constants.py |
| `AI-030` 不用 Any（除 DI 内部） | `grep -rn ": Any" xpr/domain/` | 零匹配 |
| `AI-031` 异常有层次 | 代码检查 | 异常继承关系正确 |
| `AI-032` 配置外部化 | 代码检查 | 无硬编码 URL/密钥 |

---

## 8. import-linter 契约（修正后）

```toml
# pyproject.toml [tool.importlinter] 部分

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

## 9. 执行顺序图

```
Step 1: 目录结构 + specs 重命名
  │    验证: tree 对照第 3 节 + xpr/ 下无 tests/
  ↓
Step 2: 领域层实现（7 上下文 + P0 修正）
  │    验证: mypy --strict + import-linter + grep 裸 import
  ↓
Step 3: 端口接口层（6 ABC）
  │    验证: mypy --strict + import-linter port-purity
  ↓
Step 4: DI 容器（类型注册 P0-005）
  │    验证: pytest test_container.py（8 用例）
  ↓
Step 5: 工程配置（pyproject.toml + CI + pre-commit）
  │    验证: ruff + mypy + lint-imports
  ↓
Step 6: Docker 开发环境 + 多环境配置
  │    验证: docker-compose up + PG/Redis 健康检查
  ↓
Step 7: 测试编写（~95 用例 + 新增 P0/P1 测试）
       验证: pytest --cov-fail-under=90
```

---

## 10. 禁止行为清单（最终确认）

WorkBuddy 在执行本指令时，以下行为绝对禁止：

1. **禁止**创建本文件未定义的模块或文件
2. **禁止**修改架构分层（domain/ports/use_cases/adapters/infrastructure/entry）
3. **禁止**在领域层使用任何第三方库
4. **禁止**使用 `Any` 类型（DI 容器内部存储除外）
5. **禁止**留 TODO/FIXME/HACK
6. **禁止**跳过任何 Step 的验证
7. **禁止**在验证失败时继续下一步
8. **禁止**修改 specs/ 目录下的规范文档内容（除 Step 1 更新 05 的目录结构）
9. **禁止**创建新的规范文档
10. **禁止**生成与本文件修正方案不一致的代码

---

*本文件是 MS-001 的唯一施工指令。WorkBuddy 必须严格按本文件执行。*
