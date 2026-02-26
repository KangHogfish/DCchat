# ============================================================
# Dockerfile - Discord LLM Bot
#
# 使用 Python 3.12 slim 镜像，最小化镜像体积。
# ChromaDB 的 Embedding 模型会在首次运行时自动下载并缓存。
# ============================================================

FROM python:3.12-slim AS base

# 设置时区（可选）
ENV TZ=Asia/Shanghai
ENV PYTHONUNBUFFERED=1
ENV PYTHONDONTWRITEBYTECODE=1

WORKDIR /app

# 安装系统依赖（部分 Python 包需要编译工具）
RUN apt-get update && \
    apt-get install -y --no-install-recommends build-essential && \
    rm -rf /var/lib/apt/lists/*

# 先复制依赖文件，利用 Docker 缓存加速
COPY requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt

# 复制项目源码
COPY . .

# 确保 data 目录存在（运行时应挂载卷覆盖）
RUN mkdir -p /app/data

# 启动 Bot
CMD ["python", "bot.py"]
