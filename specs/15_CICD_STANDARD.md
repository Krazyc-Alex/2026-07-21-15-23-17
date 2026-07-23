# 15_CI_CD_STANDARD — CI/CD 规范

> **本文件定义 XPR 量化交易平台的分支策略、PR 流程、CI 流水线、CD 部署流水线、环境管理、制品管理、回滚自动化与预提交钩子。**
>
> 前置文件：`XPR_MASTER_SPEC.md`、`00_AI_DEVELOPMENT_SPEC.md`（第 6 节审查流水线）、`03_SYSTEM_ARCHITECTURE.md`（第 9 节架构合规）

---

## 文档元信息

| 项目 | 值 |
|------|-----|
| 文件 ID | `CICD-000` |
| 版本 | 1.0.0 |
| 状态 | ACTIVE |
| 最后更新 | 2026-07-21 |
| 优先级 | 5（依据 `MASTER-000` 第 7 节） |

---

## 1. CI/CD 总览

### 1.1 流水线全景

```
开发者本地
    │
    ├── pre-commit hooks（ruff format + ruff check + mypy + 快速测试）
    │
    ▼
Git Push → Feature Branch
    │
    ▼
Pull Request → Main Branch
    │
    ├── CI Pipeline（自动触发）
    │   ├── Stage 1: Code Quality（ruff + mypy + import-linter）
    │   ├── Stage 2: Unit Tests（pytest -m unit --cov）
    │   ├── Stage 3: Integration Tests（pytest -m integration）
    │   ├── Stage 4: Fund Safety Tests（pytest -m fund_safety）
    │   ├── Stage 5: Security Scan（bandit + pip-audit + safety）
    │   ├── Stage 6: Build Docker Image
    │   └── Stage 7: Architecture Guard（import-linter contracts）
    │
    ├── Review Pipeline（AI 审查流水线，AI-100~105）
    │   ├── Code Review
    │   ├── Architecture Review
    │   ├── Security Review
    │   ├── Performance Review
    │   └── Documentation Review
    │
    ▼
Merge to Main
    │
    ├── CD Pipeline（自动触发）
    │   ├── Build Production Image
    │   ├── Push to Registry
    │   ├── Deploy to Staging（paper）
    │   ├── Health Check
    │   └── (Manual Approval) Deploy to Production（live）
    │
    ▼
Production
```

> **规则 `CICD-010`**：所有代码变更必须通过 PR + CI + Review Pipeline 才能合并到 main 分支（依据 `AI-105`、`MASTER-004`）。

> **规则 `CICD-011`**：CI 流水线全绿 + 5 角色审查全通过 = 可合并。任一失败 = 不可合并。

> **规则 `CICD-012`**：CD 部署到生产环境需要人工审批（依据决策 D6 严格 paper → live）。

---

## 2. 分支策略

### 2.1 分支模型

采用简化 GitFlow：

| 分支 | 用途 | 命名规则 | 规则 ID |
|------|------|---------|---------|
| `main` | 生产代码，始终可部署 | — | `CICD-020` |
| `develop` | 开发集成分支 | — | `CICD-021` |
| `feature/*` | 功能开发 | `feature/{milestone}-{task}-{desc}` | `CICD-022` |
| `fix/*` | Bug 修复 | `fix/{milestone}-{issue}-{desc}` | `CICD-023` |
| `hotfix/*` | 生产紧急修复 | `hotfix/{issue}-{desc}` | `CICD-024` |
| `release/*` | 发布准备 | `release/{version}` | `CICD-025` |

> **规则 `CICD-026`**：`main` 分支保护：禁止直接 push，只能通过 PR 合并。强制 CI 全绿 + 至少 1 人 approve。

> **规则 `CICD-027`**：`develop` 分支保护：禁止直接 push，只能通过 PR 合并。强制 CI 全绿。

> **规则 `CICD-028`**：feature/fix 分支从 `develop` 拉出，完成后 PR 合并回 `develop`。

> **规则 `CICD-029`**：hotfix 分支从 `main` 拉出，修复后 PR 合并到 `main` 和 `develop`。

### 2.2 分支命名示例

