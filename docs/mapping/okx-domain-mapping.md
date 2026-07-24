# OKX ↔ XPR Domain 映射表

> **文件 ID**：`MAP-001`
> **状态**：✅ **Frozen（M5 Contract Frozen v1.0，C1 通过）**
> **适用范围**：`adapters/okx/` 实现 `OrderPort` / `MarketDataPort` / `AccountPort` 时的 DTO 映射
> **依据**：`specs/08_OKX_API_STANDARD.md`（OKX-001~189）、`xpr/ports/*`、`xpr/domain/*`
>
> **本表是 M5 Contract Freeze Checklist 第 1 项交付物**。所有映射集中在 `adapters/okx/dto.py` 实现，必须有单元测试覆盖（`OKX-062`、`OKX-182`）。

---

## 1. 映射纪律（全局约束）

| # | 纪律 | 规则 ID | 说明 |
|---|------|---------|------|
| M-1 | 单向映射 | `OKX-062` | OKX 原始 JSON → 领域类型，集中在 `dto.py`，禁止散落各处 |
| M-2 | 枚举不双轨 | CDC-4 / `OKX-061` | 领域侧统一用 `CandleInterval` 枚举；OKX `candle15m`/`candle1H` 字符串在 `dto.py` 内向枚举收敛，禁止领域层出现裸 `"15m"`/`"1H"` 字符串分支 |
| M-3 | 数值精度 | `PRD-028` | 价格/数量一律 `Decimal`（`Price`/`Quantity` 为 `NewType[Decimal]`）；禁止用 `float` 承载金额 |
| M-4 | NewType 构造 | `AI-030` | `Symbol`/`Price`/`Quantity`/`ClientOrderId`/`ExchangeOrderId` 必须用对应 `Decimal(str(...))` / `str(...)` 构造，禁止隐式传裸值 |
| M-5 | 单向持仓 | `OKX-099` | `posSide` 恒为 `net`（OKX 账户模式），领域 `PositionSide.NET`；双向 `long/short` 仅保留映射不启用 |
| M-6 | 不变量前置 | `OKX-088` | `sz` 按 `lotSz` 取整、`px` 按 `tickSz` 取整在**领域校验阶段**拒绝非法订单，适配器不兜底 |
| M-7 | 时区统一 | `OKX-029` | OKX 时间戳为 Unix 毫秒（int）→ 领域 `Timestamp`（`NewType[int]`）；ISO8601 仅用于签名 header |
| M-8 | 模式 ≠ 方向 | `MAP-001-Issue01` | OKX `posSide`（账户模式，恒 `net`）与持仓方向（LONG/SHORT，由 `pos` 正负推导）是**两个概念**，禁止混用 `PositionSide` 表达两者（详见 Issue 01） |
| M-9 | 未闭合 K 线不进信号 | `MAP-001-Issue02` | `confirm=0` 的 K 线仅缓存/展示，**禁止**进入 `StrategyEngine` / `SignalGenerator`（详见 Issue 02） |

---

## 2. 订单（OrderPort 映射）

### 2.1 下单请求：领域 `OrderRequest` → OKX POST body

