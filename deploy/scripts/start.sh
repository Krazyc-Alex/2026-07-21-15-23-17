#!/usr/bin/env bash
# XPR 开发环境启动脚本
# 依据：DEPLOY-030 启动流程
# 使用：bash deploy/scripts/start.sh

set -euo pipefail

COMPOSE_FILE="deploy/docker/docker-compose.dev.yml"

echo "=== XPR 开发环境启动 ==="
echo ""

# 启动 PostgreSQL + Redis
echo "[1/3] 启动 Docker 服务 (PostgreSQL + Redis)..."
docker compose -f "$COMPOSE_FILE" up -d

# 等待 PostgreSQL 就绪
echo "[2/3] 等待 PostgreSQL 就绪..."
for i in $(seq 1 30); do
    if docker compose -f "$COMPOSE_FILE" exec -T postgres pg_isready -U xpr -d xpr > /dev/null 2>&1; then
        echo "  PostgreSQL 就绪"
        break
    fi
    if [ "$i" -eq 30 ]; then
        echo "  错误: PostgreSQL 启动超时"
        exit 1
    fi
    sleep 1
done

# 等待 Redis 就绪
echo "[3/3] 等待 Redis 就绪..."
for i in $(seq 1 15); do
    if docker compose -f "$COMPOSE_FILE" exec -T redis redis-cli -a xpr_dev_password ping > /dev/null 2>&1; then
        echo "  Redis 就绪"
        break
    fi
    if [ "$i" -eq 15 ]; then
        echo "  错误: Redis 启动超时"
        exit 1
    fi
    sleep 1
done

echo ""
echo "=== XPR 开发环境已启动 ==="
echo "  PostgreSQL: localhost:5432 (db=xpr, user=xpr)"
echo "  Redis:      localhost:6379"
echo ""
echo "  停止: bash deploy/scripts/stop.sh"
echo "  健康检查: bash deploy/scripts/healthcheck.sh"
