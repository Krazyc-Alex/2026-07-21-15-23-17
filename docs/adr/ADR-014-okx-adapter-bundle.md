# ADR-014：OKX 适配器 Bundle 暴露生命周期句柄（OKXAdapters）

- **状态**：Accepted
- **日期**：2026-07-27
- **决策者**：WorkBuddy（落地）/ 阿文（架构复核 PASS）
- **规范依据**：ARCH-064（组合根装配）/ ARCH-066（运行模式 → 端口实现）/ C9（WebSocket 生命周期由 bootstrap 统一关闭）/ M5 Contract Freeze Checklist C9

## 1. 背景（Context）

M5 Step 5 的组合根 `build_okx_adapters()` 需向 `ApplicationBootstrap` 交付 OKX 三端口实现：

```
OrderPort        ← OKXRestClient
MarketDataPort   ← OKXMarketDataAdapter (组合 rest + ws)
AccountPort      ← OKXRestClient
```

冻结的 M5 计划规定返回 `tuple[OrderPort, MarketDataPort, AccountPort]`。但 OKX 适配器涉及两类**拥有者必须明确**的资源：

1. **`OKXWebSocketClient` 生命周期**：C9 要求 WebSocket 的建连 / 重连 / 关闭由 `ApplicationBootstrap.shutdown()` **统一**驱动（`ws.disconnect()`）。若仅返回端口，WS 客户端句柄将随 `OKXMarketDataAdapter` 的内部引用而"丢失 owner"，无法在 shutdown 时确定性关闭，导致重连任务泄漏或留下半开连接。
2. **共享 `aiohttp.ClientSession`**：`OKXRestClient` 与 `OKXWebSocketClient` **共享同一 session**（避免双连接池、复用 DNS/SSL）。session 的关闭权也必须归 bootstrap，否则同样资源泄漏。

因此"只返回三端口"会把两个生命周期句柄变成孤儿资源，违反 C9「优雅关闭」纪律。

## 2. 决策（Decision）

`build_okx_adapters()` 返回冻结数据类 `OKXAdapters`，在冻结三端口之上**额外暴露 `ws` 与 `session` 句柄**：

```python
@dataclass(frozen=True)
class OKXAdapters:
    order: OrderPort
    market: MarketDataPort
    account: AccountPort
    ws: OKXWebSocketClient          # 生命周期句柄（C9）
    session: aiohttp.ClientSession  # 共享会话句柄
```

- `ApplicationBootstrap.start()`（异步）调用工厂，注册三端口到 DI 容器，并保留 `_okx_ws` / `_okx_session` 句柄。
- `ApplicationBootstrap.shutdown()`（同步，内部 `asyncio.run`）在 `_dispose_resources()` 中：ws 非 `DISCONNECTED` 时 `ws.disconnect()`；随后 `await session.close()`；两者均 `try/except RuntimeError` 记 warning，不静默吞异常、不阻断关闭流程。

此扩展是**必要最小扩展**：不新增端口、不污染 domain、不引入额外抽象层；仅把"谁拥有生命周期"显式化。`OKXAdapters` 同时承担「Adapter Bundle」+「Lifecycle Handle」双重角色。

## 3. 后果（Consequences）

### 3.1 正向

- **生命周期闭环**：WS 与 session 的 owner 明确为 bootstrap，C9 优雅关闭可确定性执行，消除资源泄漏（连接池 / 重连任务 / 半开 socket）。
- **组合根纯粹**：`build_okx_adapters` 仍是无 DI 依赖、无副作用的纯装配函数（不 import 容器），保持可单测；容器注册职责仍归 `ApplicationBootstrap`。
- **冻结计划兼容**：三个端口字段与冻结 `tuple` 一一对应，下游用例层（`OrderPort` / `MarketDataPort` / `AccountPort`）契约不变。

### 3.2 风险与缓解

- **风险**：`OKXAdapters` 暴露具体类型（`OKXWebSocketClient` / `aiohttp.ClientSession`），用例层可能误用具体句柄而非端口。
- **缓解**：`ws` / `session` 字段仅在 `entry/bootstrap.py` 的 shutdown 路径访问；import-linter 已约束 adapter 层依赖，用例层不直连 adapter 具体类（仅依赖 `ports`），ADR-001/ADR-002 边界纪律约束。

### 3.3 关联

- `RuntimeMode` → `simulated` 派生逻辑属同一工厂（ADR-005）；`model_copy` 派生配置不污染入参（见 `factory.py._derive_simulated`：`LIVE→0` / 其余→`1`）。
- 异步关闭 API 的演进（支持已存在事件循环环境）记为 **TECH-DEBT-005**，计划 Step 6/7 处理。

## 4. 违反信号（供 CDC / 复审检测）

- 若 `bootstrap.shutdown()` 不再释放 `ws` / `session`，或 `OKXAdapters` 不再暴露这两个句柄却仍要求 C9 关闭，即视为违反本 ADR。
- 若用例层（`use_cases/`）直接 import `OKXWebSocketClient` / `aiohttp.ClientSession` 而非通过端口，即视为越界（违反 ADR-001 端口边界）。
