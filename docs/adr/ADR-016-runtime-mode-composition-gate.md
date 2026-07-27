# ADR-016: Runtime Mode Component Composition Gate

- 状态：Accepted
- 日期：2026-07-27
- 关联：ADR-005（RuntimeMode 定义）、ADR-015（外部输入解析 + Paper 失败安全默认）、M7 / Step 7 Integration Contract

## 背景（Context）

`RuntimeMode`（ADR-005）区分三种运行语义：`BACKTEST` / `PAPER` / `LIVE`。
ADR-015 解决了「外部输入（`XPR_RUNTIME_MODE`）如何解析为 `RuntimeMode`」以及「未设置时失败安全默认 paper」。

但 ADR-015 未回答一个独立问题：**不同 `RuntimeMode` 应如何决定组合根装配哪些外部依赖组件？**

M7 集成阶段发现，组合根 `ApplicationBootstrap.start()`（M5 落地）在**任何模式**下都无条件调用
`build_okx_adapters()`，创建 `OKXRestClient` / `OKXWebSocketClient` / `OKXSigner` / `aiohttp.ClientSession`。
在 `BACKTEST` 模式下这意味着：
- 创建了指向真实交易所（OKX）的客户端对象与 aiohttp 会话，即使不立即联网，也构成「外部交易所依赖」；
- 违反 TradingEngine 在 backtest 下应完全隔离实盘依赖的底线（无连接 / 无 ws / 无 private API）；
- 留下永不使用的资源（aiohttp session 直到 shutdown 才 close）。

若不固化该决策，未来新增 `RESEARCH` / `SIMULATION` 等模式时，组件装配规则会散落在 `start()` 各分支，
难以审计与回归。

## 决策（Decision）

**`RuntimeMode` 决定组合根的外部依赖组件装配（Component Composition Gate）。**

- `BACKTEST` **MUST NOT** compose live exchange adapters（OKX）。具体禁止：
  `OKX Adapter` · `WebSocket` · `REST Client` · `Signer` · `aiohttp session` · `Private API`。
- `BACKTEST` 允许装配：`ConfigLoader` · `Database` · `RepositoryPort` · `RiskPort` · `MarketDataPort`(接口)，
  以及未来的 `Backtest Data Provider`（独立契约，不在 M7 范围）。
- `PAPER` / `LIVE` 正常装配 OKX 三端口，`simulated` 由 `RuntimeMode` 派生（LIVE→0，其余→1，见 ADR-005 / M5 工厂）。

**实现约定（M7）**：在 `ApplicationBootstrap.start()` 中以最小守卫表达 Composition Gate：

```python
async def start(self) -> None:
    if self._container.has(OrderPort):
        return
    if self._mode is RuntimeMode.BACKTEST:
        # Composition Gate: 回测模式禁止 OKX adapter composition
        return
    # PAPER / LIVE: 装配 OKX 三端口
    ...
```

M7 不引入 NoOp / Backtest adapter（当前无真实调用方）；backtest 行情源留作未来独立契约（M8+）。

## 后果（Consequences）

**正面**
- backtest 运行时彻底隔离实盘交易所依赖，满足 fund-safety 与回测纯净性。
- 组合规则集中、可审计；未来新增模式时复用同一 Gate 模式，避免逻辑散落。
- 与 ADR-005（定义）/ ADR-015（解析）形成三层次职责清晰：定义 → 解析 → 装配门控。

**负面 / 代价**
- `start()` 在 BACKTEST 下不注册 `OrderPort` / `MarketDataPort` / `AccountPort`；当前无 TradingEngine 调用方，无影响。
  未来 backtest 需要行情/订单时，须在此 Gate 内注册独立的 Backtest 端口实现（新契约）。

**可检测性（CDC 友好）**
- 违反信号可被静态/单测捕获：`build_okx_adapters` 调用不得出现在 BACKTEST 分支内；
  BACKTEST 下 `container.has(OrderPort)` 必须为 False、`_okx_session` 必须为 None（见 M7 AC3 / AC10）。

## 参考
- `xpr/entry/bootstrap.py` — `start()` Composition Gate 落点
- `docs/M7_INTEGRATION_CONTRACT.md` — §4 RuntimeMode → Component Composition Gate
- ADR-005 / ADR-015 — RuntimeMode 定义与外部解析
