# 基于 Debian 12 (bookworm) 的 Python 3.13 官方镜像（与项目本地 3.13.5 保持一致）
FROM python:3.13-slim-bookworm

# 关闭输出缓冲、不生成 .pyc、pip 不写缓存，便于容器日志实时查看并减小体积
ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PIP_NO_CACHE_DIR=1

# 设置代理，便于在国内访问, 根据自己的网络环境修改 host.docker.internal:1081 为可用的代理地址
ENV http_proxy=http://host.docker.internal:1081
ENV https_proxy=http://host.docker.internal:1081

RUN apt-get update && apt-get install -y --no-install-recommends \
    curl \
    iproute2 \
    && rm -rf /var/lib/apt/lists/*

WORKDIR /app

# 先只拷贝依赖清单并安装，充分利用 Docker 构建缓存（requirements 不变则不会重装）
COPY requirements.txt ./
RUN pip install --no-cache-dir -r requirements.txt

# 拷贝应用源码
COPY dcbot ./dcbot

# 管理面板端口；若需在容器外访问，请把 dc_bot.json 中的 admin_panel_host 改为 "0.0.0.0"
EXPOSE 8888

# 取消代理
ENV http_proxy=
ENV https_proxy=

# 入口：与 README 中的 python -m dcbot.main 一致
CMD ["python", "-m", "dcbot.main"]

# just for debug
# CMD ["python"]