| OKX 字段 | 类型 | 来源（领域） | 映射规则 | 规则 ID |
|----------|------|--------------|----------|---------|
| `instId` | str | `OrderRequest.symbol` | `Symbol` 原为 `XRP-USDT-SWAP`，直接透传 | `OKX-089` |
| `tdMode` | str | `OrderRequest.td_mode` | `TradeMode.CROSS` → `"cross"` / `ISOLATED` → `"isolated"` | `OKX-090` |
| `posSide` | str | `OrderRequest.position_side` | 恒为 `"net"`（`PositionSide.NET`，M-5/M-8） | `OKX-091`、`OKX-099` |
| `side` | str | `OrderRequest.side` | `OrderSide.BUY` → `"buy"` / `SELL` → `"sell"` | `OKX-092` |
| `ordType` | str | `OrderRequest.order_type` | `LIMIT`→`"limit"` / `MARKET`→`"market"` | `OKX-093` |
| `sz` | str | `OrderRequest.size` | `Quantity` → `str(Decimal)`，按 `lotSz` 取整 | `OKX-094`、`OKX-084` |
| `px` | str | `OrderRequest.price` | 限价单必填，`Price` → `str(Decimal)` 按 `tickSz` 取整；市价单省略 | `OKX-095` |
| `reduceOnly` | bool | `OrderRequest.reduce_only` | 平仓 `True` / 开仓 `False` | `OKX-096`、`OKX-100` |
| `clOrdId` | str | `OrderRequest.client_order_id` | `ClientOrderId` 透传，作为幂等键；为空时由适配器生成 | `OKX-097` |
| `lever` | str | `OrderRequest.leverage` | `int` → `str`；与 `set_leverage` 保持一致 | `OKX-090` |

### 2.2 订单响应 / 状态推送：OKX → 领域

| OKX 字段 | 类型 | 领域目标 | 映射规则 | 规则 ID |
|----------|------|----------|----------|---------|
| `ordId` | str | `Order.exchange_order_id` (`ExchangeOrderId`) | 透传，绑定本地 `Order` | `OKX-108` |
| `clOrdId` | str | `Order.client_order_id` (`ClientOrderId`) | 幂等键回填 | `OKX-108` |
| `instId` | str | `Order.symbol` (`Symbol`) | 透传 | `OKX-089` |
| `side` | str | `Order.side` (`OrderSide`) | `"buy"`/`"sell"` 反向映射 | `OKX-092` |
| `ordType` | str | `Order.order_type` (`OrderType`) | `"limit"`/`"market"`/`"post_only"` 反向映射 | `OKX-093` |
| `px` | str | `Order.price` (`Price`) | `Decimal(str)` | `OKX-095` |
| `sz` | str | `Order.size` (`Quantity`) | `Decimal(str)` | `OKX-094` |
| `avgPx` | str | `Order.avg_fill_price` (`Price`) | 成交均价 `Decimal(str)` | `OKX-074` |
| `fillSz` / `accFillSz` | str | `Order.filled_size` (`Quantity`) | 累计成交 `Decimal(str)` | `OKX-074` |
| `state` | str | `Order.status` (`OrderStatus`) | 见下方状态机表（`OKX-074~078`） | `OKX-074` |
| `lever` | str | `Order` 杠杆上下文 | `int` → 仅校验，不由订单实体持有 | `OKX-090` |
| `reduceOnly` | bool | `OrderRequest.reduce_only` | 透传 | `OKX-096` |
| `cCode`/`sCode` | str | `Result[Order, AdapterError]` | `code!=0` 或 `sCode!=0` → `Failure(error=OKXXxxError(...), reason=...)`（C8，非 `str`） | `OKX-110`、`OKX-111`、`C8` |

### 2.3 订单状态机映射（OKX `state` → 领域 `OrderStatus`）

| OKX `state` | 领域 `OrderStatus` | 规则 ID |
|-------------|-------------------|---------|
| `live` | `SUBMITTED` | `OKX-074` |
| `partially_filled` | `PARTIAL_FILL` | `OKX-075` |
| `filled` | `FILLED` | `OKX-076` |
| `canceled` / `mmp_canceled` | `CANCELLED` | `OKX-077`、`OKX-078` |
| `rejected` | `REJECTED` | `OKX-079` |

> **校验**：状态转换必须经由 `OrderStateMachine.transition()`，非法转换抛 `IllegalTransitionError`（`AI-060`、`TDS-081`）。WS 推送与 REST 轮询不一致时以 REST 为准（`OKX-080`）。

---

## 3. 行情（MarketDataPort 映射）

### 3.1 K 线：OKX `candle{interval}` → 领域 `Candle`

