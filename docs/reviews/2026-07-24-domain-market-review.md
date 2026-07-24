# domain/market 模块深度审查报告

- 日期：2026-07-24
- 审查范围：`xpr/domain/market/`（5 个源文件）+ `tests/unit/domain/market/`（5 个测试文件）
- 交叉核验对象：`xpr/ports/market_data_port.py`、`xpr/adapters/database/mappers.py`、`xpr/adapters/database/repositories/candle_repository.py`、`xpr/domain/strategy/base.py`、`xpr/domain/shared/{types,events,constants}.py`
- 审查轮次：domain 模块审查第 3 轮（shared → order → **market** → strategy → risk → account → fund_safety）
- 基线版本：v0.4.0 + 31eff92（shared 落地）+ 129ed31（order 落地）

---

## 一、模块概览

| 文件 | 行数 | 内容 | 被引用方 |
|---|---|---|---|
| `candle.py` | 143 | `CandleInterval` 枚举 + `Candle` 值对象 | ports、adapters/mappers、candle_repository、strategy/base |
| `tick.py` | 59 | `Tick` 值对象 | ports |
| `orderbook.py` | 112 | `OrderBookLevel` + `OrderBook` 值对象 | ports |
| `events.py` | 53 | `MarketEventType` + `MarketEvent`（P0-008） | strategy/base |
| `exceptions.py` | 99 | `MarketDataError` 层次（3 子类） | **零引用（仅测试）** |

模块定位清晰：纯值对象 + 事件抽象 + 异常层次，无实体/聚合根，无外部依赖（仅依赖 shared），符合 ARCH-023 与 ADR-007 的上下文边界。整体质量高，无 P0 问题。

---

## 二、逐文件审查

### 2.1 candle.py

**优点**：Candle 不可变、字段齐全（OHLCV + volume_quote）、6 个派生属性（body/range/shadow/bullish）语义正确且有测试；`CandleInterval` 覆盖 OKX bar 值。

**问题 M-1（P1）：`from_string` 抛 `ValueError`，而 `InvalidIntervalError` 零引用。**
`candle.py:74` 抛裸 `ValueError`，但 `exceptions.py:61` 专门定义了 `InvalidIntervalError("不支持的 K 线周期：{interval}")`——连消息文案都一模一样，却从未被使用。这与 order 审查已裁决采纳的准则（domain 校验失败必须抛领域异常，不抛裸 ValueError）直接冲突。且 `mappers.py:95` 的 `candle_model_to_domain` 调用 `from_string`，DB 脏数据时会抛出无法被 `except MarketDataError` 捕获的裸 ValueError，破坏异常层次的实际价值。
**建议**：`from_string` 改抛 `InvalidIntervalError`，同步更新 docstring 的 Raises 与 `test_from_string_invalid`。

**问题 M-2（P2）：`Candle` 无不变量校验。**
`OrderRequest` 有 `validate()`，而 Candle 完全信任构造方。K 线存在天然不变量：`high >= max(open, close)`、`low <= min(open, close)`、`close_time > open_time`、`volume >= 0`。行情数据来自交易所看似可信，但回测数据源（CSV/第三方）与 DB 回读同样构造 Candle，坏数据会静默污染指标计算（如 `upper_shadow` 出现负值）。BT 回测-实盘一致性是本项目核心诉求。
**建议**：加 `__post_init__` 校验（frozen dataclass 可用），违规抛 `CandleFormatError` 或新增 `InvalidCandleError`。代价：构造热路径多 4 次比较，可忽略。

**问题 M-3（P3）：`milliseconds` 每次调用重建 8 项 dict。**
行情处理热路径中（K 线对齐、缺口检测）可能高频调用。
**建议**：提为模块级 `_INTERVAL_MS: dict[CandleInterval, int]` 常量，property 查表。

### 2.2 orderbook.py

**问题 M-4（P1）：`bid_ask_volume_ratio` 空卖盘返回 `Decimal("0")`，语义错误。**
文档写明"大于 1 表示买盘力量更强"。卖盘为空意味着买方力量极端强（无人卖出），此时返回 0 却会被消费方解读为"买盘极弱"——方向完全相反。这是未来信号/策略层的隐性 bug 源。
**建议**（三选一，请裁决）：
- a) 返回 `Decimal | None`，None 表示不可计算（推荐，显式让消费方处理）；
- b) 空卖盘且买盘非空时返回一个明确的极大哨兵（不推荐，魔法值）；
- c) 抛领域异常（过重，盘口瞬时空是正常情况）。

