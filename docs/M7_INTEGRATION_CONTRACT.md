# M7 / Step 7 Integration Contract — 集成冒烟层

> **状态：✅ APPROVED（已冻结，待打 `m7-start-v1.0` 并进入 Step 7 编码）**
>
> 本契约延续 M5/M6「契约冻结 → 实现 → 门禁验证」纪律。目标**不是 TradingEngine**，
> 而是建立「集成冒烟层」：验证四种运行模式在组合根层的正确接线与隔离，
> 为后续交易核心（TradingEngine）提供安全、可验证的底座。

---

## 0. 当前已证实状态（写作依据，非预测）

| 项 | 事实 | 来源 |
| --- | --- | --- |
| Docker | `docker 29.4.3` + `docker compose v5.1.3` 在开发环境可用 | `docker --version` |
| Compose 编排 | `deploy/docker/docker-compose.dev.yml` 仅含 `postgres` + `redis` 两个 service，**无 app/service 挂载 config/secret** | `deploy/docker/docker-compose.dev.yml` |
| 启动脚本 | `deploy/scripts/start.sh`（up + 等 pg/redis 就绪）、`healthcheck.sh`（pg+redis 健康检查） | `deploy/scripts/*.sh` |
| 入口 | `xpr/entry/cli/__init__.py`：`resolve_runtime_mode` + `run(environment, config_dir, env_file)` + `main`；落点 `xpr = "xpr.entry.cli:main"` | `xpr/entry/cli/__init__.py` |
| 生命周期 | `ApplicationBootstrap.configure()`（DB+Redis，同步）/ `start()`（OKX 三端口，异步，需事件循环）/ `shutdown_async()`（C9） | `xpr/entry/bootstrap.py` |
| ⚠️ 关键缺口 | `start()` **无条件** `build_okx_adapters(okx_config, secrets, mode)`，**BACKTEST 也会创建 aiohttp session + OKX 客户端** | `bootstrap.py:164-185` |
| RiskPort | 已存在接口（`get_risk_parameter` / `get_circuit_breaker_state` 等），由 Redis 适配器实现；bootstrap 当前**未注册** | `xpr/ports/risk_port.py` |
| 集成测试位 | `tests/integration/` 已存在（`__init__.py` + `conftest.py`），**无实际用例**；pytest 已注册 `integration` / `fund_safety` marker | `tests/integration/` + `pyproject.toml` |
| 配置 | `default.yaml` 含 `risk:`（max_position_size / max_daily_loss_pct / …）、`okx.simulated`、`trading:` | `deploy/config/default.yaml` |
| 安全默认 | `XPR_RUNTIME_MODE` 未设置 → `paper`（绝不 live），依据 ADR-015 | `cli/__init__.py:42-43` |

---

## 1. Scope Freeze

### INCLUDES（本契约交付）

| ID | 项 | 内容 |
| --- | --- | --- |
| S1 | **RuntimeMode → Component Composition Gate** | 冻结规则：**BACKTEST 禁止执行 OKX adapter composition**（禁 OKX Adapter / WebSocket / REST Client / Signer / aiohttp session / Private API）；实现用方案 A 最小守卫 `if self._mode is RuntimeMode.BACKTEST: return`（M7 不新增 NoOp adapter）。 |
| S2 | **Live 安全干跑（dry-run）** | `run()` / `main()` 新增 `--dry-run` 标志。LIVE 下仅做：配置加载 + 凭证门（SecretProvider 可解析 `XPR_OKX__*`）+ `config.risk` 校验 + 断言 `simulated==0`；**不调用 `start()`，绝不连接 OKX / 下单**。 |
| S3 | **Docker 基础设施验证** | `docker compose up` 起 pg+redis；`healthcheck.sh` 退出 0。新增 `xpr-smoke` **可选 profile 验证目标**（`profiles: [smoke]`，默认 `docker compose up` 不变，仅 `--profile smoke` 启动），挂载 `./config`+`./.env` 跑 config-load 冒烟，验证 config/secret 挂载。 |
| S4 | **Paper 运行时 E2E 冒烟** | 集成测试驱动 `ApplicationBootstrap("paper")` → `configure()` + `await start()` → 断言三端口注册、`simulated==1`、**无 `/private/` 端点调用**、无订单；随后 `await shutdown_async()`。 |
| S5 | **Backtest 隔离集成测试** | 集成测试驱动 `ApplicationBootstrap("test")` → `configure()` + `await start()` → 断言**无 OKX 端口注册、无 aiohttp session、无 ws 句柄**（`_okx_ws`/`_okx_session` 为 None）。 |
| S6 | **测试 + 文档** | 集成测试落 `tests/integration/`（`@pytest.mark.integration`；paper/live 安全用例加 `@pytest.mark.fund_safety`）；更新 CHANGELOG；按 §10 决定是否新增 ADR-016。 |