| OKX 数据位 | 类型 | 领域目标 | 映射规则 | 规则 ID |
|------------|------|----------|----------|---------|
| `arg.instId` | str | `Candle.symbol` (`Symbol`) | 透传 | `OKX-056` |
| `arg.channel` | str | `Candle.interval` (`CandleInterval`) | `candle15m`→`M15`、`candle1H`→`H1`（枚举收敛，M-2） | `OKX-050`、`MAP-002` |
| `data[0][0]` `ts` | str(int) | `Candle.timestamp` (`Timestamp`) | Unix 毫秒 `int` | `OKX-057` |
| `data[0][1..4]` | str | `Candle.open/high/low/close` (`Price`) | `Decimal(str)` | `OKX-058` |
| `data[0][5]` `vol` | str | `Candle.volume` (`Quantity`) | `Decimal(str)` | `OKX-059` |
| `data[0][8]` `confirm` | str | `Candle.confirmed` (bool) | `"0"`→未闭合（**仅缓存/展示，禁止进信号引擎**，见 M-9 / Issue 02）；`"1"`→闭合（送信号引擎） | `OKX-060`、`OKX-061` |

> **双周期**：`subscribe_candles` 必须同时订阅 `15m` 与 `1H`（`OKX-056`、`MASTER-025`）。

### 3.2 Tick / OrderBook / MarkPrice / FundingRate

| 频道 | OKX 字段 | 领域目标 | 映射规则 | 规则 ID |
|------|----------|----------|----------|---------|
| `tickers` | `last` | `Tick.last_price` (`Price`) | `Decimal(str)` | `OKX-055` |
| `books` | `asks`/`bids` | `OrderBook` (`OrderBookLevel`) | 增量+全量合并；`seqId` 连续性校验（`OKX-170`） | `OKX-051`、`OKX-128` |
| `mark-price` | `markPx` | `Price`（风控价差检查源） | `Decimal(str)` | `OKX-053`、`OKX-124` |
| `funding-rate` | `fundingRate` | `Decimal`（风控资金费率检查源） | `Decimal(str)` | `OKX-054`、`OKX-125` |

### 3.3 历史 K 线 / REST 查询

| OKX 接口 | 领域目标 | 映射规则 | 规则 ID |
|----------|----------|----------|---------|
| `GET /market/candles` | `list[Candle]` | 分页 300/页（`OKX-127`），`confirm` 全为 `1` | `OKX-120` |
| `GET /market/books` | `OrderBook` 基线快照 | WS 增量基线，缺快照无法应用增量（`OKX-128`） | `OKX-122` |
| `GET /market/trades` | 启动初始成交 | 仅启动用，运行期由 WS `trades` 推送 | `OKX-123` |

---

## 4. 账户（AccountPort 映射）

### 4.1 余额：OKX `GET /account/balance` → 领域 `Balance`

| OKX 字段 | 类型 | 领域目标 | 映射规则 | 规则 ID |
|----------|------|----------|---------|
| `details[].ccy` | str | `Balance.currency` | 结算币 `USDT`（裸 str，符合 A-2 冻结结论，不引入 `Currency` NewType） | `A-2` |
| `details[].availBal` | str | `Balance.available` (`Decimal`) | `Decimal(str)` | `OKX-130` |
| `details[].frozenBal` | str | `Balance.frozen` (`Decimal`) | `Decimal(str)` | `OKX-130` |
| `details[].bal` | str | `Balance.total` (`Decimal`) | `available + frozen` 校验一致性，偏差记 WARNING | `OKX-130` |

### 4.2 仓位：OKX `GET /account/positions` → 领域 `Position`