**问题 M-5（P1）：frozen dataclass 持有可变 `list`。**
`OrderBook.bids/asks: list[OrderBookLevel]`——frozen 只保证字段不可重绑定，`ob.bids.append(...)` 仍可变异，"不可变值对象"承诺形同虚设；且对象不可哈希、不可安全共享（快照被多个协程持有时尤其危险）。
**建议**：改为 `tuple[OrderBookLevel, ...]`。切片/索引/迭代 API 完全兼容，仅构造方需传 tuple（测试与未来适配器同步 `tuple(...)` 包装）。

**问题 M-6（P3）：`spread`/`mid_price` 空盘返回 `Decimal("0")` 哨兵。**
0 处于合法价格域边界，有歧义；但 `best_bid/best_ask` 已提供 None 语义，消费方可自行判空，且 M1 阶段无消费方。**建议维持现状，仅记录**；若 M-4 采纳方案 a，可顺带统一为 None 语义（一致性更好，改动量 +2 处）。

### 2.3 tick.py

无实质问题。`spread_ratio` 零中间价防护正确。字段与 OKX tickers 频道对齐。
**观察（P3）**：`spread`/`mid_price` 逻辑与 OrderBook 重复，但仅 2 个简单属性，抽取共享基类反而增加耦合——维持现状。

### 2.4 events.py

**问题 M-7（P2，设计风险预警，M7 前需决策）：`MarketEvent` 不携带 payload。**
当前 `CANDLE_CLOSED` 事件不含 Candle，策略 `on_market_event` 拿到事件后无法获取 K 线数据——M1 阶段 base 默认返回 None 所以未暴露。M7 实现行情推送时必然需要 `CandleClosedEvent(candle=...)`，届时会撞上 DomainEvent 的 dataclass 默认值约束：**所有子类字段必须有默认值**，而 Candle 没有合理默认值。可选路径：
- a) `candle: Candle | None = None`（丑但可行，消费方需判空）；
- b) DomainEvent 改用 `kw_only=True` 解除默认值约束（影响全部事件子类，属于 shared 变更，需单独裁决）；
- c) 事件只带 `symbol+interval+close_time`，策略回查行情缓存（查询成本+一致性风险）。
**本轮无需改代码**，但建议在报告裁决中预定方向，避免 M7 临时决策。

**观察（P3）**：`symbol=Symbol("")`、`timestamp=Timestamp(0)` 空哨兵默认值——与 order/events.py 同模式，是 DomainEvent 默认值约束的产物，shared 轮已讨论过（用户否决改 TypedDict/结构性变更），维持一致。

### 2.5 exceptions.py

**问题 M-8（P2，讨论项）：`MarketDataTimeoutError` 的领域归属存疑。**
docstring 明言"WebSocket 或 REST 请求超时时抛出"——这是基础设施故障，不是领域规则违背。但考虑：① ports 层只允许依赖 domain，端口实现抛出的异常若要被 use_cases 按领域语义捕获，定义在 domain 是六边形架构常见做法；② order 模块同理保留了类似边界异常。**倾向维持现状**，列出仅为完整性。

**结构一致性**：`message/detail` 模式与 order/exceptions.py 一致，各上下文独立异常基类符合 ADR-007。无问题。

### 2.6 交叉核验发现

**问题 M-9（P1）：`Interval`（NewType str）与 `CandleInterval`（Enum）双轨并存，端口接口不一致。**
`market_data_port.py` 内部自相矛盾：`subscribe_candles/unsubscribe_candles` 用 `Interval`（裸字符串包装，无枚举校验），`fetch_historical_candles` 用 `CandleInterval`。同一端口两种周期类型，适配器实现方必须处理两套，且 `Interval("2x")` 这类非法值在类型层面畅通无阻。
现状盘点：`Interval` 的合法使用面 = `shared/constants.py`（INTERVAL_15M/1H + SUPPORTED_INTERVALS）+ `strategy/signal.py:74` + `mappers.py:182`（signal mapper）+ `candle.py:140`（to_interval_string）。
**建议**：端口统一为 `CandleInterval`（`subscribe/unsubscribe` 改签名）；`Interval` 保留给 signal 上下文与字符串边界（DB 列、常量）。不建议本轮全局消灭 `Interval`（牵动 signal/constants/mapper，收益低）。若采纳，`shared/constants.py` 的 SUPPORTED_INTERVALS 是否迁移为 `frozenset[CandleInterval]` 可作为附带裁决项。