```
feature/m1-skeleton-init          # M1 架构骨架初始化
feature/m5-okx-rest-client        # M5 OKX REST 客户端
fix/m8-order-state-transition     # M8 订单状态转换 bug
hotfix/order-duplicate-issue      # 生产订单重复紧急修复
release/1.0.0                     # 1.0.0 发布准备
```

> **规则 `CICD-030`**：分支名必须包含 Milestone 编号（hotfix 除外），便于追踪。

---

## 3. PR 流程

### 3.1 PR 模板

```markdown
## PR 描述

{简要描述本 PR 做了什么、为什么}

## 关联 Milestone

M{X}: {Milestone 名称}

## 实现的规则

- {规则 ID}: {简要说明}
- {规则 ID}: {简要说明}

## 测试

- [x] 单元测试通过（覆盖率: XX%）
- [x] 集成测试通过
- [x] 资金安全测试通过（如涉及）
- [x] 性能测试通过（如涉及）

## 审查流水线

- [ ] Code Review（AI-100）
- [ ] Architecture Review（AI-101）
- [ ] Security Review（AI-102）
- [ ] Performance Review（AI-103）
- [ ] Documentation Review（AI-104）

## 合规声明

已自检 AI-020 至 AI-032，无违反。

## 变更文件

- {file1}: {变更说明}
- {file2}: {变更说明}
```

> **规则 `CICD-040`**：每个 PR 必须使用上述模板，填写所有字段。空的 PR 描述不得合并。

> **规则 `CICD-041`**：PR 必须关联 Milestone 编号，便于追踪进度（依据 `MS-000` 顺序开发）。

> **规则 `CICD-042`**：PR 必须列出实现的规则 ID，对照规范文档（依据 `MASTER-002` 合规对照表）。

> **规则 `CICD-043`**：PR 审查流水线对应 `AI-100`~`AI-105` 的 5 角色审查。开发与审查必须分离（依据 `AI-105`）。

### 3.2 PR 审查映射

| 审查角色 | AI 规则 | CI 检查项 | 规则 ID |
|---------|---------|---------|---------|
| Code Review | AI-100 | ruff check + 覆盖率 + 重复检测 | `CICD-044` |
| Architecture Review | AI-101 | import-linter contracts | `CICD-045` |
| Security Review | AI-102 | bandit + pip-audit + safety | `CICD-046` |
| Performance Review | AI-103 | 性能测试 + 延迟断言 | `CICD-047` |
| Documentation Review | AI-104 | docstring 覆盖 + 设计图 | `CICD-048` |

> **规则 `CICD-049`**：CI 自动化检查通过后，人工/AI 审查角色进行语义审查。CI 是必要条件，审查是充分条件。

---

## 4. CI 流水线

### 4.1 GitHub Actions 配置

