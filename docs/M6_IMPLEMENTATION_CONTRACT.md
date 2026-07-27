# M6 / Step 6 Implementation Contract
# XPR 量化交易系统 — 配置接线（Configuration Wiring）

> **规则 `MS-006`**：在 M5（OKX 适配器层）已冻结并完成后，建立「配置 → 运行模式 → 端口装配」的外部接线层，重点是 **entrypoint（`xpr run`）+ 运行模式解析 + Paper 安全门禁**。本文件是编码前冻结契约，全部结论基于已证实代码（非预测型设计）。
>
> **编写日期**：2026-07-27 · **状态：✅ APPROVED / FROZEN（架构复核 PASS @ 2026-07-27，已打 `m6-start-v1.0`，进入 Step 6 编码）**
>
> **前置里程碑**：`m5-step5-complete-v1.0`（tag 2ddfba4，含 ADR-014）已通过。

---

## 0. 命名与范围说明（防歧义）

- 本执行计划中 **「M6 / Step 6」= 配置接线（Configuration Wiring）**，由本契约定义。
- 原 18-Milestone 表中 **M6=WebSocket** 已被 M5 子步（Step 4 / Step 4b）吸收；此处沿用用户当前执行编排的 M6 命名，二者不冲突。
- **交易核心（TradingEngine / Application Service Layer）不属本契约范围**，留作独立的后续契约（待本契约冻结并验证后规划）。本契约只解决「系统如何被启动、以哪种模式、是否安全」。

---

## 1. M6 Scope Freeze（范围冻结）

### 1.1 INCLUDES（本次必须交付）

| # | 交付物 | 说明 / 依据 |
|---|--------|-------------|
| S1 | **entrypoint 模块** `xpr/entry/cli/`（CLI 入口包，`__init__.py`） | 解析运行模式、构造 `ApplicationBootstrap`、驱动 `configure()` + `await start()`、注册信号处理器、调用 `shutdown()`。依据 ARCH-064（入口层是唯一可 import 具体实现并装配的层）。注：填充原 M15 预留的 `cli` 包 stub，避免与 `cli.py` 同名模块冲突（见工作日志 2026-07-27）。 |
| S2 | **运行模式解析** | 外部唯一旋钮 `XPR_RUNTIME_MODE` ∈ {`paper`, `live`, `backtest`}；解析为 `environment` ∈ {`paper`, `live`, `test`}（见 §5 映射表）。默认 `paper`（**绝不默认 `live`**）。 |
| S3 | **Paper Safety Gate** | 见 §5。默认 paper；`live` 强制凭证 + 严格风控；缺失凭证对 paper/live 直接启动失败。 |
| S4 | **`ApplicationBootstrap` 接线** | 复用已存在的 `bootstrap.py`（不重写）。entrypoint 仅调用：`__init__(environment, config_dir, env_file)` → `configure()` → `await start()` → 运行 → `shutdown()`。依据现有幂等守卫。 |
| S5 | **`SecretProvider` 注入** | 由组合根（`ApplicationBootstrap.start()`）创建并注入 `build_okx_adapters`（默认 `EnvSecretProvider()`，预留 `VaultSecretProvider` 经后续 DI seam 替换），**entry 层不绕过 `SecretProvider` 直接读密钥**（解耦 Risk-2）。 |
| S6 | **测试** | entrypoint + 配置接线的单测（默认 paper / 显式 live / backtest→BACKTEST+simulated=1 / paper·live 缺凭证启动失败 / 无 `os.getenv` 绕过）。 |

### 1.2 EXCLUDES（明确不做，防范围蔓延）

| # | 排除项 | 理由 |
|---|--------|------|
| E1 | 不改 `OKXConfig` 字段集 | 字段已满足接线需求（§4 冻结）。新增字段须走证据驱动（ADR-012）。 |
| E2 | 不实现 `VaultSecretProvider` | 仅保留抽象 seam（D4）。未来独立契约。 |
| E3 | 不实现 `TradingEngine` / use-case | 超出「配置接线」边界，独立后续契约。 |
| E4 | 不重写 `ConfigLoader` / `secrets.py` / `bootstrap.py` 主体 | 已存在且满足 TDS-130/135。仅入口层新增连线。 |
| E5 | 不引入新的运行模式枚举 | `RuntimeMode`（ADR-005）为唯一真相，禁止 `TradingMode`/`ExecutionMode` 枚举爆炸。 |

### 1.3 已证实资产（直接复用，不重造）

