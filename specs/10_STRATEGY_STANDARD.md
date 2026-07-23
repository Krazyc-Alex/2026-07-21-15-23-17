# 10_STRATEGY_STANDARD — 策略引擎规范

> **本文件定义 XPR 量化交易平台的策略引擎——策略基类设计、趋势跟踪策略实现、15m+1H 双周期协同、信号定义与生成、指标库规范、策略状态机、止损/止盈/移动止损、仓位 sizing、三模式统一接口、无未来函数保证。**
>
> 策略引擎是交易决策的核心。依据 `MASTER-024`（趋势跟踪）与 `MASTER-025`（15m+1H 双周期），本文件落地为 `domain/strategy/` 纯逻辑 + `use_cases/strategy/` 编排。
>
> 前置文件：`XPR_MASTER_SPEC.md`、`00_AI_DEVELOPMENT_SPEC.md`、`01_PROJECT_REQUIREMENTS.md`、`02_TECHNICAL_DESIGN.md`、`03_SYSTEM_ARCHITECTURE.md`、`09_RISK_ENGINE_STANDARD.md`

---

## 文档元信息

| 项目 | 值 |
|------|-----|
| 文件 ID | `STRAT-000` |
| 版本 | 1.0.0 |
| 状态 | ACTIVE |
| 最后更新 | 2026-07-21 |
| 落地模块 | `domain/strategy/`（纯逻辑）+ `use_cases/strategy/`（编排） |

> **规则 `STRAT-001`**：策略引擎不得直接调用 OKX API 或数据库。所有外部交互通过端口接口进行（依据 `PRD-069`、`MASTER-010`、`MASTER-014`）。策略引擎只产出 `OrderRequest`，由风控+订单引擎执行。

> **规则 `STRAT-002`**：策略接口三模式统一——回测/模拟/实盘使用同一套策略代码，零修改切换（依据 `PRD-068`、`PRD-001`、决策 D5）。运行模式由 DI 容器注入的端口实现决定（依据 `ARCH-066`、`ARCH-071`）。

---

## 1. 策略架构总览

### 1.1 架构分层

```
use_cases/strategy/orchestrate.py    # 策略编排器（信号→决策→风控→订单）
    │
    ▼
domain/strategy/base.py              # StrategyBase 抽象基类
domain/strategy/trend_following.py   # TrendFollowingStrategy 趋势策略
domain/strategy/signal.py            # Signal 值对象
domain/strategy/state.py             # 策略状态机
domain/strategy/sizing.py            # 仓位 sizing 规则
    │
    ▼
信号引擎（SignalEngine）              # 独立组件，产出 Signal（见第 5 节）
指标库（IndicatorLibrary）            # 独立组件，产出指标值（见第 6 节）
```

| 规则 ID | 要求 |
|---------|------|
| `STRAT-010` | 策略领域层是纯 Python（无 IO/无第三方库），`mypy --strict` 验证（依据 `ARCH-011`） |
| `STRAT-011` | 策略编排器（用例层）负责：接收信号 → 调用策略决策 → 输出 OrderRequest → 交给风控（依据 `ARCH-070`、`TDS-052`） |
| `STRAT-012` | 策略与风控的边界：策略只产出 OrderRequest，不判断风险；风控只判断风险，不产出策略（依据 `RISK-002`、`RISK-131`） |

### 1.2 策略引擎在系统中的位置

```
行情（闭合 K 线）
    │
    ▼
信号引擎（指标计算 + 信号生成）
    │ Signal
    ▼
策略引擎（策略决策：开仓/平仓/止损/止盈）
    │ OrderRequest
    ▼
风控引擎（12 道检查）
    │ Pass
    ▼
订单引擎 → OKX
```

> **规则 `STRAT-013`**：策略引擎只消费信号引擎产出的 `Signal`，不直接计算指标。信号引擎与策略引擎解耦（依据 `PRD-056` 信号事件发布）。

---

