# ADR-024: Fill Derivation from the Orders Channel

- 状态：Accepted（修订 ADR-023 Decision 5-B / Decision 6）
- 日期：2026-12-02
- 关联：ADR-023（Private Execution Event Boundary）、ADR-022（Execution Readiness Boundary）、`docs/M12_4_3_PAPER_DEMO_VALIDATION_EVIDENCE.md` §24/§26

## 背景（Context）

ADR-023 Decision 5-B 冻结了「`fills` 频道 → `Fill` → `FillReceived` → `PositionTracker`」为成交事实的进入路径。M12.4.3 run #19 与 §24 探针证据证实该路径**在 Demo 环境不可用**：

1. `fills` 频道订阅被服务端拒绝，错误码 `64003`（run #18 报 `60001`，同义文案），
   msg 为 `Your trading fee tier doesn't meet the requirement to access this channel.`
2. 该拒绝与报文**无关**：`instType` 取 `SWAP` / `ANY` / 省略 / `SPOT` / 小写 `swap` /
   追加 `instId` 六种变体返回同一错误。
3. 根因是账户属性：`GET /api/v5/account/config` 返回 `feeTier: null`、`level: Lv1`。
   即 Demo 账户**没有费率等级**，频道准入因此不成立。
4. 同一账户下 `orders` / `positions` 订阅正常，`positions` 立即推送快照。

关键在于：这不是我方可修的报文缺陷，而是**由账户属性决定的频道可用性**。把成交事实
（资金安全的关键输入）建立在一个「能否访问由第三方账户属性决定」的频道上，是结构性依赖
风险——无法通过代码、配置或重试消除。

同时 §24.3 / §24.4 证实成交数据并未缺失：

- `orders` 频道在 `state=filled` 的推送中携带 `fillPx`、`fillSz`、`avgPx`、`accFillSz`、
  `fee`、`feeCcy`、`reduceOnly`、`posSide`、`tdMode` —— 构造 `Fill` 所需字段齐备；
- REST `GET /api/v5/trade/fills` 在同一账户返回 `code=0`。

## 决策（Decision）

**将成交事实的唯一来源从 `fills` 频道改为 `orders` 频道的状态推送派生：由 `accFillSz`
单调差分还原每笔成交，`fills` 频道不再订阅。`Fill` 领域实体、`FillReceived` 应用层事件、
`PositionTracker.update_from_fill` 及其三态跃迁全部保持不变——只替换成交事实的**来源**，
不触碰下游契约。**

### Decision 1 — `orders` 频道为唯一成交来源

`OKXPrivateWebSocketClient.subscribe_execution_events()` 只订阅 **`orders` + `positions`**
两个频道，`fills` 退出默认订阅集。

依据：`orders` 的 `state=filled` 推送已含 `fillPx=0.9376 / fillSz=1 / avgPx=0.9376 /
accFillSz=1 / fee=-0.04688 / reduceOnly=false / posSide=net`（§24.3 实测原文），字段完备。

### Decision 2 — 派生算法（`OrderFillDeriver`）

对新到的 `orders` 行 `row`，以 `ordId` 为键维护 `last_acc_fill_sz` / `last_fee` / `terminal`：

```
acc  = Decimal(row.accFillSz or "0")
prev = state[ordId].last_acc_fill_sz  (缺省 Decimal(0))
delta = acc - prev
若 state[ordId].terminal:            不发射，直接返回
若 delta <= 0:                       不发射（重复推送 / 乱序推送）
否则发射一笔 Fill:
    quantity  = delta
    price     = fillPx  若 Decimal(row.fillSz) == delta
                avgPx   否则（一次推送聚合了多笔成交，只有均价可靠）
    fee       = Decimal(row.fee) - state[ordId].last_fee      （累计差分，允许为负）
    trade_id  = f"{ordId}@{acc}"        （确定性合成，见 Decision 3）
    timestamp = uTime or fillTime or cTime
    side      = row.side,  symbol = row.instId
    reduce_only = row.reduceOnly == "true"
更新 last_acc_fill_sz = acc, last_fee = Decimal(row.fee)
若 row.state in ("filled", "canceled"): state[ordId].terminal = True
```

`price` 的选择是必要的而非防御式设计：单笔推送时 `delta == fillSz`，`fillPx` 是精确成交价；
一次推送聚合多笔时 `fillPx` 只是最后一笔价，用它会低估/高估该批成交的名义价值，此时
`avgPx`（订单级均价）是唯一可得的聚合价。两者皆空则抛 `OKXInvalidResponseError`，不静默。

### Decision 3 — `trade_id` 为确定性合成值

`Fill.trade_id` 填 `f"{ordId}@{acc}"`（如 `4151311613582585857@1`）。OKX 的 `orders` 推送
不含 `tradeId`，而 `Fill` 必填该字段且禁止改 domain（Domain Freeze）。