```yaml
# .github/workflows/ci.yml
name: CI Pipeline

on:
  pull_request:
    branches: [main, develop]
  push:
    branches: [main, develop]

env:
  PYTHON_VERSION: "3.12"
  POETRY_VERSION: "1.8.3"

jobs:
  # ── Stage 1: Code Quality ──
  code-quality:
    name: Code Quality
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ env.PYTHON_VERSION }}
      - name: Install poetry
        run: pip install poetry==${{ env.POETRY_VERSION }}
      - name: Install dependencies
        run: poetry install --no-interaction
      - name: Ruff format check
        run: poetry run ruff format --check xpr/
      - name: Ruff lint
        run: poetry run ruff check xpr/
      - name: Mypy type check
        run: poetry run mypy --strict xpr/

  # ── Stage 2: Unit Tests ──
  unit-tests:
    name: Unit Tests
    runs-on: ubuntu-latest
    needs: code-quality
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ env.PYTHON_VERSION }}
      - name: Install poetry
        run: pip install poetry==${{ env.POETRY_VERSION }}
      - name: Install dependencies
        run: poetry install --no-interaction
      - name: Run unit tests
        run: poetry run pytest -m "unit and not slow" --cov=xpr --cov-report=xml --cov-fail-under=90 --cov-branch -ra
      - name: Upload coverage
        uses: codecov/codecov-action@v4
        with:
          file: coverage.xml

  # ── Stage 3: Integration Tests ──
  integration-tests:
    name: Integration Tests
    runs-on: ubuntu-latest
    needs: unit-tests
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ env.PYTHON_VERSION }}
      - name: Install poetry
        run: pip install poetry==${{ env.POETRY_VERSION }}
      - name: Install dependencies
        run: poetry install --no-interaction
      - name: Run integration tests
        run: poetry run pytest -m "integration" -ra

  # ── Stage 4: Fund Safety Tests ──
  fund-safety-tests:
    name: Fund Safety Tests
    runs-on: ubuntu-latest
    needs: integration-tests
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ env.PYTHON_VERSION }}
      - name: Install poetry
        run: pip install poetry==${{ env.POETRY_VERSION }}
      - name: Install dependencies
        run: poetry install --no-interaction
      - name: Run fund safety tests
        run: poetry run pytest -m "fund_safety" -ra --no-header -v

  # ── Stage 5: Security Scan ──
  security-scan:
    name: Security Scan
    runs-on: ubuntu-latest
    needs: code-quality
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ env.PYTHON_VERSION }}
      - name: Install poetry
        run: pip install poetry==${{ env.POETRY_VERSION }}
      - name: Install dependencies
        run: poetry install --no-interaction
      - name: Bandit
        run: poetry run bandit -r xpr/ -f json -o bandit-report.json
      - name: pip-audit
        run: poetry run pip-audit --strict
      - name: Safety
        run: poetry run safety check --full-report
      - name: Upload security reports
        uses: actions/upload-artifact@v4
        if: always()
        with:
          name: security-reports
          path: bandit-report.json

  # ── Stage 6: Build Docker Image ──
  build:
    name: Build Image
    runs-on: ubuntu-latest
    needs: [unit-tests, integration-tests, fund-safety-tests, security-scan]
    steps:
      - uses: actions/checkout@v4
      - name: Build Docker image
        run: docker build -t xpr-trader:${{ github.sha }} .
      - name: Trivy image scan
        run: |
          trivy image --severity HIGH,CRITICAL --exit-code 1 xpr-trader:${{ github.sha }}

  # ── Stage 7: Architecture Guard ──
  architecture-guard:
    name: Architecture Guard
    runs-on: ubuntu-latest
    needs: code-quality
    steps:
      - uses: actions/checkout@v4
      - uses: actions/setup-python@v5
        with:
          python-version: ${{ env.PYTHON_VERSION }}
      - name: Install poetry
        run: pip install poetry==${{ env.POETRY_VERSION }}
      - name: Install dependencies
        run: poetry install --no-interaction
      - name: Import-linter check
        run: poetry run lint-imports
```

> **规则 `CICD-060`**：CI 流水线分为 7 个 Stage，前序 Stage 失败则后续 Stage 不执行（快速失败）。

> **规则 `CICD-061`**：Stage 1（Code Quality）包括：`ruff format --check` + `ruff check` + `mypy --strict`（依据 `AI-132`~`AI-136`）。

> **规则 `CICD-062`**：Stage 2（Unit Tests）覆盖率门控：行覆盖率 ≥ 90%，分支覆盖率 ≥ 85%（依据 `TEST-013`~`TEST-014`）。低于阈值 CI 失败。

> **规则 `CICD-063`**：Stage 4（Fund Safety Tests）不可跳过，全绿方可合并（依据 `PRD-200`、`TEST-101`）。

> **规则 `CICD-064`**：Stage 5（Security Scan）包括：`bandit`（代码漏洞）+ `pip-audit`（依赖 CVE）+ `safety`（依赖 CVE 交叉验证）+ `trivy`（镜像漏洞）（依据 `SEC-074`、`SEC-100`~`SEC-101`、`SEC-114`）。

> **规则 `CICD-065`**：Stage 7（Architecture Guard）使用 `import-linter` 验证分层依赖（依据 `ARCH-100`~`ARCH-105`），包括 4 条契约：
> - `domain-isolation`：领域层零外部依赖
> - `usecase-deps`：用例层仅依赖领域层+端口
> - `adapter-deps`：适配器层不依赖用例层/入口层
> - `port-purity`：端口接口无技术依赖

### 4.2 CI 阶段依赖图

```
code-quality ──→ unit-tests ──→ integration-tests ──→ fund-safety-tests ──→ build
     │                                                              ↑
     ├──→ security-scan ──────────────────────────────────────────┘
     │
     └──→ architecture-guard
```