## 2. 策略基类设计

依据 `PRD-061`、`TDS-110`。

### 2.1 StrategyBase 接口

```python
# domain/strategy/base.py
from abc import ABC, abstractmethod
from domain.strategy.signal import Signal
from domain.strategy.state import StrategyState
from domain.market.candle import Candle
from domain.order.value_objects import OrderRequest
from typing import Optional

class StrategyBase(ABC):
    """策略抽象基类（满足 STRAT-010 纯领域逻辑）。

    所有策略继承此类，实现 on_signal/on_tick 方法。
    策略基类管理状态机与绩效统计，子类专注决策逻辑。
    """

    @abstractmethod
    async def on_signal(self, signal: Signal) -> Optional[OrderRequest]:
        """收到信号时的策略决策。返回 OrderRequest 或 None。"""
        ...

    @abstractmethod
    async def on_tick(self, candle: Candle) -> Optional[OrderRequest]:
        """收到新 K 线（tick）时的持仓管理。返回止损/止盈 OrderRequest 或 None。"""
        ...

    @property
    @abstractmethod
    def state(self) -> StrategyState:
        """当前策略状态。"""
        ...
```

| 规则 ID | 要求 |
|---------|------|
| `STRAT-020` | 所有策略必须继承 `StrategyBase`，实现 `on_signal` 和 `on_tick`（依据 `PRD-061`） |
| `STRAT-021` | `on_signal` 处理开仓决策（信号驱动），`on_tick` 处理持仓管理（止损/止盈/移动止损，时间驱动） |
| `STRAT-022` | 策略方法返回 `Optional[OrderRequest]`——返回 None 表示本次不交易（依据 `STRAT-001` 不直接执行） |
| `STRAT-023` | 新增策略不改框架代码，只继承基类并注册（依据 `PRD-161`、`ARCH-090`） |

---

## 3. 趋势跟踪策略

依据 `PRD-062`、`MASTER-024`、`TDS-110`。

### 3.1 策略逻辑

趋势跟踪策略基于双周期信号对齐：大周期（1H）定方向，小周期（15m）找入场时机。

```
入场条件（做多示例）：
1. 1H 趋势向上（EMA_fast > EMA_slow，ADX > 阈值）
2. 15m 出现顺势入场信号（回调结束/突破确认）
3. 双周期方向一致
4. 信号强度 ≥ 阈值
5. 风控通过（由风控引擎检查）

出场条件：
1. 止损触发（ATR 倍数）
2. 止盈触发（风险回报比）
3. 移动止损触发
4. 趋势反转（1H 信号翻转）
```

| 规则 ID | 要求 |
|---------|------|
| `STRAT-030` | 趋势策略入场必须满足双周期对齐条件（大周期定方向 + 小周期找入场），单一周期信号不触发开仓（依据 `PRD-053`、`MASTER-025`） |
| `STRAT-031` | 策略参数（EMA 周期/ATR 倍数/ADX 阈值等）必须可配置，不硬编码（依据 `TDS-130` 配置管理） |
| `STRAT-032` | 策略必须有明确的反向信号平仓逻辑——趋势反转时平掉当前仓位（依据 `PRD-064`） |
| `STRAT-033` | 同一时间只持有一个方向的仓位（单向持仓依据 `MASTER-023`），不叠加反向仓位 |

### 3.2 策略参数

| 参数 | 含义 | 默认值 | 规则 ID |
|------|------|--------|---------|
| `ema_fast_period` | 快线 EMA 周期 | 12 | `STRAT-040` |
| `ema_slow_period` | 慢线 EMA 周期 | 26 | `STRAT-041` |
| `atr_period` | ATR 周期 | 14 | `STRAT-042` |
| `atr_stop_multiple` | 止损 ATR 倍数 | 2.0 | `STRAT-043` |
| `atr_profit_multiple` | 止盈 ATR 倍数 | 3.0 | `STRAT-044` |
| `adx_period` | ADX 周期 | 14 | `STRAT-045` |
| `adx_threshold` | ADX 趋势强度阈值 | 25 | `STRAT-046` |
| `signal_strength_threshold` | 信号强度阈值 | 0.6 | `STRAT-047` |
| `risk_per_trade` | 单笔风险比例 | 0.02 | `STRAT-048` |

