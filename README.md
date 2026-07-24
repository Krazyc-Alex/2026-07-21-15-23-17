# XPR Quantitative Trading Platform

企业级 OKX 永续合约量化交易系统。

## 项目概述

- **交易所**：OKX
- **交易标的**：XRP-USDT-SWAP 永续合约
- **策略**：趋势跟踪（15m + 1H 双周期）
- **持仓模式**：单向（net），多空双向

## 技术栈

- Python 3.12 · AsyncIO · FastAPI · SQLAlchemy 2.0 async · PostgreSQL · Redis · Docker

## 架构

六边形架构（Hexagonal Architecture）+ DDD + Clean Architecture

```
domain → ports → use_cases → adapters → infrastructure → entry
```

## 项目结构

```
xpr/                # 生产包
├── domain/         # 领域层（纯 Python，零外部依赖）
├── ports/          # 端口接口层（ABC）
├── use_cases/      # 用例层
├── adapters/       # 适配器层
├── infrastructure/ # 基础设施层
└── entry/          # 入口层

specs/              # AI 开发规范（17 个文档）
tests/              # 测试代码
deploy/             # 部署配置
docs/               # 设计文档
```

## 开发

```bash
# 安装依赖
make install

# 代码检查
make lint

# 类型检查
make type-check

# 运行测试
make test

# 启动开发环境
make dev-up
```

## 规范文档

所有开发基于 `specs/` 目录下的 AI 开发规范（AI-DS）体系。唯一入口：`specs/XPR_MASTER_SPEC.md`。

## 架构决策记录（ADR）

`docs/adr/` 目录存放架构决策记录，领域模型冻结后新增 ADR 需经复审。

- ADR-001 六边形架构（Hexagonal Architecture）
- ADR-002 DDD 七限界上下文（shared / order / market / strategy / risk / account / fund_safety）
- ADR-003 Result TypeAlias
- ADR-004 DI Generic 注册
- ADR-005 RuntimeMode 枚举
- ADR-006 单向持仓模式（net position）
- ADR-007 shared 边界（Shared Kernel）
- ADR-008 时间表示（UTC / datetime）
- ADR-009 DomainEvent `kw_only=True` 演进
- ADR-010 模块级审查治理（Engineering Governance）
- ADR-011 CDC Review 最终闸口
- ADR-012 证据驱动重构（Evidence-driven Refactoring）
- ADR-013 Risk / FundSafety 上下文边界（Domain Boundary）