> **规则 `CICD-066`**：`security-scan` 和 `architecture-guard` 与 `unit-tests` 并行执行（不依赖测试结果），加速 CI。

> **规则 `CICD-067`**：`build` 阶段需要前序所有阶段（`unit-tests` + `integration-tests` + `fund-safety-tests` + `security-scan`）全部通过。

---

## 5. CD 部署流水线

### 5.1 部署触发

| 触发条件 | 部署目标 | 审批要求 | 规则 ID |
|---------|---------|---------|---------|
| PR 合并到 `develop` | dev 环境 | 无（自动） | `CICD-070` |
| PR 合并到 `main` | paper 环境 | 无（自动） | `CICD-071` |
| Tag `release/*` | live 环境 | 人工审批 | `CICD-072` |

> **规则 `CICD-073`**：live 环境部署必须人工审批（依据决策 D6）。审批人确认为项目所有者或授权 admin。

> **规则 `CICD-074`**：部署前自动备份当前镜像标签（`xpr-trader:rollback`），确保可回滚（依据 `DEPLOY-132`）。

### 5.2 CD 流水线配置

```yaml
# .github/workflows/cd.yml
name: CD Pipeline

on:
  push:
    branches: [main]
    tags: ["release/*"]

env:
  REGISTRY: ghcr.io
  IMAGE_NAME: xpr/xpr-trader

jobs:
  # ── Build & Push ──
  build-and-push:
    name: Build and Push Image
    runs-on: ubuntu-latest
    if: github.ref == 'refs/heads/main' || startsWith(github.ref, 'refs/tags/release/')
    steps:
      - uses: actions/checkout@v4
      - name: Extract version
        id: version
        run: |
          if [[ $GITHUB_REF == refs/tags/release/* ]]; then
            echo "VERSION=${GITHUB_REF#refs/tags/release/}" >> $GITHUB_OUTPUT
            echo "ENV=live" >> $GITHUB_OUTPUT
          else
            echo "VERSION=paper-$(echo ${GITHUB_SHA} | cut -c1-7)" >> $GITHUB_OUTPUT
            echo "ENV=paper" >> $GITHUB_OUTPUT
          fi
      - name: Build image
        run: docker build -t ${{ env.REGISTRY }}/${{ env.IMAGE_NAME }}:${{ steps.version.outputs.VERSION }} .
      - name: Scan image
        run: trivy image --severity HIGH,CRITICAL --exit-code 1 ${{ env.REGISTRY }}/${{ env.IMAGE_NAME }}:${{ steps.version.outputs.VERSION }}
      - name: Login to registry
        run: echo ${{ secrets.GITHUB_TOKEN }} | docker login ${{ env.REGISTRY }} -u ${{ github.actor }} --password-stdin
      - name: Push image
        run: docker push ${{ env.REGISTRY }}/${{ env.IMAGE_NAME }}:${{ steps.version.outputs.VERSION }}

  # ── Deploy to Paper ──
  deploy-paper:
    name: Deploy to Paper
    runs-on: ubuntu-latest
    needs: build-and-push
    if: github.ref == 'refs/heads/main'
    environment: paper
    steps:
      - uses: actions/checkout@v4
      - name: Deploy to paper server
        run: |
          ssh ${{ secrets.PAPER_HOST }} "
            cd /opt/xpr &&
            export VERSION=paper-${{ github.sha }} &&
            docker compose -f docker-compose.paper.yml pull &&
            docker compose -f docker-compose.paper.yml up -d xpr-trader
          "
      - name: Health check
        run: |
          sleep 30
          curl -f http://${{ secrets.PAPER_HOST }}:8080/health || exit 1
      - name: Notify deployment
        run: echo "Paper deployment completed"

  # ── Deploy to Live ──
  deploy-live:
    name: Deploy to Live
    runs-on: ubuntu-latest
    needs: build-and-push
    if: startsWith(github.ref, 'refs/tags/release/')
    environment:
      name: live
      url: https://xpr.example.com
    steps:
      - uses: actions/checkout@v4
      - name: Confirm live deployment
        run: |
          echo "Deploying to LIVE environment: ${{ steps.version.outputs.VERSION }}"
          echo "This requires manual approval."
      - name: Deploy to live server
        run: |
          ssh ${{ secrets.LIVE_HOST }} "
            cd /opt/xpr &&
            docker tag xpr-trader:current xpr-trader:rollback &&
            export VERSION=${{ steps.version.outputs.VERSION }} &&
            export CONFIRM_LIVE=I_UNDERSTAND_THE_RISK &&
            docker compose -f docker-compose.prod.yml pull &&
            docker compose -f docker-compose.prod.yml up -d xpr-trader
          "
      - name: Health check
        run: |
          sleep 30
          curl -f https://${{ secrets.LIVE_HOST }}/health || exit 1
      - name: Verify trading
        run: |
          # 验证交易引擎正常运行
          curl -f https://${{ secrets.LIVE_HOST }}/api/v1/status || exit 1
```