| OKX 字段 | 类型 | 领域目标 | 映射规则 | 规则 ID |
|----------|------|----------|----------|---------|
| `instId` | str | `Position.symbol` (`Symbol`) | 透传 | `OKX-131` |
| `posSide` | str | **账户模式标识** | 恒为 `net` → 仅作为下单/校验的账户模式参数（`PositionSide.NET`），**不作为持仓方向**（M-8 / Issue 01） | `P0-007`、`OKX-099` |
| `pos` | str (可负) | `Position.side` (`PositionSide`) + `Position.size` (`Quantity`) | `size = abs(Decimal(str(pos)))`；`side = LONG if Decimal(pos) > 0 else (SHORT if < 0 else NONE)`（方向由 `pos` 正负推导，M-8 / Issue 01） | `OKX-131`、`MAP-001-Issue01` |
| `avgPx` | str | `Position.entry_price` (`Price`) | `Decimal(str)` | `OKX-131` |
| `lever` | str | `Position.leverage` (int) | `int` | `OKX-131` |
| `margin` | str | `Position.margin` (`Decimal`) | `Decimal(str)` | `OKX-131` |
| `upl` | str | `Position.unrealized_pnl` (`Decimal`) | `Decimal(str)` | `OKX-131` |
| `liqPx` | str | `Position.liquidation_price` (`Price`) | `Decimal(str)` 或 `None` | `OKX-131` |

### 4.3 账户配置 / 杠杆

| OKX 接口 | 领域动作 | 映射规则 | 规则 ID |
|----------|----------|----------|---------|
| `GET /account/config` | 启动校验 `posMode` | 必须为 `net_mode`，否则 CRITICAL 拒绝启动（`OKX-134`） | `OKX-134` |
| `POST /account/set-leverage` | `AccountPort.set_leverage` | 杠杆由交易所约束（XRP 1-75），领域不固化 1-100（`A-7`） | `A-7`、`OKX-090` |

---

## 5. 合约规格（不进入领域类型，仅校验用）

| OKX 字段 | 用途 | 规则 ID |
|----------|------|---------|
| `ctVal` | 1 张 = 多少 XRP（校验 `sz` 张↔币换算） | `OKX-081` |
| `tickSz` | `px` 取整分母 | `OKX-083` |
| `lotSz` | `sz` 取整分母 | `OKX-084` |
| `minSz` | `sz` 最小值校验 | `OKX-085` |
| `ctType` / `settleCcy` | 正向 U 本位校验 | `OKX-086`、`OKX-087` |

> **动态获取**：通过 `GET /public/instruments?instType=SWAP&instId=XRP-USDT-SWAP` 获取并缓存（每小时刷新），**禁止硬编码**（`OKX-088`）。

---

## 6. 时间 / 签名相关

| 项 | OKX 形式 | 领域/适配器形式 | 规则 ID |
|----|----------|-----------------|---------|
| 行情/订单时间戳 | Unix 毫秒（int） | `Timestamp`（`NewType[int]`） | `OKX-057` |
| 签名时间戳 | ISO8601 UTC | `TimeSync.now_iso()`，对齐服务器偏移 | `OKX-024`、`OKX-029` |
| 服务器对时 | `GET /public/time` | `TimeSync` 每 10 分钟校准，偏移 < 100ms | `OKX-030` |

---

## 7. 错误码映射（摘要 → `error_codes.py` → `OKXAdapterError`）

| OKX `code` | 分类 | 适配器异常 | 规则 ID |
|------------|------|-----------|---------|
| `0` | 成功 | 正常流程 | `OKX-140` |
| `50011` / HTTP 429 | 限频 | `OKXRateLimitError`（retryable=True，≤3 退避） | `OKX-141`、`OKX-151` |
| `50001~50013` | 服务器错误 | `OKXNetworkError`（retryable=True） | `OKX-142` |
| `50101~50111` | 认证失败 | `OKXAuthenticationError`（retryable=False + CRITICAL 停止交易） | `OKX-143` |
| `50102` | 签名错误 | `OKXAuthenticationError`（retryable=False + CRITICAL） | `OKX-144` |
| `51000~51025` | 参数错误 | `OKXInvalidResponseError`（retryable=False + 拒单） | `OKX-145` |
| `51401`/`51404` | 订单不存在 | `OKXInvalidResponseError`（REST 对账修复） | `OKX-146` |
| `51020`/`51008` | 余额不足 | `OKXInvalidResponseError`（风控拒单） | `OKX-147` |
| 其他 | 未知 | `OKXAdapterError`（CRITICAL + 安全降级） | `OKX-149` |