**核验通过项**：
- `mappers.py` Candle 双向映射字段完整（10 字段），`from_string` 复用正确（M-1 修复后异常语义随之改善）；
- `candle_repository.py` 幂等键 `symbol+interval+open_time` 与 Candle 值对象标识语义一致；
- `strategy/base.py` 对 MarketEvent 的消费仅默认实现，P0-008 解耦意图达成（M-7 为后续风险而非现状缺陷）；
- import-linter：market 仅依赖 shared，无上下文间依赖，优于 order（order→account 曾有 PositionSide 依赖，已在上轮消除）。

### 2.7 测试审查

- 5 文件覆盖全部源文件，用例质量良好（含空盘/零值边界、frozen 校验、继承关系）。
- **T-1（P3）**：`test_is_frozen` 使用 `try/except AttributeError + raise AssertionError` 手写模式，应为 `pytest.raises(FrozenInstanceError)`（FrozenInstanceError 是 AttributeError 子类，现写法能过但意图模糊）。此模式在 order/market 多个测试文件中一致存在，若改建议全局统一，本轮可不动。
- **T-2（P2）**：M-1 采纳后 `test_from_string_invalid` 需改断言 `InvalidIntervalError`；M-2 采纳后需补不变量校验用例（high<low 等 4 类非法 K 线）；M-4/M-5 采纳后同步更新 orderbook 测试。

---

## 三、问题汇总与建议裁决

| 编号 | 级别 | 问题 | 建议 | 预估改动 |
|---|---|---|---|---|
| M-1 | P1 | `from_string` 抛裸 ValueError，`InvalidIntervalError` 零引用 | 改抛领域异常（与 order 裁决准则对齐） | 源 1 处 + 测试 1 处 |
| M-4 | P1 | `bid_ask_volume_ratio` 空卖盘返回 0，语义反转 | 返回 `Decimal \| None`（方案 a） | 源 1 处 + 测试 2 处 |
| M-5 | P1 | frozen dataclass 持有可变 list | `bids/asks` 改 `tuple[OrderBookLevel, ...]` | 源 2 处 + 测试构造处 |
| M-9 | P1 | 端口周期类型双轨（Interval vs CandleInterval） | 端口统一 CandleInterval；Interval 留守 signal/常量 | ports 2 签名（无实现方，M1 零破坏） |
| M-2 | P2 | Candle 无不变量校验 | `__post_init__` + 领域异常 | 源 1 处 + 测试 4-5 例 |
| M-7 | P2 | MarketEvent 无 payload，M7 必撞默认值约束 | 本轮仅预定方向（a/b/c 三选一） | 0（决策项） |
| M-8 | P2 | MarketDataTimeoutError 领域归属 | 维持现状 | 0 |
| M-3 | P3 | milliseconds 重建 dict | 模块级常量表 | 源 1 处 |
| M-6 | P3 | spread/mid_price 零哨兵 | 维持；或随 M-4 统一 None | 0 或 2 处 |
| T-1 | P3 | test_is_frozen 手写模式 | 维持（全局统一另议） | 0 |

**无 P0。** 落地任一 P1 均不触碰模块外行为（M-9 的端口在 M1 无实现方，属最低成本窗口——M5/M7 适配器落地后改签名成本将显著上升）。

## 四、模块评分（自评）

- 值对象设计与不可变性意图：9/10（M-5 扣）
- 异常层次完整性：8/10（M-1 抛错不一致、M-8 归属待议）
- 交叉一致性（端口/映射/策略）：7.5/10（M-9 双轨、M-7 未来风险）
- 测试质量：8.5/10（T-1 风格、M-1/2/4/5 采纳后需补）

**综合：8.4/10**（较 order 的 9.1 略低，主要失分在"不可变承诺未兑现"（M-5）与"异常语义未闭环"（M-1/M-9））。无阻断性缺陷，建议在进入 M5 OKX API 前落地 4 项 P1（其中 M-9 在 M1 无实现方属最低成本窗口）。

---

## 五、待用户裁决事项