合成值满足：同一 (订单, 累计成交量) 稳定映射到同一 ID；因 `delta <= 0` 不发射，同一 `acc`
不会产生第二笔 Fill，故 ID 唯一。

**后果**：`trade_id` 不再等于交易所 `tradeId`。当前代码库无任何以交易所 `tradeId` 做对账
或关联的逻辑（已全量核查），故无回归。若未来需要交易所级 `tradeId`，须先取得该字段的来源
（REST `/trade/fills` 有 `tradeId`），属独立变更。

### Decision 4 — 不做基线播种（无快照回放）

`orders` 频道是**纯变更流**：订阅后不推送历史订单快照。依据是 §24 探针——订阅 `orders` 后
只收到我方新下单产生的推送，而同一连接的 `positions` 频道明确推送了
`{"eventType":"snapshot","curPage":1,"lastPage":true,...}`。

因此首见 `ordId` 且 `acc > 0` 即视为**新成交**并发射，无需「先播种基线再等增量」。
若未来 OKX 为 `orders` 增加快照回放，此决策必须重审——否则重连后会把历史成交重放为
新成交（虚增仓位）。

该风险在进程重启场景下真实存在但可接受：重启后 `PositionTracker` 从零建立，持仓以 C 阶段
REST reconciliation 为准（ADR-023 Decision 5-C），不依赖重放。

### Decision 5 — 不变量

| ID | 不变量 |
|----|--------|
| INV-FILL-01 | 每个 `ordId` 的已发射累计成交量单调不减，且恒 ≤ `accFillSz` |
| INV-FILL-02 | 重复推送 / 乱序推送不产生第二笔 `Fill`（`delta <= 0` 即止） |
| INV-FILL-03 | 终态（`filled` / `canceled`）订单不再发射任何 `Fill` |
| INV-FILL-04 | 单笔 `fee` 为订单累计手续费的差分，允许为负（OKX 手续费为负值） |
| INV-FILL-05 | 成交只来自 `orders` 派生。`fills` 频道**不得**与派生同时启用（双源双计） |

INV-FILL-05 是硬约束：`fills` 频道的分发分支保留（若显式订阅仍可用），但默认订阅集不含它；
任何重新启用 `fills` 订阅的变更必须先移除 `orders` 派生。

### Decision 6 — IN / EX 边界

IN：`xpr/adapters/okx/**`、`tests/**`。
EX（继续禁止）：`xpr/domain/**`、`xpr/use_cases/**`（`PositionTracker` / `TradingEngine` /
`FillReceived` 契约**不变**）、`xpr/use_cases/backtest/**`。

延续 G-1（`git diff xpr/domain/` 空）。

## 后果（Consequences）

**正向**：
- 成交事实不再依赖「由账户属性决定能否访问」的频道，消除结构性准入风险。
- AC-4 / AC-5 可在 Demo 真实闭环中验证，而不再以 ENV ISSUE 豁免——验证的是真路径。
- 去重由 `accFillSz` 单调性保证（INV-FILL-02），比按 `tradeId` 去重更强：同一笔成交
  无论重推多少次都只记一次。
- `Fill` / `FillReceived` / `PositionTracker` 契约零改动，下游全部复用。

**约束 / 负向**：
- 丢失交易所级 `tradeId` 粒度（Decision 3）。
- 一次推送聚合多笔成交时，单价退化为 `avgPx`，名义价值精度略有损失；累计数量与累计
  手续费仍精确。
- `orders` 频道若未来引入快照回放，Decision 4 必须重审（已在 ADR 内显式登记）。
- 进程重启期间的成交不重放（与 ADR-023 的 `fills` 路径同等，靠 C 阶段对账兜底）。

**与既有 ADR 关系**：
- ADR-023：**修订** Decision 5-B（成交来源）与 Decision 6（`fills` 订阅）；Decision 1/2/3/4
  及其余边界继续有效。
- ADR-017：`FillReceived` 应用层事件模式不变。
- ADR-012：结论基于 §24 探针实测，无预测型设计；Decision 3 与 Decision 4 的后果均已实证
  支撑（`tradeId` 缺失、`orders` 无快照均来自原始报文）。

## 参考（References）

- `docs/M12_4_3_PAPER_DEMO_VALIDATION_EVIDENCE.md` §24（原始报文：64003 / feeTier=null /
  orders 全字段 / REST fills 可用）、§26（run 19 AC 报告）
- `xpr/adapters/okx/private_ws.py`（`subscribe_execution_events` / `_handle_data`）
- `xpr/adapters/okx/dto.py::okx_order_to_domain`（`accFillSz` / `uTime` 解析已有）
- `xpr/domain/order/entities.py::Fill`（9 必填字段，禁止改）
- `xpr/use_cases/trading/events.py::FillReceived`（禁止改）