> **规则 `CICD-080`**：CD 流水线包含镜像安全扫描（`trivy`），高危漏洞镜像不推送（依据 `SEC-114`）。

> **规则 `CICD-081`**：部署后自动健康检查（`/health` 端点），失败则触发回滚（依据 `DEPLOY-134`）。

> **规则 `CICD-082`**：live 部署前自动创建回滚标签（`xpr-trader:rollback`），确保可回滚（依据 `DEPLOY-132`）。

> **规则 `CICD-083`**：live 部署设置 `CONFIRM_LIVE=I_UNDERSTAND_THE_RISK` 环境变量（依据 `DEPLOY-067`）。

### 5.3 回滚自动化

> **规则 `CICD-084`**：健康检查失败时自动回滚：
> 1. 停止新版本容器
> 2. 恢复回滚标签镜像
> 3. 启动旧版本容器
> 4. 验证健康检查
> 5. 发送告警通知

```yaml
  # ── Auto Rollback ──
  rollback:
    name: Auto Rollback on Failure
    runs-on: ubuntu-latest
    needs: deploy-live
    if: failure()
    steps:
      - name: Rollback to previous version
        run: |
          ssh ${{ secrets.LIVE_HOST }} "
            cd /opt/xpr &&
            docker compose -f docker-compose.prod.yml stop xpr-trader &&
            docker tag xpr-trader:rollback xpr-trader:current &&
            docker compose -f docker-compose.prod.yml up -d xpr-trader
          "
      - name: Verify rollback health
        run: |
          sleep 30
          curl -f https://${{ secrets.LIVE_HOST }}/health || exit 1
      - name: Alert
        run: |
          # 发送告警通知
          echo "Rollback executed. Manual investigation required."
```

> **规则 `CICD-085`**：回滚操作必须记录审计日志（依据 `PRD-156`、`DEPLOY-129`）。

> **规则 `CICD-086`**：回滚后必须人工调查失败原因，修复后才可再次部署（依据 `AI-153` 测试无法通过时停止）。

---

## 6. 环境管理

### 6.1 环境定义

| 环境 | GitHub Environment | 用途 | 部署方式 | 规则 ID |
|------|-------------------|------|---------|---------|
| dev | — | 本地开发 | 手动 | `CICD-090` |
| test | — | CI 测试 | CI 内 testcontainers | `CICD-091` |
| paper | `paper` | 模拟盘 | CD 自动（main 合并） | `CICD-092` |
| live | `live` | 实盘 | CD 人工审批（tag） | `CICD-093` |

> **规则 `CICD-094`**：GitHub `live` environment 配置 required reviewers，必须人工审批后才执行部署。

> **规则 `CICD-095`**：每个环境的 secrets（SSH key、主机地址等）独立配置，不跨环境共享。

> **规则 `CICD-096`**：paper 和 live 部署到不同的服务器（物理隔离，依据 `TDS-165`、`DEPLOY-064`）。

---

## 7. 制品管理

### 7.1 Docker 镜像仓库

| 仓库 | 用途 | 规则 ID |
|------|------|---------|
| `ghcr.io/xpr/xpr-trader` | 交易引擎镜像 | `CICD-100` |
| `ghcr.io/xpr/xpr-dashboard` | Dashboard 镜像 | `CICD-101` |

> **规则 `CICD-102`**：镜像标签策略（依据 `DEPLOY-025`~`DEPLOY-030`）：
> - 正式发布：`{version}`（如 `1.0.0`）
> - paper 部署：`paper-{git_sha}`
> - 精确追踪：`{version}-{git_sha}`
> - 禁止 `latest` 用于生产