> **规则 `STRAT-049`**：策略参数通过配置注入（Pydantic Schema 校验），运行时可热更新（依据 `PRD-034`）。参数变更记录审计日志。

> **规则 `STRAT-050`**：策略参数变更后，已持仓的止损/止盈按新参数即时调整（移动止损除外——移动止损只向有利方向移动，依据 `STRAT-150`、`PRD-198`）。

---

## 4. 双周期信号对齐

依据 `PRD-053`、`MASTER-025`、`TDS-102`。

### 4.1 对齐机制

```
1H K 线闭合 → 信号引擎计算 1H 信号（方向：LONG/SHORT/NEUTRAL）
    │
    │ 1H 方向作为"主趋势"
    ▼
15m K 线闭合 → 信号引擎计算 15m 信号（方向 + 强度）
    │
    │ 15m 信号方向与 1H 方向一致 → 入场信号
    │ 15m 信号方向与 1H 方向相反 → 趋势反转/离场信号
    ▼
策略引擎消费对齐后的信号
```

| 规则 ID | 要求 |
|---------|------|
| `STRAT-060` | 1H 信号定义主趋势方向（LONG/SHORT/NEUTRAL），15m 信号定义入场时机（依据 `PRD-053`、`TDS-102`） |
| `STRAT-061` | 仅当 1H 方向非 NEUTRAL 且 15m 方向与 1H 一致时，生成入场信号 |
| `STRAT-062` | 1H 方向翻转时，若持仓方向与原趋势一致，生成离场信号（趋势反转出场） |
| `STRAT-063` | 双周期信号对齐逻辑在信号引擎中实现（`TDS-102`），策略引擎消费对齐后的 `Signal`（依据 `STRAT-013`） |

### 4.2 时间窗口同步

> **规则 `STRAT-064`**：1H K 线每 4 根 15m K 线闭合一次。1H 信号更新后必须重新评估当前持仓的 15m 信号有效性——避免使用过期的 1H 方向。

> **规则 `STRAT-065`**：双周期信号必须基于已闭合 K 线计算（依据 `PRD-057`、`TDS-104`）。1H 当前未闭合 K 线不参与方向判定，防止未来函数。

> **规则 `STRAT-066`**：信号时间戳必须记录生成时的 K 线闭合时间，策略引擎据此判断信号新鲜度。信号过期（超过 2 个 15m 周期）视为失效，不触发开仓。

---

## 5. 信号定义与生成

依据 `PRD-050`~`PRD-057`、`TDS-100`~`TDS-104`。

### 5.1 Signal 值对象

```python
# domain/strategy/signal.py
from dataclasses import dataclass
from enum import Enum
from datetime import datetime

class SignalDirection(Enum):
    LONG = "long"
    SHORT = "short"
    NEUTRAL = "neutral"

class Timeframe(Enum):
    M15 = "15m"
    H1 = "1H"

@dataclass(frozen=True)
class Signal:
    """信号值对象（满足 STRAT-010 纯值对象）。"""
    direction: SignalDirection
    strength: float            # 0.0 ~ 1.0
    timeframe: Timeframe
    candle_close_time: datetime  # 生成信号的 K 线闭合时间
    indicators: dict[str, float]  # 生成信号时的指标快照
```

| 规则 ID | 要求 |
|---------|------|
| `STRAT-080` | 信号必须包含方向（LONG/SHORT/NEUTRAL）、强度（0~1）、周期、闭合时间、指标快照（依据 `PRD-052`） |
| `STRAT-081` | 信号强度由多指标组合计算——方向一致的指标越多，强度越高（依据 `PRD-052`） |
| `STRAT-082` | 信号通过事件总线发布，策略引擎订阅消费（依据 `PRD-056`、`TDS-041`） |

