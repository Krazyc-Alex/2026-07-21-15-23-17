# ADR-001: 六边形架构（Ports & Adapters）

- **状态**: Accepted
- **日期**: 2026-07-22
- **决策者**: XPR Team
- **规范依据**: ARCH-010 ~ ARCH-015, MASTER-010

## 上下文

XPR 是企业级量化交易系统，需要与多个外部系统交互（OKX REST/WebSocket、PostgreSQL、Redis）。如果业务逻辑直接依赖技术实现，会导致：

1. 适配器变更（如 OKX API 升级）牵连领域逻辑修改
2. 无法在不连接交易所的情况下运行回测
3. 单元测试需要 mock 外部服务，耦合度高

## 决策

采用六边形架构（Hexagonal Architecture / Ports & Adapters），分层如下：

```
Entry (bootstrap)          -- 应用入口，唯一可组装 DI 的层
  |
Adapters (okx/redis/db)    -- 适配器，实现端口接口
  |
Use Cases (market/order)   -- 用例层，编排领域逻辑
  |
Ports (6 ABC interfaces)   -- 端口，定义适配器契约
  |
Domain (7 contexts)        -- 领域核心，纯业务逻辑
```

**核心约束**（由 import-linter 4 契约强制）：

- Domain 层禁止 import adapters / infrastructure / use_cases / ports / 任何第三方库
- Ports 层禁止 import adapters / infrastructure / 任何第三方库
- Use Cases 层禁止 import adapters / infrastructure
- Adapters 层禁止 import use_cases / entry

## 结果

**正面**：
- 领域逻辑可完全独立测试（377 测试，99.80% 覆盖率，无外部依赖）
- OKX 适配器可在 M5 独立开发，不影响领域层
- 回测引擎（M12）只需实现同一套端口接口，无需修改领域逻辑

**负面**：
- 接口层增加了一层间接性，初学者需要理解端口-适配器映射
- M1 阶段端口全是 ABC，无具体实现，需要一定的抽象思维