### EXCLUDES（明确禁止，防范围蔓延）

| ID | 禁止项 |
| --- | --- |
| E1 | 不实现 TradingEngine / 策略 / 下单逻辑（留作后续独立契约 M8+） |
| E2 | 不新增运行模式枚举（保持 `RuntimeMode` 单一真相源，ADR-005） |
| E3 | 不修改 `xpr/domain/`（AC14 Domain 零改动） |
| E4 | 不改 `SecretProvider` 抽象（保留 `EnvSecretProvider`，Vault 延后） |
| E5 | 不重写 compose 默认服务拓扑（pg+redis 保持；仅增 optional `xpr-smoke` profile 验证目标，默认 `docker compose up` 不变） |
| E6 | Live 干跑**绝不**连接 OKX 实盘或下单；backtest **绝不**创建 OKX 客户端 |

---

## 2. 集成生命周期与拓扑图

```
                        XPR_RUNTIME_MODE
                              │ (唯一外部旋钮, ADR-015)
                              ▼
                   resolve_runtime_mode()
                              │  paper | live | backtest
                              ▼
                   ApplicationBootstrap(environment)
                              │
            ┌─────────────────┼──────────────────────┐
            ▼                 ▼                      ▼
        PAPER              LIVE                 BACKTEST
            │                 │                      │
   configure()          configure()           configure()
   start()               start()               start()
   (OKX sim=1)          (OKX sim=0)           ⛔ 禁止 OKX 装配 (S1: Composition Gate)
            │                 │                      │
   OrderPort            OrderPort              (无 OKX 端口)
   MarketDataPort       MarketDataPort
   AccountPort          AccountPort
            │                 │
   ── E2E 冒烟 ──     ── dry-run 校验 ──
   (无订单/无private)  (凭证门+risk+sim=0, 不连接)
```

外部依赖拓扑（Docker，S3）：

```
docker-compose.dev.yml
 ├── postgres   (healthcheck: pg_isready)        # 默认启动
 ├── redis      (healthcheck: redis-cli ping)     # 默认启动
 └── xpr-smoke  (profiles: [smoke])  ← 可选验证目标，默认不启动
       volumes:
         ./config  →  /app/config
         ./.env    →  /app/.env:ro   (secret mount)
       command: python -c "from xpr.infrastructure.config import ConfigLoader; ConfigLoader('/app/config').load('paper'); print('config-ok')"
```

---

## 3. Docker 基础设施验证（S3）

**验证目标（来自 M7 复核 #1）：PostgreSQL / Redis / config mount / secret mount 就绪。**

- `bash deploy/scripts/start.sh` → `docker compose up -d` 起 pg+redis；脚本等待两者就绪。
- `bash deploy/scripts/healthcheck.sh` → 退出码 0（pg+redis HEALTHY）。
- 新增 `xpr-smoke` 作为 **optional profile validation target**（位于 `profiles: [smoke]` 下），**不是默认 service**：
  - **默认** `docker compose up` 行为**不变**（只起 pg+redis，不启动 smoke），满足「不改 compose 拓扑」。
  - 仅当显式 `docker compose --profile smoke up` 时才构建并启动 `xpr-smoke`，验证 config/secret 挂载。
  - 挂载 `./config:/app/config` 与 `./.env:/app/.env:ro`（secret 只读挂载）。
  - `command` 运行 config-load 冒烟：导入 `ConfigLoader` 并 `load('paper')` 成功即退出 0。
  - 触发：`docker compose --profile smoke up --build xpr-smoke`（或 `up -d --profile smoke`）。