| 资产 | 位置 | 状态 |
|------|------|------|
| `ConfigLoader` | `xpr/infrastructure/config/loader.py` | ✅ 优先级链 `default.yaml < {env}.yaml < .env < env var`，`extra="forbid"`，`XPR_`+`__` 覆盖仅限 schema 路径 |
| `SystemConfig` / `OKXConfig` | `xpr/infrastructure/config/schema.py` | ✅ Pydantic 校验，`environment` 必填无默认 |
| `SecretProvider` / `EnvSecretProvider` | `xpr/infrastructure/config/secrets.py` | ✅ ABC + 环境变量实现 |
| `ApplicationBootstrap` | `xpr/entry/bootstrap.py` | ✅ `environment` 必填；`_environment_to_mode` 映射；`configure()`/`start()`/`shutdown()` 已含 C9 生命周期 |
| `build_okx_adapters` | `xpr/adapters/okx/factory.py` | ✅ `simulated` 由 `mode` 派生（LIVE→0，其余→1） |
| 5 套环境 YAML | `deploy/config/{default,development,test,paper,live}.yaml` | ✅ paper/live 不写凭证（TDS-133） |

---

## 2. Config 生命周期图（Lifecycle）

```
xpr run
  │
  ├─ [S2] resolve XPR_RUNTIME_MODE          ← 外部唯一旋钮
  │        unset        → paper   (默认, §5 安全门)
  │        paper        → paper
  │        live         → live
  │        backtest     → test
  │
  ├─ load_dotenv(.env)  ───────────────►  os.environ   (不覆盖已有 env, dotenv override=False)
  │
  ├─ ConfigLoader.load(environment)
  │        default.yaml
  │           ▼ deep_merge
  │        {environment}.yaml
  │           ▼ deep_merge
  │        XPR_* env overrides (仅 schema 路径, §3)
  │           ▼
  │        SystemConfig(**merged)   ← pydantic 校验 (extra="forbid", TDS-132)
  │
  ├─ ApplicationBootstrap(environment, config_dir, env_file)   [S4]
  │        _environment_to_mode(environment) → RuntimeMode    (ADR-005)
  │        register(RuntimeMode); register(SystemConfig)
  │        LoggingConfigurator.configure(config.logging)
  │
  ├─ configure()        → create_engine / session_factory / redis   (M4 资源)
  ├─ await start()      → build_okx_adapters(okx, secrets, mode)    (M5 组合根)
  │                         simulated = derive(mode)  (LIVE→0 else 1, §4)
  │
  ├─ [running]  signal handlers (SIGINT/SIGTERM) → graceful shutdown
  │
  └─ shutdown()  → asyncio.run(_dispose_resources())
                   → ws.disconnect() + session.close() + engine/redis close   (C9, ADR-014)
```

要点：配置加载与模式解析**全部集中在入口层**；`simulated` 唯一由 `RuntimeMode` 派生（`build_okx_adapters` 内 `model_copy` 覆盖 config 原值），适配器层不读 `OKXConfig.simulated` 原值。

---

## 3. Secret 注入流程（Secret Injection）

```
.env / Docker secrets / 系统环境变量
        │  XPR_OKX__API_KEY / XPR_OKX__API_SECRET / XPR_OKX__API_PASSPHRASE
        ▼
   os.environ
        │
        ├─[路径 A · 唯一 auth 真相源]  EnvSecretProvider.get_secret(...)
        │        │
        │        ▼
        │   OKXSigner(secrets)  →  rest/ws 请求签名 (factory.py:101)
        │
        └─[路径 B · 配置镜像]  ConfigLoader XPR_OKX__API_KEY → SystemConfig.okx.api_key (SecretStr)
                     │
                     ▼
                has_credentials() 仅做「凭证是否存在」校验 (schema.py:211)
                （不参与签名/auth 决策）
```

**边界纪律（Risk-2 解决）**：
- adapters / entry **禁止**直接 `os.getenv("XPR_OKX__API_KEY")`；一律经 `SecretProvider.get_secret`。
- 路径 A 与路径 B 同源（同一 `XPR_OKX__API_KEY` 变量），无分歧风险。
- 决策 **D1（推荐保守项，无行为变更）**：保留 `OKXConfig.api_key/secret/passphrase` 作为配置镜像（供 `has_credentials()` 校验），auth 一律走路径 A。若后续发现镜像冗余，可改 `has_credentials()` 委托 `SecretProvider.has_secret`（单一真相源）——属可选精炼，不在本契约强制。

---

