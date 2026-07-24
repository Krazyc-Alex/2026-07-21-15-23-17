# Domain Dependency Graph（XPR v1.0 Frozen）

> CDC Review（§9 / §10）配套产物。展示 Domain 层内部上下文依赖方向，以及 Domain → Ports → Adapters 的分层依赖。
> 证据来源：grep `from xpr.domain.*` 全量扫描 + import-linter 4 契约 KEPT。

## 1. 分层总览（六边形架构）

```mermaid
flowchart TD
    subgraph Domain["Domain（已冻结 v1.0）"]
        shared["shared<br/>(Shared Kernel)"]
        market["market"]
        order["order"]
        account["account"]
        risk["risk"]
        strategy["strategy"]
        fundsafety["fund_safety"]
    end
    subgraph Ports["Ports（ABC 接口）"]
        ports["repository / market_data / order / account / risk / notification"]
    end
    subgraph Outer["Adapters / Infrastructure / Entry"]
        adapters["adapters (OKX, DB, Redis)"]
        infra["infrastructure (config, di)"]
        entry["entry (FastAPI, CLI)"]
    end

    Domain --> Ports
    Ports --> Outer

    shared -.->|被依赖| market
    shared -.->|被依赖| order
    shared -.->|被依赖| account
    shared -.->|被依赖| risk
    shared -.->|被依赖| fundsafety
    shared -.->|被依赖| strategy
    account -.->|上游| strategy
    market -.->|上游| strategy
    order -.->|上游| strategy
```

**关键事实**：Domain 层**不直接依赖** Adapters / Infrastructure / Entry（import-linter 4 契约 KEPT 验证）。所有外部依赖经 Ports 抽象。

## 2. Domain 内部上下文依赖（精确边）

依赖方向 = "A → B" 表示 A 的模块 import B。

```mermaid
flowchart LR
    shared["shared<br/>(root)"]
    account["account"]
    order["order"]
    market["market"]
    risk["risk"]
    fundsafety["fund_safety"]
    strategy["strategy"]

    shared -->|types, position_side, events, constants| account
    shared -->|types, events, position_side| order
    shared -->|types, events| market
    shared -->|types, events| risk
    shared -->|types| fundsafety
    shared -->|types, interval| strategy
    account -->|Balance| strategy
    market -->|Candle, MarketEvent| strategy
    order -->|OrderRequest, VO| strategy
```

### 边清单（grep 实证）

| 从 → 到            | 引用类型                                   | 性质                                   |
| ------------------ | ------------------------------------------ | -------------------------------------- |
| account → shared   | types / position_side / constants          | Shared Kernel 依赖                     |
| order → shared     | types / events / position_side             | Shared Kernel 依赖                     |
| market → shared    | types / events                             | Shared Kernel 依赖                     |
| risk → shared      | types / events                             | Shared Kernel 依赖                     |
| fund_safety → shared | types (Symbol)                           | Shared Kernel 依赖（**不依赖 risk**）  |
| strategy → shared  | types / interval                           | Shared Kernel 依赖                     |
| strategy → account | `Balance`（sizing.py）                     | 下游聚合，消费上游上下文                |
| strategy → market  | `Candle` / `MarketEvent`                   | 下游聚合                               |
| strategy → order   | `OrderRequest` / VO                        | 下游聚合                               |

### 结论

- **无环**：依赖图为 DAG。`shared` 为根；`strategy` 是唯一跨上下文消费者（下游聚合器）；`fund_safety` 与 `risk` 均**只依赖 shared**，二者之间**无耦合**——与 ADR-013 边界一致。
- **无越界**：domain 内部无任何上下文 import `adapters` / `infrastructure`（grep 0 命中）。
- **Shared Kernel 纪律**：`Symbol`/`Price`/`Quantity`/`Timestamp`/`Event` 全在 `shared` 单一定义，无重复类型（CDC-2 / C2 核验通过）。

## 3. 风险/资金安全边界示意（ADR-013）

```mermaid
flowchart TD
    subgraph pre["交易前（risk）"]
        rl["RiskLimit / Drawdown Guard"]
        pe["Position Exposure"]
        cb["Circuit Breaker<br/>(唯一状态机)"]
        es["Emergency Stop / Kill Switch"]
    end
    subgraph post["交易后（fund_safety）"]
        do["Duplicate Order Detect"]
        api["API Anomaly Detect"]
        sv["Post-trade Safety Validation"]
    end
    post -->|检测异常发事件| pre
```

**边界纪律**：fund_safety 只"检测"不"停止"；若需停止，发领域事件由 risk 统一状态机接管（严禁在 fund_safety 新增 KillSwitch/SafetyStop）。