> **规则 `CICD-103`**：镜像保留策略：最近 10 个版本 + 所有 release 版本。超期镜像自动清理。

### 7.2 测试报告制品

> **规则 `CICD-104`**：CI 制品归档：
> - 覆盖率报告（HTML + XML）
> - 测试报告（JUnit XML）
> - 安全扫描报告（bandit JSON + trivy JSON）
> - import-linter 报告

> **规则 `CICD-105`**：制品保留 30 天，release 相关制品永久保留。

---

## 8. 预提交钩子

### 8.1 pre-commit 配置

```yaml
# .pre-commit-config.yaml
repos:
  # ── Code Quality ──
  - repo: https://github.com/astral-sh/ruff-pre-commit
    rev: v0.5.0
    hooks:
      - id: ruff-format
        name: ruff format
      - id: ruff-check
        name: ruff check
        args: [--fix, --exit-non-zero-on-fix]

  # ── Type Check ──
  - repo: https://github.com/pre-commit/mirrors-mypy
    rev: v1.10.0
    hooks:
      - id: mypy
        name: mypy --strict
        args: [--strict, --no-error-summary]
        additional_dependencies:
          - pydantic
          - sqlalchemy

  # ── Security ──
  - repo: https://github.com/PyCQA/bandit
    rev: 1.7.9
    hooks:
      - id: bandit
        name: bandit security check
        args: [-r, xpr/, -ll]

  # ── Secrets Detection ──
  - repo: https://github.com/Yelp/detect-secrets
    rev: v1.5.0
    hooks:
      - id: detect-secrets
        name: detect secrets
        args: [--baseline, .secrets.baseline]

  # ── Import Linter ──
  - repo: local
    hooks:
      - id: import-linter
        name: import-linter (architecture guard)
        entry: lint-imports
        language: system
        types: [python]
        pass_filenames: false

  # ── Fast Tests ──
  - repo: local
    hooks:
      - id: pytest-fast
        name: pytest (fast unit tests)
        entry: pytest -m "unit and not slow" -x -q --no-header
        language: system
        types: [python]
        pass_filenames: false
        stages: [pre-commit]
```

> **规则 `CICD-110`**：开发者必须安装 pre-commit 钩子（`pre-commit install`）。提交前自动执行格式化、lint、类型检查、安全扫描、密钥检测、架构检查和快速测试。

> **规则 `CICD-111`**：pre-commit 钩子失败时提交被拒绝。开发者必须修复所有问题后重新提交。

> **规则 `CICD-112`**：`detect-secrets` 检测代码中的密钥泄露。首次配置时生成 baseline（`.secrets.baseline`），后续提交对比 baseline 检测新增密钥。

> **规则 `CICD-113`**：pre-commit 中的 `mypy --strict` 与 CI 中的配置一致（依据 `AI-133`），确保本地与 CI 检查标准统一。

> **规则 `CICD-114`**：pre-commit 中的 `import-linter` 与 CI Stage 7 使用相同的契约配置（依据 `ARCH-105`），确保本地与 CI 架构检查一致。

---

## 9. 发布版本管理

### 9.1 版本号规范

> **规则 `CICD-120`**：版本号遵循语义化版本（Semantic Versioning）：`MAJOR.MINOR.PATCH`
> - MAJOR：不兼容的 API 变更
> - MINOR：向后兼容的功能新增
> - PATCH：向后兼容的 bug 修复

> **规则 `CICD-121`**：发布流程：
> 1. 从 `main` 拉出 `release/{version}` 分支
> 2. 更新版本号（`pyproject.toml` + `XPR_MASTER_SPEC.md`）
> 3. 运行全量测试（含性能测试）
> 4. PR 合并到 `main`
> 5. 打 Tag `release/{version}`
> 6. CD 流水线自动构建镜像并推送
> 7. 人工审批后部署到 live

> **规则 `CICD-122`**：每个 release 必须有 Release Notes（CHANGELOG.md），包含：
> - 新增功能
> - 修复的问题
> - 破坏性变更
> - 关联的 Milestone

