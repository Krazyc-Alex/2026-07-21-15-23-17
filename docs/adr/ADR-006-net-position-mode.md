# ADR-006: 单向持仓模式（net mode）

- **状态**: Accepted
- **日期**: 2026-07-22
- **决策者**: XPR Team
- **规范依据**: P0-007 修正, OKX-099, PRD-028

## 上下文

OKX 永续合约支持两种持仓模式：

1. **双向模式（long/short mode）**：可同时持有多头和空头仓位，需要 posSide 参数区分
2. **单向模式（net mode）**：一个合约只有一个净仓位，posSide 固定为 "net"

原始设计使用 `NET_LONG` / `NET_SHORT` 作为 PositionSide 枚举值，但 OKX API 在单向模式下 posSide 参数固定为 `"net"`，无法映射 `NET_LONG` / `NET_SHORT`。

## 决策

PositionSide 枚举使用四个值，精确映射 OKX 语义：

```python
class PositionSide(Enum):
    LONG = "long"    # 多头持仓方向（由持仓数量 > 0 推导）
    SHORT = "short"  # 空头持仓方向（由持仓数量 < 0 推导）
    NET = "net"      # OKX 单向模式 posSide 参数值
    NONE = "none"    # 无持仓
```

**关键设计**：
- 系统使用单向模式（net），OKX API 的 posSide 参数固定传 `"net"`
- `Position.side` 字段反映**实际持仓方向**（LONG / SHORT / NONE），由持仓数量正负推导
- `NET` 值仅用于构造 OKX API 请求，不作为持仓方向判断

## 结果

**正面**：
- OKX API 调用时 posSide 始终为 "net"，无需条件判断
- 持仓方向通过数量推导，逻辑清晰：`qty > 0 -> LONG`, `qty < 0 -> SHORT`, `qty == 0 -> NONE`
- PositionSide 四值枚举穷举了所有状态，match-case 可静态检查完整性
- 符合 OKX 官方文档（OKX-099: 单向模式下 posSide 固定 "net"）

**负面**：
- NET 和 LONG/SHORT 在语义上有重叠（NET 模式下实际方向仍是 LONG 或 SHORT）
- 需要在 Position 实体中维护 `side`（推导值）和 API 请求中的 posSide（固定值）两个概念
- 如果未来切换到双向模式，需要增加 posSide 逻辑（但 ADR 可被 Superseded）