### 5.2 信号生成规则

| 规则 ID | 要求 |
|---------|------|
| `STRAT-083` | 信号生成只使用已闭合 K 线（依据 `PRD-057`、`TDS-104`、`OKX-061`）——`confirm=1` 的 K 线才送入信号引擎 |
| `STRAT-084` | 信号延迟必须 < 100ms（K 线闭合到信号输出，依据 `PRD-132`、`TDS-103`） |
| `STRAT-085` | 信号可回放——历史数据生成的信号与实盘一致（依据 `PRD-055`、`PRD-203`） |
| `STRAT-086` | 信号过滤——资金费率过高/波动率极端时信号可被过滤（依据 `PRD-054`、`RISK-035`、`RISK-037`） |

---

## 6. 指标库规范

依据 `PRD-051`、`TDS-100`、`TDS-101`。

### 6.1 指标接口

```python
# domain/strategy/indicators/base.py
from abc import ABC, abstractmethod

class IndicatorPort(ABC):
    """技术指标接口（满足 STRAT-010，ARCH-093 注册式扩展）。"""

    @abstractmethod
    def calculate(self, candles: list[Candle]) -> float:
        """计算指标值。输入为 K 线序列，输出标量。"""
        ...
```

### 6.2 内置指标

| 指标 | 用途 | 规则 ID |
|------|------|---------|
| EMA | 趋势方向 | `STRAT-100` |
| RSI | 超买超卖/动量 | `STRAT-101` |
| MACD | 趋势动量 | `STRAT-102` |
| ATR | 波动率（止损/sizing） | `STRAT-103` |
| ADX | 趋势强度 | `STRAT-104` |
| BollingerBands | 波动区间 | `STRAT-105` |

| 规则 ID | 要求 |
|---------|------|
| `STRAT-106` | 指标计算结果必须与参考库（如 talib）一致，偏差 < 1e-6（依据 `PRD-204`、`TDS-101`） |
| `STRAT-107` | 指标计算为纯函数（无副作用），相同输入相同输出（依据 `STRAT-085` 可回放） |
| `STRAT-108` | 新增指标实现 `IndicatorPort` 即可注册到信号引擎，不改框架（依据 `PRD-164`、`ARCH-093`） |
| `STRAT-109` | 指标计算如耗时 > 50ms，卸载到线程池（依据 `TDS-011`），不阻塞事件循环 |
| `STRAT-110` | 指标计算输入 K 线数量必须 ≥ 指标周期，不足时返回 None（不产出半成品信号，依据 `AI-060` 异常不静默） |

---

## 7. 策略状态机

依据 `PRD-063`、`TDS-111`。

### 7.1 状态定义

```
WAIT_SIGNAL ──入场信号──→ OPEN_POSITION ──成交──→ MANAGE_POSITION ──平仓──→ CLOSE
     ▲                          │                       │                  │
     │                          │                       │                  │
     └──────────────────────────┘                       │                  │
                       策略暂停/停止 ←──────────────────┘                  │
                                                                          │
     ←──────────────────────── 重新进入等待 ────────────────────────────────┘
```

| 状态 | 含义 | 规则 ID |
|------|------|---------|
| `WAIT_SIGNAL` | 等待入场信号 | `STRAT-120` |
| `OPEN_POSITION` | 已发开仓订单，等待成交 | `STRAT-121` |
| `MANAGE_POSITION` | 持仓中，管理止损/止盈 | `STRAT-122` |
| `CLOSE` | 已发平仓订单，等待成交 | `STRAT-123` |
| `PAUSED` | 策略暂停（不交易，持仓按风控管理） | `STRAT-124` |
| `STOPPED` | 策略停止（不交易不持仓） | `STRAT-125` |

