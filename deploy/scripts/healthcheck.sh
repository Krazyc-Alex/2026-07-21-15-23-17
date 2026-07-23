#!/usr/bin/env bash
# XPR 开发环境健康检查脚本
# 依据：DEPLOY-040 健康检查、MON-010 监控规范
# 使用：bash deploy/scripts/healthcheck.sh

set -euo pipefail

COMPOSE_FILE="deploy/docker/docker-compose.dev.yml"
EXIT_CODE=0

echo "=== XPR 开发环境健康检查 ==="
echo ""

# PostgreSQL 检查
echo -n "[1/3] PostgreSQL: "
if docker compose -f "$COMPOSE_FILE" exec -T postgres pg_isready -U xpr -d xpr > /dev/null 2>&1; then
    echo "HEALTHY"
else
    echo "UNHEALTHY"
    EXIT_CODE=1
fi

# Redis 检查
echo -n "[2/3] Redis:      "
if docker compose -f "$COMPOSE_FILE" exec -T redis redis-cli -a xpr_dev_password ping > /dev/null 2>&1; then
    echo "HEALTHY"
else
    echo "UNHEALTHY"
    EXIT_CODE=1
fi

# 容器状态检查
echo -n "[3/3] Containers: "
CONTAINERS=$(docker compose -f "$COMPOSE_FILE" ps --format json 2>/dev/null || echo "")
if echo "$CONTAINERS" | grep -q "running" 2>/dev/null; then
    RUNNING=$(echo "$CONTAINERS" | grep -c "running" || true)
    echo "OK ($RUNNING running)"
else
    echo "WARNING (check 'docker compose -f $COMPOSE_FILE ps')"
fi

echo ""
if [ "$EXIT_CODE" -eq 0 ]; then
    echo "=== 所有服务健康 ==="
else
    echo "=== 存在不健康服务 ==="
fi

exit $EXIT_CODE