- **pytest 集成**：`tests/integration/test_docker_infra.py` 通过 `subprocess` 调用 `docker compose`，
  受 `XPR_RUN_DOCKER=1` 环境变量门控（默认不跑，避免无 Docker 的 CI 失败）。断言：pg/redis 容器 running + healthcheck 通过 + smoke service 退出 0。

---

## 4. RuntimeMode → Component Composition Gate（S1 — 本契约核心改动）

**问题（已证实）**：`bootstrap.py:164-185` 的 `start()` 无条件 `build_okx_adapters`，
BACKTEST 模式下仍构造 `aiohttp.ClientSession` + `OKXRestClient` + `OKXWebSocketClient`。
虽不立即联网，但违反 M7 复核 #3「NO OKX connection / NO websocket / NO private API」，
且留下未使用资源（aiohttp session 永不 close 直到 shutdown）。

**冻结规则（Composition Gate，非单纯 `if` 实现）**：

> **BACKTEST 模式禁止执行 OKX adapter composition。**

- **禁止（BACKTEST 下不得出现）**：
  `OKX Adapter` · `WebSocket` · `REST Client` · `Signer` · `aiohttp session` · `Private API`
- **允许（BACKTEST 下可正常装配）**：
  `ConfigLoader` · `Database` · `RepositoryPort` · `RiskPort` · `MarketDataPort`(接口) · 未来 `Backtest Data Provider`

**实现（方案 A：保持最小变更，M7 不新增 NoOp adapter）**：

```python
# xpr/entry/bootstrap.py  start()
async def start(self) -> None:
    if self._container.has(OrderPort):
        return
    if self._mode is RuntimeMode.BACKTEST:
        # S1 Composition Gate: 回测模式禁止 OKX adapter composition
        # （无连接 / 无 ws / 无 REST client / 无 signer / 无 aiohttp session / 无 private API）
        # 未来回测行情源将通过独立端口（BacktestFeedPort）在此注册
        _logger.info("backtest 模式：跳过 OKX 适配器装配")
        return
    okx_config = self._config.okx
    secrets = EnvSecretProvider()
    adapters = build_okx_adapters(okx_config, secrets, self._mode)
    ...
```

**验收点**：
- BACKTEST 下 `self._okx_ws is None` 且 `self._okx_session is None`。
- `container.has(OrderPort/MarketDataPort/AccountPort)` 均为 False。
- 不影响 PAPER/LIVE（仍按原逻辑装配，`simulated` 派生不变）。
- grep 门禁（AC3）：`build_okx_adapters` 调用**不得**出现在 BACKTEST 分支内，必须位于 `mode != BACKTEST` 守卫（即 Composition Gate 之外）。

**不引入**：BacktestFeedPort / BacktestOrderAdapter / BacktestMarketAdapter / 回测数据源（属未来 M8+ 契约，本次仅留注释锚点；当前无真实调用方，NoOp adapter 不在范围）。

---

## 5. Paper 运行时 E2E 冒烟（S4）

**目标（来自 M7 复核 #2）**：验证 `paper` 链路 CLI→Bootstrap→Config→OKX Adapter→`simulated=True`，**不发送真实订单**。

集成测试 `tests/integration/test_paper_e2e.py`：

```python
@pytest.mark.integration
@pytest.mark.fund_safety
async def test_paper_e2e_wires_okx_simulated(config_dir):
    bs = ApplicationBootstrap("paper", config_dir)
    bs.configure()
    await bs.start()
    try:
        assert bs.container.has(OrderPort)
        assert bs.container.has(MarketDataPort)
        assert bs.container.has(AccountPort)
        # simulated 派生：PAPER → 1（ADR-005 / M5 工厂）
        assert bs.config.okx.simulated == 1
        # 关键安全断言：paper 下绝不可出现对 /private/ 端点的调用
        # 通过 monkeypatch OKXRestClient._request 记录请求路径，断言无 /private/
    finally:
        await bs.shutdown_async()
```

- **无网络依赖**：用 `monkeypatch` 将 OKX REST 传输替换为本地记录器，断言「仅 public 端点、无 `/private/`、无订单(`/trade/order`)」。
- 若需要真实 public 行情验证，作为可选步骤（需网络），默认关闭。
- 退出码为 0；全程无真实下单。

---

## 6. Live 安全干跑（S2）

**目标（来自 M7 复核 #4）**：`XPR_RUNTIME_MODE=live` 下**只校验、不交易**。

