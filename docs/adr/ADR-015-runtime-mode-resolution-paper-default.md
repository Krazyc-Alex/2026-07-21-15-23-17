# ADR-015: Runtime Mode Resolution and Fail-Safe Paper Default

- **状态**: Accepted
- **日期**: 2026-07-27
- **决策者**: XPR Team
- **规范依据**: ADR-005 (RuntimeMode), ARCH-064 (Entry Composition Root), TDS-130 (配置优先级)

## 上下文

M5 已完成 OKX 适配器层与组合根（`ApplicationBootstrap` + `build_okx_adapters`），但系统仍**缺少进程入口**：`XPR_RUNTIME_MODE` 环境变量在 `ConfigLoader` 中作为保留变量被保留（`_RESERVED_ENV_VARS`），却从未被读取与解析。由此产生两个风险：

1. **默认连实盘风险**：若 entry 层以 `os.getenv("XPR_RUNTIME_MODE", "live")` 作为便捷默认值，任何遗漏的配置都会把系统推向实盘，违反交易系统最高优先级安全规则。
2. **外部接口不统一**：运行模式存在 `XPR_RUNTIME_MODE` 字符串（paper/live/backtest）、`environment` 环境名（development/test/paper/live）、`RuntimeMode` 枚举（BACKTEST/PAPER/LIVE）三套语义，若无单一解析入口，散落的映射逻辑会产生状态爆炸（如 `TradingMode`/`ExecutionMode` 枚举叠加）。

ADR-005 已确立 `RuntimeMode` 为唯一运行模式真相源。本 ADR 解决「外部旋钮如何收敛到 `RuntimeMode`」这一未被记录的决策。

## 决策

1. **单一外部旋钮**：系统只认一个运行模式输入 `XPR_RUNTIME_MODE`，取值 `{paper, live, backtest}`。其他入口（如直接传 environment）不对外暴露为模式旋钮。
2. **失败安全默认**：`XPR_RUNTIME_MODE` 未设置或为空时，**一律解析为 `paper`**（`simulated=1`），**绝不默认 `live`**。
3. **外部模式 → 环境名映射**（集中管理，避免散落，未来可扩展 sandbox/research）：
   | `XPR_RUNTIME_MODE` | → `environment` | → `RuntimeMode` | `simulated` |
   |---|---|---|---|
   | unset（默认） | `paper` | `PAPER` | 1 |
   | `paper` | `paper` | `PAPER` | 1 |
   | `live` | `live` | `LIVE` | 0 |
   | `backtest` | `test` | `BACKTEST` | 1 |
4. **`simulated` 唯一由 `RuntimeMode` 派生**：配置 `okx.simulated` 仅为镜像，`build_okx_adapters` 内部按 mode 覆盖（`model_copy`），杜绝「config 误写 simulated=0 却 environment=paper」导致误连实盘。
5. **解析位置**：`resolve_runtime_mode()` 位于 entry 组合根（`xpr/entry/cli`），解析结果作为 `environment` 传入 `ApplicationBootstrap`。`SecretProvider` 仍由组合根（`ApplicationBootstrap.start()`）创建并注入工厂，entry 层仅读保留旋钮、不直接读密钥。

## 结果

**正面**：
- 消除「默认连实盘」风险：无参 `xpr run` 永远落在模拟盘（Paper Safety Gate）。
- 统一外部接口：单一旋钮 → 环境名 → `RuntimeMode` → 适配器行为，链路完整可审计。
- 避免枚举爆炸：`RuntimeMode` 保持唯一，不引入 `TradingMode`/`ExecutionMode`。
- 与 ADR-005 / ADR-014 形成模式链路闭环（Mode → 生命周期 Bundle → 优雅关闭）。

**负面 / 代价**：
- 新增一层映射（`resolve_runtime_mode`），需维护 `backtest→test` 等约定；已通过 `_RUNTIME_MODE_MAPPING` 集中化降低散落风险。
- 跨平台信号关闭需 Unix/Windows 双路径（`install_signal_handlers`），复杂度略增（见 AC7 / TECH-DEBT-005）。

## 违反信号（供 CDC 检测）

- `xpr run` 默认落到 `live` 而非 `paper`。
- entry / adapter 内直接 `os.getenv("XPR_OKX__*")` 绕过 `SecretProvider` 读取密钥。
- `backtest` 模式实际连接真实 OKX 端点（`simulated=0`）。
- 出现 `TradingMode` / `ExecutionMode` 等并列运行模式枚举。
