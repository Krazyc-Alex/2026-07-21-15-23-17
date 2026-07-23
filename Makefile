# XPR 量化交易系统 — Makefile
# 常用开发命令入口
# 依据：CICD-010~050 CI/CD 规范

.PHONY: help install dev-install lint format type-check test test-cov import-check check ci docker-up docker-down clean

PYTHON ?= python
VENV ?= .venv

help: ## 显示可用命令
	@grep -E '^[a-zA-Z_-]+:.*?## .*$$' $(MAKEFILE_LIST) | sort | awk 'BEGIN {FS = ":.*?## "}; {printf "\033[36m%-20s\033[0m %s\n", $$1, $$2}'

install: ## 安装项目（生产依赖）
	$(PYTHON) -m pip install -e .

dev-install: ## 安装开发依赖（含 ruff/mypy/pytest 等）
	$(PYTHON) -m pip install -e ".[dev]"

format: ## 格式化代码（ruff format）
	ruff format xpr/ tests/

lint: ## 代码检查（ruff check）
	ruff check xpr/ tests/

type-check: ## 类型检查（mypy --strict）
	mypy --strict xpr/

import-check: ## 架构依赖检查（import-linter）
	lint-imports

test: ## 运行测试
	pytest

test-cov: ## 运行测试并生成覆盖率报告
	pytest --cov=xpr --cov-report=term-missing --cov-report=html

check: lint type-check import-check ## 全量检查（lint + type + import）
	@echo "All checks passed."

ci: check test ## CI 等价命令（check + test）
	@echo "CI pipeline completed."

docker-up: ## 启动开发环境 Docker（PG + Redis）
	docker compose -f deploy/docker/docker-compose.dev.yml up -d

docker-down: ## 停止开发环境 Docker
	docker compose -f deploy/docker/docker-compose.dev.yml down

clean: ## 清理构建产物和缓存
	rm -rf build/ dist/ *.egg-info .pytest_cache .mypy_cache .ruff_cache htmlcov .coverage
	find . -type d -name __pycache__ -exec rm -rf {} +