**固定流程（禁止进入 `bootstrap.start()`）**：

```
xpr run --dry-run
        │
   resolve mode
        │
   load config
        │
   validate credentials      ← SecretProvider 解析 XPR_OKX__*，缺失即非零退出
        │
   validate risk config      ← config.risk 可读
        │
   exit 0
```

> **硬性禁止**：dry-run 流程**绝不调用 `bootstrap.start()`**（否则即使不下单，仍会创建 WebSocket / REST client / aiohttp session，违反 live dry-run no-connection）。

CLI 改动（定点）：

```python
# xpr/entry/cli/__init__.py  run()
def run(environment, config_dir, env_file=None, *, dry_run: bool = False) -> int:
    bs = ApplicationBootstrap(environment, config_dir, env_file)
    if dry_run:
        return _dry_run_validate(bs)   # 不进入事件循环 / 绝不调用 start()
    ...

def _dry_run_validate(bs: ApplicationBootstrap) -> int:
    # 1) mode == LIVE 才需凭证门；其余模式 dry-run 仅校验配置
    if bs.mode is RuntimeMode.LIVE:
        # 2) 凭证门：SecretProvider 必须能解析密钥，否则 SecretNotFoundError（非零退出）
        provider = EnvSecretProvider()
        for key in ("XPR_OKX__API_KEY", "XPR_OKX__API_SECRET", "XPR_OKX__API_PASSPHRASE"):
            provider.get_secret(key)
        # 3) risk 配置校验
        _ = bs.config.risk.max_position_size
        # 4) simulated 必须为 0（LIVE 实盘）
        assert bs.config.okx.simulated == 0
    return 0
```

- **缺凭证**：`EnvSecretProvider().get_secret(...)` 抛 `SecretNotFoundError` → 进程非零退出（fund-safety 门）。
- **绝不连接 OKX / 绝不下单 / 绝不进入 `start()`**：dry-run 在校验完成后直接返回。
- 集成测试 `tests/integration/test_live_dry_run.py`（`@pytest.mark.fund_safety`）：
  - 无凭证 + LIVE → 断言非零退出 / 抛 `SecretNotFoundError`。
  - 有伪造凭证 + LIVE → 断言退出 0、`simulated==0`、`config.risk` 可读、**未调用 `start()`**。

---

## 7. Paper Safety Gate（最高优先级，延续 ADR-015）

| 检查 | 要求 |
| --- | --- |
| 默认模式 | `XPR_RUNTIME_MODE` 未设置 → `paper`（绝不 `live`）✅ 已在 M6 落地 |
| Paper E2E | `simulated==1` 且**无 `/private/` 调用、无订单**（S4 / AC4） |
| Live 干跑 | `simulated==0`，但**不连接 OKX、不交易**（S2 / AC5） |
| Backtest | **完全不装配 OKX**（S1 / AC3） |
| 双重保险 | `bootstrap.__init__` 的 `environment` 无默认（fail-closed）+ 凭证校验 + mode 派生 simulated |

---

## 8. Secret 注入边界（重申，不变）

- 密钥一律经 `SecretProvider`（组合根 `ApplicationBootstrap.start()` 内创建并注入工厂），entry 层不读 `XPR_OKX__*`（AC6）。
- `XPR_RUNTIME_MODE` 仍为 entry 层唯一允许的 `os.getenv`（保留变量，非密钥）。
- Live 干跑的凭证门也经 `EnvSecretProvider`，**不新增直接 `os.getenv`**。

---

## 9. Acceptance Criteria

