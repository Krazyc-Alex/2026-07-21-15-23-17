## M12.2 Contract Freeze 审查结论

已审阅 M12.2 冻结结果与 ADR-022 内容。

**裁决：ACCEPTED。M12.2 正式关闭，进入 M12.3 Implementation。**

当前状态链闭合：

```
M11.2 Bootstrap Unit Contract
        ✅
        |
        v
M12.1 Execution Readiness Evidence Collection
        ✅ CDC Review
        |
        v
M12.2 Execution Readiness Boundary Contract Freeze
        ✅ ADR-022
        |
        v
M12.3 Implementation
        ⏭
```

---

# 一、M12.2 冻结质量确认

## 1. 边界冻结正确

ADR-022 没有越界进入实现设计。

符合要求：

冻结：

- Boundary
- Contract
- Safety Rule
- Ownership

未冻结：

- WS class architecture
- DTO layout
- REST implementation
- coroutine model

这一点保持了 ADR-012：

> Evidence-driven Refactoring

原则。

---

# 二、P0/P1/P2 分级确认

## P0 保持正确

### P0-1 LIVE C3 Gate

确认冻结：

```
LIVE

IF

RiskAdapter missing
OR Repository missing
OR EventStore missing
OR Notification missing

↓

bootstrap MUST fail
```

正确。

原因：

交易系统启动安全属于**系统级 invariant**，不能依赖日志。

---

### P0-2 Demo Isolation

确认冻结：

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
Signer/Header
    |
    v
OKX API
```

正确。

特别认可：

> simulated 当前是 dead end

这个定义准确。

M12.3 的目标不是新增模拟盘逻辑，而是打通已经存在的配置语义。

---

# 三、P1 范围确认

## WS Private Event Contract

接受。

冻结粒度合理。

要求：

```
OKX Private Channel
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

而不是冻结：

```
WebSocketClient
Queue
Callback
Coroutine
```

避免实现锁死。

---

## Fill Lifecycle

接受。

这是 M12 的核心。

当前最大风险不是 REST 能不能查订单，而是：

```
Order submitted
        |
        X
(no fill lifecycle)
        |
Position state divergence
```

因此：

```
External Fill
      |
      v
Fill Entity
      |
      v
OrderFilled
      |
      v
PositionTracker
```

作为冻结契约正确。

---

## expired Mapping

接受。

范围控制正确：

允许：

```
adapters/okx/dto.py
tests
```

禁止：

```
domain/order/*
```

符合 Domain Freeze 延续原则。

---

# 四、P2 延迟判断

## G1-1 Result Pure Contract

保持 P2：

同意。

原因：

M12.3 第一目标：

> Execution correctness

不是：

> Adapter API purity refactoring

当前优先级：

1. 安全边界
2. 成交生命周期
3. 状态一致性

更高。

---

## Position Reconciliation

保持 P2：

同意。

原因：

当前缺失：

- WS fills
- Fill lifecycle

情况下，先做 drift detection 会建立在不完整事件模型上。

顺序：

```
Fill source
    ↓
Position update
    ↓
Reconciliation
```

正确。

---

# 五、M12.3 Implementation Boundary 确认

## IN

确认：

```
xpr/adapters/okx/
xpr/entry/bootstrap.py
xpr/infrastructure/config/
tests/
```

## EX

确认：

```
xpr/domain/**
xpr/use_cases/trading/**
xpr/use_cases/backtest/**
```

继续保持：

```
git diff xpr/domain/ == empty
```

---

# 六、M12.3 执行顺序确认

冻结顺序：

## Phase A — Safety Gate

执行：

1. LIVE C3 hard block
2. simulated header injection

原因：

如果 paper/live 边界不安全，后续 execution correctness 没意义。

---

## Phase B — Order Lifecycle

执行：

1. expired mapping
2. private orders channel
3. fills channel
4. Fill conversion
5. OrderFilled event

---

## Phase C — Reconciliation

暂缓：

- drift engine
- restart recovery
- scheduler

保持 P2。

---

# 七、进入 M12.3 前的唯一提醒

进入代码前，需要保持一个约束：

## 不要因为 Fill 接入修改 Domain

当前冻结：

已有：

```
domain/order/entities.py

Order.fills
add_fill()
```

以及：

```
domain/order/events.py
```

如果 M12.3 发现：

- 缺事件字段
- 缺 Fill 信息
- 缺状态转换

不要直接改：

```
domain/**
```

必须：

```
CDC Review
        |
        v
ADR Exception
        |
        v
User approval
```

这是 Domain Freeze v1.0 的延续。

---

# 八、M12.3 第一提交建议

建议拆分 commit/tag：

不要一次完成 Phase A+B。

建议：

## M12.3.1 Safety Gate Implementation

范围：

```
bootstrap.py
factory.py
signer.py
config
tests
```

目标：

- LIVE hard fail
- x-simulated-trading header

Tag：

```
m12-step12.3.1-safety-gate-v1.0
```

通过：

```
ruff
mypy
import-linter
pytest
coverage
domain diff
```

之后再：

## M12.3.2 Order Lifecycle

避免安全边界与执行生命周期混在一个变更集中。

---

## 最终状态

```
M12.2 Contract Freeze

Commit:
f35b61a

Tag:
m12-step12.2-execution-readiness-v1.0

Status:
CLOSED ✅


Next:

M12.3.1 Safety Gate Implementation
```

可以继续推进 **M12.3.1 Implementation**。  
执行纪律保持：

```
Contract
    ↓
Implementation
    ↓
Gate
    ↓
Tag

```
