# ADR-008: 时间表示的规范

- **状态**: Accepted
- **日期**: 2026-07-24
- **决策者**: XPR Team（评审裁决，对应审查报告 C2）
- **规范依据**: MASTER-020（OKX 统一毫秒时间戳）、AI-024（完整类型提示）

## 上下文

系统中存在两种时间表示，此前无统一规范：

- `Timestamp`（`xpr/domain/shared/types.py`）：`NewType("Timestamp", int)`，表示 **Unix 毫秒**，
  用于 candle/order 等领域实体，对齐 OKX API（V5 协议统一毫秒精度）。
- `DomainEvent.occurred_at`（`xpr/domain/shared/events.py`）：`datetime`（UTC，时区感知），
  用于领域事件，利于人类可读与日志。

未来 `Backtest / REST / WebSocket / DB / Event` 五条路径都会在这两种表示间互转。
若不约定规范，转换散落各处，必然出现毫秒/秒混淆、时区缺失、重复 `datetime.fromtimestamp(..., UTC)`
等隐性 Bug（"现在不会出 Bug，以后一定会出 Bug"）。

## 决策

确立**分层时间表示规范**，转换只允许发生在**边界（适配器/端口）**，领域内部不隐式混用：

1. **协议层（OKX REST/WS、DB 存储）**：统一使用 `Timestamp`（Unix 毫秒 `int`）。
   这是外部契约，不可更改。
2. **领域事件**：使用 `datetime`（UTC，时区感知），作为人类可读呈现。
3. **领域实体内部时间字段**：优先使用 `Timestamp`（毫秒）以保持与协议一致；
   仅在明显受益于可读性的局部使用 `datetime`，但需显式标注。
4. **转换规则**：
   - 毫秒 → `datetime`：`datetime.fromtimestamp(ms / 1000, tz=UTC)`
   - `datetime` → 毫秒：`int(dt.timestamp() * 1000)`
   - 转换函数集中放在 `xpr/domain/shared/types.py` 或对应适配器，**禁止在业务逻辑中随机 `fromtimestamp`**。
5. **时区**：所有 `datetime` 必须 `tzinfo=UTC`，禁止 naive datetime 进入领域。

## 结果

**正面**：
- 明确每种表示的使用场景，消除"到底用哪种"的歧义。
- 转换收口到边界与少量转换器，降低跨层漂移风险。
- 为后续 Backtest/WS/DB 的时间处理提供统一基线。

**负面**：
- 需要在实现 M5（OKX Adapter）、M6（WS）、M7（行情落库）时遵循本规范，增加少量约束。
- 现有代码中若已存在散落转换，需在对应 Milestone 梳理收口（不阻塞当前）。
