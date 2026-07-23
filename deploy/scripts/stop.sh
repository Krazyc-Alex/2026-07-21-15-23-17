#!/usr/bin/env bash
# XPR 开发环境停止脚本
# 依据：DEPLOY-035 停止流程
# 使用：bash deploy/scripts/stop.sh

set -euo pipefail

COMPOSE_FILE="deploy/docker/docker-compose.dev.yml"

echo "=== XPR 开发环境停止 ==="
docker compose -f "$COMPOSE_FILE" down
echo "=== 服务已停止 ==="
echo ""
echo "  数据卷保留: xpr_pg_data, xpr_redis_data"
echo "  清除数据: docker compose -f $COMPOSE_FILE down -v"