| ID | 验收标准 | 验证方式 |
| --- | --- | --- |
| AC1 | `docker compose up` 后 pg+redis 健康，`healthcheck.sh` 退出 0 | `bash deploy/scripts/healthcheck.sh` |
| AC2 | `xpr-smoke` profile service 挂载 config+secret，config-load 冒烟退出 0 | `docker compose --profile smoke up xpr-smoke` |
| AC3 | BACKTEST：`start()` 后无 OKX 端口注册、无 aiohttp session、无 ws 句柄 | 集成测试 + grep 门禁（`build_okx_adapters` 在 `mode != BACKTEST` 守卫内） |
| AC4 | PAPER：三端口注册、`simulated==1`、无 `/private/`、无订单 | 集成测试（mock 传输记录请求路径） |
| AC5 | LIVE `--dry-run`：凭证缺失→非零退出；凭证齐全→退出 0、`simulated==0`、`config.risk` 可读、**未调 `start()`** | 集成测试（`@pytest.mark.fund_safety`） |
| AC6 | 全量 grep 门禁：adapters/entry 无直接 `os.getenv("XPR_OKX__*")` | `grep -rnE 'os\.(getenv|environ)' xpr/adapters xpr/entry \| grep -i XPR_OKX` → 零匹配 |
| AC7 | ruff 0 / mypy --strict 0 / import-linter 4 KEPT | 现有门禁 |
| AC8 | 集成测试落 `tests/integration/`，用 `integration`/`fund_safety` marker，默认不依赖真实 OKX 凭证（mock/offline） | pytest 标记 + 门控 |
| AC9 | 覆盖率维持 ≥90% | coverage report |
| AC10 | Backtest 外部依赖隔离：`XPR_RUNTIME_MODE=backtest` 启动后 `container.has(OKXAdapter)` 为 False，且 `build_okx_adapters` 未被调用（mock 断言 `assert_not_called`） | 集成测试（mock `build_okx_adapters`） |
| AC11 | Live dry-run 隔离：`xpr run --dry-run` 断言 `ApplicationBootstrap.start()` 未被调用 | 集成测试（`@pytest.mark.fund_safety`，spy `start`） |

---

## 10. ADR 决策

- **ACCEPT 新增 ADR-016**：*Runtime Mode Component Composition Gate*。
  与 ADR-015（外部输入如何解析为 RuntimeMode）区分：ADR-016 解决「不同 RuntimeMode 如何决定组件装配」。
  决策：**RuntimeMode determines external dependency composition. BACKTEST MUST NOT compose live exchange adapters.**
  ADR-005=RuntimeMode 定义；ADR-015=外部输入解析；ADR-016=组件装配门控。三者职责不同，避免将来 RESEARCH/SIMULATION 等模式组合规则散落。
- 不新增运行模式枚举（ADR-005 已足够）。

---

## 11. 沿用技术债（来自 M6 复核 Observation，本次不修）

- **TECH-DEBT-006**：`run()` 用 `asyncio.new_event_loop()`；未来 M15 CLI 扩展子命令（status/backtest/replay/migrate）时统一迁移到 `asyncio.run()` 管理循环。
- **TECH-DEBT-007**：`_DEFAULT_CONFIG_DIR = Path(__file__).parents[3]` 依赖仓库目录结构；`pip install xpr` 为 wheel 后路径失效，部署阶段（M14+）改用包资源 / 环境变量覆盖。

---

## 12. 执行顺序（复核 PASS 后）

```
Step 7.1  bootstrap.start() 加 BACKTEST 守卫 (S1)
   ↓
Step 7.2  cli 加 --dry-run + _dry_run_validate (S2)
   ↓
Step 7.3  docker-compose 加 xpr-smoke profile service (S3)
   ↓
Step 7.4  tests/integration: paper_e2e / backtest_isolation / live_dry_run / docker_infra (S4/S5/S6)
   ↓
Step 7.5  ADR-016（新增）+ CHANGELOG
   ↓
Step 7.6  全量门禁 (ruff / mypy / import-linter / pytest / coverage / AC3+AC6 grep)
   ↓
Step 7.7  commit + tag m7-step7-complete-v1.0
```

## 13. 闸口勾选（提交 m7-start-v1.0 前由复核确认）

- [x] §1 INCLUDES/EXCLUDES 已确认，无范围蔓延
- [x] §4 S1 改为 RuntimeMode → Component Composition Gate（BACKTEST 禁止 OKX composition，方案 A 最小守卫）
- [x] §6 S2 dry-run 明确禁止进入 `bootstrap.start()`（仅校验凭证+risk 后退出）
- [x] §3 S3 `xpr-smoke` 改为 optional profile 验证目标（默认 `docker compose up` 不变）
- [x] §9 AC1–AC11 被接受（新增 AC10 Backtest 隔离 / AC11 dry-run 隔离）
- [x] §10 ADR-016 ACCEPT 新增（Runtime Mode Component Composition Gate）
- [x] 用户架构复核 PASS