> 完整分类表集中在 `adapters/okx/error_codes.py`，未知码归入"未知错误"类（`OKX-150`），必须有完整覆盖测试（`OKX-183`）。错误经 `classify()` 转为 `OKXAdapterError` 子类，经 `Result[T, AdapterError]` 上抛（C7/C8）。

---

## 8. 反例（禁止的映射）

| 禁止项 | 原因 | 规则 ID |
|--------|------|---------|
| 领域层出现 `candle15m` 裸字符串 | 破坏 CDC-4 枚举单一来源 | `MAP-002` |
| `Price` 用 `float` 构造 | 精度丢失 | `M-3` |
| 适配器直接 `raise` 领域校验异常替代 `Result` | 下单失败应走 `Result[T, AdapterError]` | `ARCH-040`、`C8` |
| `posSide` 出现 `long`/`short` 实盘值 | 单向持仓纪律 | `OKX-099` |
| 硬编码 `ctVal=100` 等合约规格 | 违反 ADR-012 不硬编码 + `OKX-088` | `OKX-088` |
| 用 `PositionSide.LONG/SHORT` 表达 OKX `posSide` 账户模式 | 模式 ≠ 方向（M-8） | `MAP-001-Issue01` |
| `confirm=0` 的 K 线进入 `StrategyEngine`/`SignalGenerator` | 未闭合 K 线造成回测/live 偏差（M-9） | `MAP-001-Issue02` |

---

## 9. 审查发现（M5 Contract Review 修订项）

### Issue 01 — `posSide` 模式 vs 持仓方向（M-8）

**问题**：原 §4.2 写"持仓方向由 `pos` 正负推导 `LONG`/`SHORT`"，易与 `PositionSide.NET` 混淆——读者可能误以为 `Position.side` 同时承载"OKX 账户模式"和"持仓方向"两个语义。

**澄清（冻结纪律约束下）**：
- OKX `posSide` 字段（恒为 `net`）是**账户模式标识**，仅作为下单参数 / 启动校验（`PositionSide.NET`），**不表达持仓方向**。
- 持仓方向（`LONG`/`SHORT`/`NONE`）由 OKX `pos` 字段正负推导，映射到冻结域已有的 `Position.side: PositionSide`（其枚举含 `LONG/SHORT/NET/NONE`）。
- 二者是**两个概念**：`PositionSide.NET` = 账户模式；`PositionSide.LONG/SHORT` = 持仓方向。
- **冻结约束**：引入独立的 `Direction` VO（拆分 `PositionSide.NET` 与方向）属**冻结域变更**，必须走 C6 例外流程（CDC → ADR → 用户批准），**M5 不做**。M5 维持现有 `Position.side: PositionSide` 映射，仅在本表明确语义边界。

### Issue 02 — `confirm=0` 未闭合 K 线流向（M-9）

**问题**：原 §3.1 仅标注"`confirm=0` → 未闭合（仅展示/缓存）"，未明确禁止进入信号链路。

**澄清**：
- `confirm=0` 的 K 线：**仅缓存 / 展示**，用于 UI 与最新价参考。
- **严格禁止**进入 `StrategyEngine` / `SignalGenerator`：未闭合 K 线的 OHLC 会持续变动，若进入回测/实盘信号生成，将导致回测与 live 偏差、虚假信号。
- 仅 `confirm=1`（闭合）的 K 线经 `stream_candles()` 送出，进入信号引擎。
- `dto.py` / `ws_client.py` 必须在映射层过滤 `confirm=0`，单测覆盖该边界（`OKX-182`）。

---

*本表状态：Frozen（M5 Contract Frozen v1.0）。随 M5 编码同步补充；任何新增 OKX 字段的映射必须先在此登记，再写 `dto.py` 与测试。冻结后修改须经 C6 例外流程。*