## 4. OKXConfig 字段冻结（Field Freeze）

`OKXConfig`（`schema.py:175`）7 字段全部冻结，**本契约不增删字段**：

| 字段 | 类型 | 默认值 | 冻结判定 | 备注 |
|------|------|--------|----------|------|
| `api_key` | `SecretStr` | `""` | ❄️ 冻结 | 仅镜像（§3 路径 B） |
| `api_secret` | `SecretStr` | `""` | ❄️ 冻结 | 同上 |
| `api_passphrase` | `SecretStr` | `""` | ❄️ 冻结 | 同上 |
| `simulated` | `int` (0/1) | `1` | ❄️ 冻结值=1（paper 安全默认） | **auth 真相源为 `mode` 派生，非此字段原值**（§2） |
| `rest_url` | `str` | `https://www.okx.com` | ❄️ 冻结 | |
| `ws_public_url` | `str` | `wss://ws.okx.com:8443/ws/v5/public` | ❄️ 冻结 | paper 变体见 `paper.yaml`（`?brokerId=okxpaper`） |
| `ws_private_url` | `str` | `wss://.../ws/v5/private` | ❄️ 冻结 | 同上 |
| `timeout_seconds` | `int` (1–120) | `10` | ❄️ 冻结 | |

`validate_simulated`（仅 0/1）与 `has_credentials()` 行为不变。环境 YAML 中的 `okx.simulated` 仅作配置自描述，`build_okx_adapters` 会按 `mode` 覆盖，故 paper/live YAML 中 `simulated` 与派生值一致（paper=1, live=0），无冲突。

---

## 5. Paper Safety Gate（最高优先级安全规则）

**规则 P1（不可妥协）**：`xpr run` 未显式设置 `XPR_RUNTIME_MODE` 时，**默认 `paper`**，绝不默认 `live`。

| 外部输入 `XPR_RUNTIME_MODE` | → `environment` | → `RuntimeMode` | `simulated` | 凭证要求 | 风控档 |
|----------------------------|-----------------|-----------------|-------------|----------|--------|
| unset（默认） | `paper` | `PAPER` | 1 | 必填（否则启动失败） | paper 档（日亏≤3%） |
| `paper` | `paper` | `PAPER` | 1 | 必填 | paper 档 |
| `live` | `live` | `LIVE` | 0 | 必填 + 严格校验 | live 档（日亏≤2%，仓≤20） |
| `backtest` | `test` | `BACKTEST` | 1 | 允许空（无 OKX 连接） | test 档 |

**双重保险**（已有 + 本契约强化）：
1. `SystemConfig.environment` 无默认值（`schema.py:309`）→ 若 entrypoint 漏传，Pydantic 直接失败（fail-closed）。
2. `validate_credentials_for_environment`（`schema.py:320`）：`paper`/`live` 缺凭证 → `ValueError` 启动失败；`development`/`test` 允许空。
3. `simulated` 由 `mode` 派生，杜绝「config 误写 simulated=0 却 environment=paper」导致误连实盘：paper 永远 simulated=1（ADR-005 + ADR-014）。
4. entrypoint 的默认 `paper` 是**唯一新增保险**，确保 `xpr run`（无参）永远落在模拟盘。

> 禁止：任何把默认改为 `live`、或在 entrypoint 用 `os.getenv` 直接读 `live` 的捷径。

---

## 6. Acceptance Criteria（验收标准）