> **规则 `STRAT-126`**：状态转换必须合法，非法转换抛 `IllegalTransitionError`（依据 `TDS-111`）。状态机定义所有合法转换，非法路径直接拒绝。

> **规则 `STRAT-127`**：策略可暂停/恢复/停止（依据 `PRD-066`）。暂停时不开新仓但管理已有仓位；停止时不开新仓且平掉已有仓位。

> **规则 `STRAT-128`**：状态变更必须记录日志，含前/后状态、触发原因（依据 `AI-050`、`PRD-174`）。

---

## 8. 止损/止盈/移动止损

依据 `PRD-064`、`TDS-112`、`PRD-197`、`PRD-198`。

### 8.1 止损

| 项 | 说明 | 规则 ID |
|----|------|---------|
| 计算方式 | ATR 倍数：`entry_price - atr_stop_multiple * ATR`（做多） | `STRAT-140` |
| 执行方式 | 价格触及止损位 → 生成平仓 OrderRequest → 风控 → 市价平仓 | `STRAT-141` |
| 更新规则 | 止损位在持仓期间固定（除移动止损），不随参数变更下移 | `STRAT-142` |

> **规则 `STRAT-143`**：止损单必须 `reduceOnly=true`（依据 `OKX-100`），防止误开反向仓位。

### 8.2 止盈

| 项 | 说明 | 规则 ID |
|----|------|---------|
| 计算方式 | 风险回报比：`entry_price + (stop_distance * risk_reward_ratio)` | `STRAT-144` |
| 执行方式 | 价格触及止盈位 → 平仓 OrderRequest | `STRAT-145` |

### 8.3 移动止损

依据 `PRD-198` 移动止损不回撤。

| 项 | 说明 | 规则 ID |
|----|------|---------|
| 触发条件 | 价格向有利方向移动 N * ATR 时，止损上移 | `STRAT-146` |
| 单向规则 | 移动止损只向有利方向移动，绝不回撤（依据 `PRD-198`） | `STRAT-147` |
| 实现方式 | 维护 `highest_stop` 状态，新止损 = max(新计算值, 当前止损位) | `STRAT-148` |

> **规则 `STRAT-149`**：移动止损更新逻辑：`new_stop = max(new_stop, current_stop)`（做多）。回撤测试必须验证此规则（依据 `RISK-148`、`PRD-198`）。

> **规则 `STRAT-150`**：参数变更后移动止损位不重置——保持当前 `highest_stop`，新参数仅影响后续更新（依据 `STRAT-050`）。

---

## 9. 仓位 sizing

依据 `PRD-065`、`TDS-113`。

### 9.1 sizing 公式

基于固定风险比例（risk_per_trade）+ ATR 止损距离：

```
risk_amount = account_equity * risk_per_trade
stop_distance = atr_stop_multiple * ATR  (价格单位)
position_value = risk_amount / stop_distance  (USDT)
position_qty = position_value / entry_price  (XRP 数量)
position_contracts = position_qty / ctVal  (张数，依据 OKX-081)
position_contracts = round_to_lotSz(position_contracts)  (依据 OKX-088)
```

| 规则 ID | 要求 |
|---------|------|
| `STRAT-160` | 仓位 sizing 基于 ATR 止损距离 + 固定风险比例，不固定仓位大小（依据 `PRD-065`） |
| `STRAT-161` | 计算出的仓位必须受风控约束——持仓上限（`RISK-032`）、保证金上限（`RISK-031`）、仓位上限（`PRD-102` 实盘小仓位） |
| `STRAT-162` | 仓位张数必须按 `lotSz` 取整、≥ `minSz`（依据 `OKX-088`、`OKX-084`、`OKX-085`） |
| `STRAT-163` | 仓位计算不得使用未闭合 K 线的 ATR（依据 `PRD-057`、`STRAT-083`） |
| `STRAT-164` | 仓位 sizing 是纯函数，相同输入相同输出（依据 `STRAT-085` 可回放） |