> **规则 `CICD-123`**：Release Notes 中引用相关规则 ID，便于追溯（依据 `MASTER-002` 合规对照）。

### 9.2 Milestone 完成标志

> **规则 `CICD-124`**：Milestone 完成的标志：
> 1. 所有任务 PR 合并到 `main`
> 2. CI 流水线全绿
> 3. 5 角色审查全通过
> 4. 合规对照表输出（`MASTER-002`）
> 5. 文档更新完成
> 6. Release Notes 更新

> **规则 `CICD-125`**：Milestone 完成后打 Tag `milestone/m{X}`，便于版本追溯（依据 `MS-000`）。

---

## 10. 合规对照清单

| 规则 ID | 规则内容 | 依据 | 验证方式 |
|---------|---------|------|---------|
| `CICD-010` | PR + CI + Review 才可合并 | AI-105, MASTER-004 | 分支保护规则 |
| `CICD-011` | CI 全绿 + 5 角色通过 = 可合并 | AI-105 | CI 状态检查 |
| `CICD-012` | live 部署人工审批 | D6 | GitHub environment 配置 |
| `CICD-026` | main 分支保护 | — | GitHub 分支保护规则 |
| `CICD-030` | 分支名含 Milestone 编号 | MS-000 | 分支命名检查 |
| `CICD-040` | PR 模板填写完整 | — | PR 模板检查 |
| `CICD-042` | PR 列出规则 ID | MASTER-002 | PR 描述检查 |
| `CICD-043` | PR 审查 5 角色 | AI-100~105 | PR checklist |
| `CICD-060` | CI 7 阶段快速失败 | — | CI 配置 |
| `CICD-061` | Code Quality 三项检查 | AI-132~136 | CI Stage 1 |
| `CICD-062` | 覆盖率门控 90%/85% | TEST-013, TEST-014 | CI Stage 2 |
| `CICD-063` | 资金安全测试不可跳过 | PRD-200, TEST-101 | CI Stage 4 |
| `CICD-064` | 安全扫描四项 | SEC-074, SEC-100~101, SEC-114 | CI Stage 5 |
| `CICD-065` | 架构守卫 4 契约 | ARCH-100~105 | CI Stage 7 |
| `CICD-066` | security/architecture 并行 | — | CI 配置 |
| `CICD-073` | live 人工审批 | D6 | GitHub environment |
| `CICD-074` | 部署前备份回滚标签 | DEPLOY-132 | CD 脚本 |
| `CICD-080` | 镜像安全扫描 | SEC-114 | CD 配置 |
| `CICD-081` | 部署后健康检查 | DEPLOY-105 | CD 脚本 |
| `CICD-083` | live 设置 CONFIRM_LIVE | DEPLOY-067 | CD 脚本 |
| `CICD-084` | 健康检查失败自动回滚 | DEPLOY-134 | CD 配置 |
| `CICD-085` | 回滚审计日志 | PRD-156, DEPLOY-129 | 审计日志 |
| `CICD-086` | 回滚后人工调查 | AI-153 | 流程文档 |
| `CICD-094` | live required reviewers | — | GitHub environment |
| `CICD-096` | paper/live 不同服务器 | TDS-165, DEPLOY-064 | 部署配置 |
| `CICD-102` | 镜像标签策略 | DEPLOY-025~030 | 镜像仓库检查 |
| `CICD-104` | CI 制品归档 | — | CI 配置 |
| `CICD-110` | pre-commit 钩子 | — | .pre-commit-config.yaml |
| `CICD-112` | detect-secrets 密钥检测 | SEC-039 | pre-commit 配置 |
| `CICD-113` | mypy --strict 本地=CI | AI-133 | 配置对比 |
| `CICD-114` | import-linter 本地=CI | ARCH-105 | 配置对比 |
| `CICD-120` | 语义化版本 | — | 版本号检查 |
| `CICD-124` | Milestone 完成标志 | MASTER-002 | 完成报告检查 |

---

*本文件定义"怎么交付"。部署规范见 `12_DEPLOYMENT_STANDARD.md`，安全规范见 `14_SECURITY_STANDARD.md`，测试规范见 `13_TESTING_STANDARD.md`，审查流水线见 `00_AI_DEVELOPMENT_SPEC.md` 第 6 节。*
