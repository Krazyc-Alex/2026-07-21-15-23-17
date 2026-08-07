## M12.1 CDC Review 裁决

**裁决：ACCEPT。进入 M12.2 Contract Freeze。**

M12.1 只读证据收集符合当前治理规则：

- ✅ 未修改 `xpr/` 生产代码
- ✅ 证据基于真实代码链路
- ✅ GAP 按 P0/P1/P2 分级
- ✅ 未提前实现设计
- ✅ DP 草案边界清晰

进入 M12.2，但需要做以下**冻结前修订（Freeze Scope Refinement）**，避免 Contract Freeze 时范围失控。

---

# M12.2 Contract Freeze 裁决范围

## 1. ADR 编号确认

拟定：

```
ADR-022 — Execution Readiness Boundary
```

接受。

范围：

> 固化 XPR 从 BACKTEST → PAPER → SMALL LIVE 的执行边界、适配器职责、模拟盘隔离、安全准入规则。

注意：

ADR-022 不应成为 OKX 实现细节集合。

它只冻结：

- Boundary
- Contract
- Safety Rule
- Ownership

不冻结：

- websocket 类结构
- DTO 字段设计
- REST 方法实现方式

这些属于 M12.3 Implementation。

---

# 2. P0 范围确认（保持）

## P0-1：LIVE C3 红线硬阻断

接受。

冻结规则：

```
RuntimeMode.LIVE

IF
 RiskAdapter      missing
 OR Repository    missing
 OR EventStore    missing
 OR Notification  missing

THEN

bootstrap MUST fail

NO warning-only behavior
```

原因：

当前：

```
critical log
     ↓
continue startup
```

不符合交易系统安全边界。

修改：

```
critical condition
        ↓
startup rejection
        ↓
operator intervention
```

---

## P0-2：OKX Demo 路由隔离

接受。

冻结：

```
PAPER mode

OKX simulated = 1

must result:

HTTP Header:

x-simulated-trading: 1
```

数据链：

冻结为：

```
RuntimeMode
      |
      v
OKXConfig.simulated
      |
      v
Factory
      |
      v
OKXRestClient
      |
      v
Signer / Request Header
      |
      v
OKX API
```

当前缺陷：

```
factory
 |
 v
config copy

(dead end)
```

必须在 M12.3 打通。

---

# 3. P1 范围确认

## P1-1：WS Private Channel

接受。

但是冻结边界需要收窄。

M12.2 只冻结：

### 必须存在：

```
Private Event Flow Contract
```

即：

```
OKX WS
 |
 v
Adapter
 |
 v
Domain Event
 |
 v
Trading Layer
```

事件：

至少：

```
OrderUpdated
OrderFilled
PositionUpdated
```

---

不冻结：

- websocket client 内部类结构
- callback 设计
- queue 实现
- coroutine 模型

留给 M12.3。

---

## P1-2：Fill 生命周期

接受。

冻结：

```
External Fill
        |
        v
Fill Entity
        |
        v
OrderFilled Event
        |
        v
PositionTracker
```

禁止：

```
filled_size += xxx
```

替代完整 Fill 语义。

---

## P1-3：expired 状态映射

接受。

范围非常明确：

```
OKX state:

expired

↓

Domain:

OrderStatus.EXPIRED
```

只改：

```
adapters/okx/dto.py
```

及测试。

不触碰：

```
domain/order/state_machine.py
```

---

# 4. G1-1 Result 纯洁性调整

这里做一个范围调整。

原提案：

> P1 一并收口

调整：

## 降级 P2 保留

原因：

当前：

```
place_order
cancel_order
get_order_status
```

已经符合：

```
Result[T, AdapterError]
```

真正 paper 验收关键不是：

```
get_order()
AccountPort error path
```

而是：

```
订单生命周期完整性
Fill来源
状态一致性
```

因此：

```
G1-1
KEEP P2
```

避免 M12.3 第一阶段扩大。

---

# 5. Position Reconciliation 调整

保持 P2。

原因：

M12 第一目标：

> Paper Trading Execution Readiness

不是：

> Production HA Trading Platform

所以：

暂不冻结：

- drift engine
- restart recovery
- reconciliation scheduler

保留：

```
OBS-12.x
```

进入后续 M12.x。

---

# 6. M12.2 Contract Freeze 文件范围

冻结产物：

## 新增

```
docs/M12_EXECUTION_READINESS_BOUNDARY.md
```

内容：

```
§0 Scope
§1 Runtime Mode Boundary
§2 OKX Demo Isolation Contract
§3 Live Safety Gate Contract
§4 Private Execution Event Contract
§5 Fill Lifecycle Contract
§6 Order State Mapping Contract
§7 Forbidden Changes
§8 M12.3 Implementation Boundary
```

---

## ADR

```
docs/adr/ADR-022-execution-readiness-boundary.md
```

---

## Registry

更新：

```
docs/adr/README.md
```

---

## CHANGELOG

增加：

```
M12.2 Contract Freeze
```

---

# 7. M12.3 Implementation Boundary 冻结

允许修改：

```
xpr/adapters/okx/
xpr/entry/bootstrap.py
xpr/infrastructure/config/
tests/
```

禁止：

```
xpr/domain/**
xpr/use_cases/trading/**
xpr/use_cases/backtest/**
```

除非：

CDC Review + ADR exception。

---

# 8. M12.3 实现顺序

冻结顺序：

## Phase A — Safety Gate

先做：

1. C3 LIVE hard block
2. simulated header injection

原因：

这是 paper/live 安全边界。

---

## Phase B — Order Lifecycle

然后：

1. expired mapping
2. WS private orders
3. WS fills
4. Fill entity conversion
5. OrderFilled event

---

## Phase C — Reconciliation

最后：

1. REST/WS reconciliation
2. position drift detection

---

# 9. M12.2 Commit / Tag

接受：

```
commit:
doc-only

tag:

m12-step12.2-execution-readiness-v1.0
```

要求：

必须满足：

```
git diff xpr/ == empty
```

---

# 最终裁决

```
M12.1 CDC Review
        |
        v
        ACCEPT
        |
        v
M12.2 Contract Freeze
        |
        v
ADR-022
        |
        v
Doc-only commit
        |
        v
tag:
m12-step12.2-execution-readiness-v1.0
```

执行纪律保持：

```
Evidence
   ↓
Contract
   ↓
Freeze
   ↓
Implementation
   ↓
Gate
   ↓
Tag
```

进入 **M12.2 Contract Freeze**。