---

## 10. 三模式统一接口

依据 `PRD-068`、`PRD-001`、`PRD-080`、`TDS-114`、`ARCH-071`。

> **规则 `STRAT-170`**：策略代码不包含任何运行模式判断（无 `if env == "backtest"` 分支）。模式差异由注入的端口实现处理（依据 `PRD-068`、`ARCH-072`）。

> **规则 `STRAT-171`**：回测模式下，DI 容器注入 `MarketDataSimulator`（行情）和 `SimMatchingEngine`（订单），策略/风控/信号引擎代码零改动（依据 `TDS-054`、`ARCH-071`）。

> **规则 `STRAT-172`**：回测-实盘一致性验证——同一策略代码、同一参数、同一历史数据，回测结果必须可复现（依据 `PRD-201`、`PRD-078`）。

> **规则 `STRAT-173`**：模拟盘（paper）使用 OKX demo 环境，策略代码与实盘完全相同，仅凭证和端点不同（依据 `PRD-091`、`OKX-011`、`OKX-016`）。

---

## 11. 无未来函数保证

依据 `PRD-057`、`PRD-079`、`TDS-123`。

> **规则 `STRAT-180`**：策略/信号/指标的所有计算只使用"当前 K 线闭合时刻及之前"的数据。不得访问未来 K 线（依据 `PRD-079`、`PRD-057`）。

> **规则 `STRAT-181`**：信号时间戳 `candle_close_time` 是数据可用性的边界——任何指标/策略计算不得使用 `candle_close_time` 之后的数据（依据 `STRAT-065`、`STRAT-083`）。

> **规则 `STRAT-182`**：回测引擎按时间逐根 K 线推进，每根 K 线闭合后才"解锁"该时点的数据（依据 `BT-` 回测规范、`TDS-123`）。回测框架强制时间顺序，无法越界访问未来。

> **规则 `STRAT-183`**：无未来函数保证必须有自动化测试——构造含未来数据的错误实现，断言测试能检测出来（依据 `PRD-079`、`BT-130`）。

> **规则 `STRAT-184`**：移动止损计算只使用已发生的价格（当前 K 线 high/low），不预测未来价格（依据 `STRAT-147`）。

> **规则 `STRAT-185`**：策略绩效统计（胜率/PnL/回撤）只在平仓后更新，不在持仓中虚增（防止未来函数式美化绩效）。

> **规则 `STRAT-186`**：任何使用 `datetime.now()` 的代码不得出现在策略/信号/指标领域层——时间来源必须是 K 线闭合时间（注入式），确保回测可复现。

---

## 12. 策略绩效统计

依据 `PRD-067`、`TDS-110`。

| 指标 | 计算方式 | 规则 ID |
|------|---------|---------|
| 胜率 | 盈利交易数 / 总交易数 | `STRAT-190` |
| 盈亏比 | 平均盈利 / 平均亏损 | `STRAT-191` |
| 当前回撤 | (权益高点 - 当前权益) / 权益高点 | `STRAT-192` |
| 实时 PnL | 已实现 + 未实现盈亏 | `STRAT-193` |

> **规则 `STRAT-194`**：绩效统计实时更新，供 Dashboard 展示（依据 `PRD-111`、`PRD-067`）。统计计算为增量更新，不重复计算全量。

> **规则 `STRAT-195`**：绩效统计不参与策略决策（不影响开仓/平仓逻辑），仅供展示与监控（依据 `STRAT-012` 策略与风控分离）。

---

## 13. 测试要求