1. **M-1**：采纳 `from_string` 抛 `InvalidIntervalError`？（建议：采纳）
2. **M-4**：空卖盘比率语义修复选哪种？（推荐 a：返回 `Decimal | None`）
3. **M-5**：`bids/asks` 改 `tuple`？（建议：采纳）
4. **M-9**：端口周期类型统一为 `CandleInterval`？附：`shared/constants.SUPPORTED_INTERVALS` 是否同步迁 `CandleInterval`？（建议：采纳端口统一，SUPPORTED_INTERVALS 迁移请一并裁决）
5. **M-2**：Candle 加不变量校验？（建议：采纳，对齐 BT 一致性诉求）
6. **M-7**：预定 M7 事件 payload 方案（a/b/c）？（本轮不改码，仅定方向）
7. **M-3 / M-6 / M-8 / T-1**：是否一并纳入本轮？（建议：M-3 顺带做；M-6 随 M-4 统一 None；M-8/T-1 维持）

---

## 六、用户裁决与落地（2026-07-24）

用户以架构师视角二次裁决（审查深度 9.5/10、准确性 9.2/10）。自本轮起，结论统一按四类归档：
**P0/P1 立即修复 · P2 进 Backlog · P3 记 ADR/技术债 · Won't Fix 记录原因**。

| 编号 | 用户裁决 | 结论归类 | 落地情况 |
|---|---|---|---|
| M-1 InvalidIntervalError | ✅ 必改 | P1 立即修复 | ✅ 已落地 |
| M-2 Candle Invariant | ✅ 必改（VO 必须永远合法） | P1 立即修复 | ✅ 已落地 |
| M-3 milliseconds 缓存 | ✅ 顺手改 | P2→本轮做 | ✅ 已落地 |
| M-4 bid/ask ratio | ❌ 不采纳 None，需重新设计 | P2 Backlog | 未改，见下 |
| M-5 tuple | ⚠️ 可改但降级 P3 | P3 技术债 | 未改，见下 |
| M-6 spread 返回 0 | ✅ 保持现状 | Won't Fix | 维持 |
| M-7 Event Payload | ✅ 方案 B（Shared Kernel 演进） | P1 立即修复 | ✅ 已落地（ADR-009） |
| M-8 TimeoutError | ✅ 保持现状 | Won't Fix | 维持 |
| M-9 CandleInterval 统一 | ✅ 强烈建议现在改 | P1 立即修复 | ✅ 已落地 |

### 已落地明细

- **M-1**：`CandleInterval.from_string` 抛 `InvalidIntervalError`（原裸 `ValueError`），docstring Raises 同步更新；测试 `test_from_string_invalid` 改断言领域异常并新增 `interval` 属性校验。
- **M-2**：`Candle.__post_init__` 校验 6 项不变量（high≥low、high≥max(o,c)、low≤min(o,c)、close_time>open_time、volume≥0、volume_quote≥0），违规抛新增的 `InvalidCandleError`；新增 `TestCandleInvariants` 7 例。
- **M-3**：`milliseconds` 改查模块级常量 `_INTERVAL_MS`，消除每次调用重建 dict。
- **M-7**：`DomainEvent` 加 `kw_only=True`（ADR-009）。全部 9 个事件子类无需改动，未来可加无默认值 payload 字段。现有构造全为关键字调用，零破坏。
- **M-9**：`market_data_port.subscribe_candles / unsubscribe_candles` 签名 `Interval → CandleInterval`，端口周期类型统一（M1 无实现方，零破坏）。`Interval` 保留给 signal 上下文与字符串边界（`shared/constants`、DB 列）——本轮不迁移 `SUPPORTED_INTERVALS`（signal 仍用字符串边界，无收益）。

### Backlog / 技术债（未在本轮改）

- **M-4（P2 Backlog）**：用户否决 `Decimal | None` 方案，指出空卖盘多为 WS 半更新/快照不完整（数据缺失）而非真实无卖单（盘口异常），二者不应混为 None。倾向 `Decimal("Infinity")` 或新增 `OrderBookImbalance` 枚举明确区分状态。**待专门设计**，M6/M7 行情落地前定稿。
- **M-5（P3 技术债）**：`OrderBook.bids/asks` 改 tuple 降级为可选优化。理由：Python DDD 的不可变性主要靠"应用层不去改"约束，而非 tuple；每次盘口更新 `tuple(...)` 复制反增成本。仅记录，不阻塞。
- **M-6 / M-8 / T-1（Won't Fix）**：spread/mid_price 零哨兵保持、TimeoutError 归属 domain 保持、test_is_frozen 手写模式保持（全局一致，另议再统一）。

### 流程固化

采纳"实现（WorkBuddy）→ 架构裁决（GPT）→ 落地+验证（WorkBuddy）"三角色分离，及四类结论规则，写入后续每轮审查（market → strategy → risk → account → fund_safety → M5）。
