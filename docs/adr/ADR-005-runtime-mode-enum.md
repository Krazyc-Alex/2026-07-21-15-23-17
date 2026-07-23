# ADR-005: RuntimeMode 枚举设计

- **状态**: Accepted
- **日期**: 2026-07-22
- **决策者**: XPR Team
- **规范依据**: P1-2 优化, ARCH-066

## 上下文

系统需要在三种模式下运行：回测（BACKTEST）、模拟盘（PAPER）、实盘（LIVE）。不同模式下：

1. 数据源不同（回测用历史数据，模拟/实盘用 OKX 实时数据）
2. 风控参数不同（模拟盘 max_daily_loss_pct=3%，实盘=2%）
3. OKX 连接方式不同（模拟盘 simulated=1，实盘 simulated=0）
4. 适配器实现不同（回测用 BacktestAdapter，实盘用 OKXAdapter）

原始设计使用字符串常量（`"backtest"` / `"paper"` / `"live"`），存在拼写错误风险且无法穷举匹配。

## 决策

使用 `Enum` 定义 RuntimeMode，并作为 DI 容器注册的第一服务：

```python
class RuntimeMode(Enum):
    BACKTEST = "backtest"
    PAPER = "paper"
    LIVE = "live"
```

ApplicationBootstrap 根据 mode 注入不同的适配器实现：

```python
class ApplicationBootstrap:
    def __init__(self, mode: RuntimeMode) -> None:
        self._mode = mode
        self._container = DIContainer()
        self._container.register(RuntimeMode, mode)
```

## 结果

**正面**：
- 类型安全：函数签名 `mode: RuntimeMode` 在编译期检查
- IDE 自动补全：`RuntimeMode.` 触发枚举值提示
- 穷举匹配：`match mode` + `case` 可被静态分析工具检查完整性
- 配置文件映射清晰：`XPR_RUNTIME_MODE=paper` -> `RuntimeMode.PAPER`

**负面**：
- 枚举值与配置字符串之间需要转换逻辑（`RuntimeMode(os.getenv("XPR_RUNTIME_MODE"))`）
- 序列化为 JSON 时需要显式 `.value` 访问