| 规则 ID | 要求 |
|---------|------|
| `STRAT-200` | 策略基类必须有测试，验证状态机转换合法性（`STRAT-126`） |
| `STRAT-201` | 趋势策略必须有完整回测用例，覆盖开仓/管理/平仓全流程（`STRAT-030`~`STRAT-033`） |
| `STRAT-202` | 双周期对齐逻辑必须有单元测试，覆盖对齐/不对齐/反转场景（`STRAT-060`~`STRAT-066`） |
| `STRAT-203` | 信号生成必须有可回放测试——历史数据生成信号与实盘一致（`STRAT-085`、`PRD-203`） |
| `STRAT-204` | 指标计算必须有 talib 对比测试（`STRAT-106`、`PRD-204`） |
| `STRAT-205` | 止损/止盈/移动止损必须有边界测试，验证不回撤（`STRAT-147`、`STRAT-149`、`PRD-198`） |
| `STRAT-206` | 仓位 sizing 必须有边界测试，验证 lotSz 取整与风控约束（`STRAT-161`、`STRAT-162`） |
| `STRAT-207` | 三模式统一必须有集成测试——同策略三模式结果一致性（`STRAT-170`、`PRD-201`） |
| `STRAT-208` | 无未来函数必须有自动化检测测试（`STRAT-183`、`PRD-079`） |

> **规则 `STRAT-209`**：策略相关测试标记 `@pytest.mark.unit`（纯逻辑）或 `@pytest.mark.integration`（编排），CI 中必跑（依据 `AI-105`）。

---

## 14. 合规对照

| 本文件规则 | 对齐依据 |
|-----------|---------|
| `STRAT-001` 不直调 API | `PRD-069`、`MASTER-010`、`MASTER-014` |
| `STRAT-002` 三模式统一 | `PRD-068`、`PRD-001`、D5、`ARCH-066`、`ARCH-071` |
| `STRAT-010~012` 架构分层 | `ARCH-011`、`ARCH-070`、`TDS-052`、`RISK-002`、`RISK-131` |
| `STRAT-013` 信号解耦 | `PRD-056` |
| `STRAT-020~023` 基类 | `PRD-061`、`PRD-161`、`ARCH-090` |
| `STRAT-030~050` 趋势策略 | `PRD-062`、`MASTER-024`、`MASTER-025`、`MASTER-023`、`PRD-053`、`PRD-064`、`TDS-130`、`PRD-034` |
| `STRAT-060~066` 双周期 | `PRD-053`、`MASTER-025`、`TDS-102`、`PRD-057`、`TDS-104`、`OKX-061` |
| `STRAT-080~086` 信号 | `PRD-050`~`PRD-057`、`TDS-100`~`TDS-104`、`TDS-041`、`RISK-035`、`RISK-037` |
| `STRAT-100~110` 指标 | `PRD-051`、`PRD-164`、`PRD-204`、`TDS-100`、`TDS-101`、`ARCH-093`、`TDS-011`、`AI-060` |
| `STRAT-120~128` 状态机 | `PRD-063`、`TDS-111`、`PRD-066`、`AI-050`、`PRD-174` |
| `STRAT-140~150` 止损止盈 | `PRD-064`、`TDS-112`、`PRD-197`、`PRD-198`、`OKX-100`、`RISK-148`、`STRAT-050` |
| `STRAT-160~164` sizing | `PRD-065`、`TDS-113`、`RISK-032`、`RISK-031`、`PRD-102`、`OKX-088`、`PRD-057` |
| `STRAT-170~173` 三模式 | `PRD-068`、`PRD-001`、`PRD-080`、`TDS-114`、`ARCH-071`、`TDS-054`、`PRD-201`、`PRD-078`、`PRD-091`、`OKX-011`、`OKX-016` |
| `STRAT-180~186` 无未来函数 | `PRD-057`、`PRD-079`、`TDS-123`、`BT-130` |
| `STRAT-190~195` 绩效 | `PRD-067`、`PRD-111`、`STRAT-012` |
| `STRAT-200~209` 测试 | `AI-105`、`PRD-198`、`PRD-201`、`PRD-203`、`PRD-204`、`PRD-079` |

---

*本文件定义策略规范。信号/指标是策略的输入源，OKX 对接见 08，风控见 09，回测见 11。*