| AC | 标准 | 验证方式 |
|----|------|----------|
| AC1 | `xpr run`（无 `XPR_RUNTIME_MODE`）→ 以 `paper` 启动，`RuntimeMode.PAPER`，`simulated=1` | 单测：构造 entrypoint，断言 mode==PAPER 且 factory 收到 simulated=1 |
| AC2 | `XPR_RUNTIME_MODE=live` → `LIVE` + `simulated=0`；`backtest` → `BACKTEST` + `simulated=1` + environment=`test` | 单测：参数化三模式 |
| AC3 | `paper`/`live` 缺 OKX 凭证 → 启动失败（`ConfigValidationError`/`ValueError`），不连实盘 | 单测：空凭证断言抛错 |
| AC4 | `live` 启动需真实凭证且风控取 `live.yaml`（日亏≤2%、仓≤20） | 集成冒烟（Step 7），不在本契约 |
| AC5 | adapters / entry 内 **无** 直接读取 OKX 密钥（`os.getenv("XPR_OKX__*")`）；`XPR_RUNTIME_MODE` 为 entry 层唯一允许的保留旋钮读取（非密钥，依据 loader `_RESERVED_ENV_VARS`） | grep 门禁：`grep -rnE 'os\.(getenv\|environ)' xpr/adapters xpr/entry \| grep -i XPR_OKX` 零匹配（`signer.py` 中 `OKX_*_ENV` 常量定义与文档文本除外；测试与 ConfigLoader 例外） |
| AC6 | `SecretProvider` 由组合根（`ApplicationBootstrap.start()`）创建并注入工厂；`entry`/`bootstrap` 不允许绕过 `SecretProvider` 直接读密钥（与 grep 门禁 AC5 协同） | 单测：patch `EnvSecretProvider` 验证其被实例化并注入 `build_okx_adapters`；验证 adapters 内无 `os.getenv("XPR_OKX__*")` |
| AC7 | 信号触发优雅关闭（C9）：Unix `loop.add_signal_handler(SIGINT/SIGTERM)`；Windows 回退 `signal.signal(SIGINT)`（CTRL_C_EVENT），经 `call_soon_threadsafe` 触发停止；可直接 `await bootstrap.shutdown_async()` | 单测：patch 信号注册 + 模拟 shutdown_async 被调用；Windows 回退路径单测覆盖 |
| AC8 | import-linter 通过：`xpr/entry` 可 import `adapters`/`infrastructure`（ARCH-064 入口层豁免），但 `adapters` 不反向 import `entry` | `lint-imports` KEPT |
| AC9 | 全量门禁：ruff 0 / mypy --strict 0 / import-linter 4 KEPT / pytest 全绿 / 覆盖率 ≥90% | CI |

---

## 7. ADR 是否新增（判断）

| 候选决策 | 是否新增 ADR | 结论与理由 |
|----------|--------------|-----------|
| RuntimeMode 作为唯一模式枚举 | 否 | 已由 **ADR-005** 覆盖 |
| OKXAdapters 暴露生命周期句柄 | 否 | 已由 **ADR-014** 覆盖 |
| 配置优先级链 / SecretProvider 抽象 | 否 | 已由 TDS-130/135 + M2 覆盖 |
| **外部模式旋钮 `XPR_RUNTIME_MODE` + 默认 paper + runtime-mode→environment 映射** | **✅ 建议新增 ADR-015** | 这是**新架构决策**：(a) 单一外部旋钮语义，(b) paper 默认安全门（fail-safe），(c) `backtest→test` 环境映射。此前无 ADR 记录，且属「最高优先级安全规则」，应固化为 ADR 供 CDC 检测。 |

**ADR-015 草案（执行时落成 `docs/adr/ADR-015-*.md`）**：
- 标题：**Runtime Mode Resolution and Fail-Safe Paper Default**（运行模式外部解析与 Paper 安全默认）
- 决策：① 外部唯一旋钮 `XPR_RUNTIME_MODE` ∈ {paper, live, backtest}；② 未设置时默认 `paper`（绝不 live）；③ `backtest` 映射到 `test` 环境配置（无 OKX 连接）；④ `simulated` 唯一由 `RuntimeMode` 派生，配置 `okx.simulated` 仅为镜像。
- 后果：消除「默认连实盘」风险；统一外部接口；与 ADR-005/ADR-014 形成模式链路闭环。
- 违反信号：`xpr run` 默认 live / 直接 `os.getenv` 读 live / `backtest` 连真实 OKX。

---

## 8. 治理纪律（沿用 M5）

| # | 纪律 | 依据 |
|---|------|------|
| G-1 | **Domain 层只读**：本契约不修改 `xpr/domain/` | `domain-frozen-v1.0` |
| G-2 | 不引入预测型抽象；仅做已证实需要的连线 | `ADR-012` |
| G-3 | 遵循 13 条 AI 红线（无 demo / 无 TODO / 分层 / 不硬编码密钥） | `00_AI_DEVELOPMENT_SPEC.md` |
| G-4 | entry 层可 import adapters/infrastructure（ARCH-064），反之禁止 | import-linter `adapter-deps` |

---

## 9. 编码前门禁（冻结闸口）

全部满足后方可打 `m6-start-v1.0` 并进入 Step 6 编码：
- [x] §1 INCLUDES/EXCLUDES 已确认，无范围蔓延
- [x] §5 Paper Safety Gate 三档映射与默认 paper 已确认
- [x] §7 ADR-015 草案被接受（或用户决定不新增）
- [x] §6 验收标准 AC1–AC9 被接受
- [x] 用户架构复核 PASS（2026-07-27）
