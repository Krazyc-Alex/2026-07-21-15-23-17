# XPR 量化交易系统 — Dockerfile（多阶段构建）
# 依据：DEPLOY-010~050 部署规范、SEC-040 非 root 运行
# 构建：docker build -f deploy/docker/Dockerfile -t xpr:latest .

# ===== Stage 1: Builder =====
FROM python:3.12-slim AS builder

LABEL stage=builder

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PIP_NO_CACHE_DIR=1 \
    PIP_DISABLE_PIP_VERSION_CHECK=1

WORKDIR /build

# 安装构建依赖
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc \
    libpq-dev \
    && rm -rf /var/lib/apt/lists/*

# 复制项目文件
COPY pyproject.toml README.md ./
COPY xpr/ ./xpr/

# 安装项目到虚拟环境
RUN python -m venv /opt/venv
ENV PATH="/opt/venv/bin:$PATH"
RUN pip install --upgrade pip && \
    pip install -e ".[dev]"

# ===== Stage 2: Runtime =====
FROM python:3.12-slim AS runtime

LABEL maintainer="XPR Team" \
      description="XPR Quantitative Trading Platform"

ENV PYTHONDONTWRITEBYTECODE=1 \
    PYTHONUNBUFFERED=1 \
    PATH="/opt/venv/bin:$PATH"

# 安装运行时依赖 + tini（PID 1 init 进程）
RUN apt-get update && apt-get install -y --no-install-recommends \
    libpq5 \
    tini \
    curl \
    && rm -rf /var/lib/apt/lists/*

# 从 builder 复制虚拟环境
COPY --from=builder /opt/venv /opt/venv

# 创建非 root 用户
RUN groupadd -r xpr && useradd -r -g xpr -m -d /home/xpr -s /bin/bash xpr

# 复制应用代码
COPY --chown=xpr:xpr pyproject.toml README.md /app/
COPY --chown=xpr:xpr xpr/ /app/xpr/
COPY --chown=xpr:xpr deploy/ /app/deploy/

WORKDIR /app

# 切换到非 root 用户
USER xpr

# 使用 tini 作为 init 进程
ENTRYPOINT ["tini", "--"]

# 默认命令（M1 阶段仅验证环境）
CMD ["python", "-c", "import xpr; print(f'XPR {xpr.__version__ if hasattr(xpr, \"__version__\") else \"0.1.0\"} — environment ready')"]
