# --- Dockerfile (国内加速版) ---

# 接收一个构建参数，用于指定基础镜像的名称
ARG ZOTERO_PDF2ZH_FROM_IMAGE=awwaawwa/pdfmathtranslate-next:latest
# 从这个基础镜像开始构建
FROM ${ZOTERO_PDF2ZH_FROM_IMAGE}

# 设置工作目录
WORKDIR /app
ENV ZOTERO_PDF2ZH_CONTAINER=1

# -----------------------------------------------------------------
# 【核心逻辑】基础镜像已经包含了 python 和 pdf2zh-next 引擎,
# 我们只需要安装 server.py 运行所需的额外依赖包即可。
# -----------------------------------------------------------------
# 【国内加速】直接启用阿里云镜像源, 加速 apt-get 下载
RUN sed -i 's/deb.debian.org/mirrors.aliyun.com/g' /etc/apt/sources.list.d/debian.sources && \
    sed -i 's/security.debian.org/mirrors.aliyun.com/g' /etc/apt/sources.list.d/debian.sources && \
    apt-get update && \
    apt-get install -y --no-install-recommends wget unzip && \
    rm -rf /var/lib/apt/lists/*

# Default to the checked-out source, or use an explicitly selected Server archive.
ARG SERVER_URL=""
COPY server/ /app/server/
RUN set -eu; \
    if [ -n "$SERVER_URL" ]; then \
        wget -O /tmp/server.zip "$SERVER_URL"; \
        rm -rf /app/server; \
        unzip -q /tmp/server.zip -d /app; \
        rm -f /tmp/server.zip; \
    fi; \
    test -f /app/server/server.py; \
    uv pip install --system --no-cache-dir -r /app/server/requirements.txt

# 为配置文件和翻译结果声明挂载点
VOLUME ["/app/config", "/app/server/translated"]

# 暴露新版 server.py 的默认端口
EXPOSE 8890

# 定义容器启动命令，并明确禁用 server.py 内部的 venv 管理。
# Docker 环境默认不做交互式更新检查，避免容器启动时等待用户输入。
CMD ["sh", "-c", "update_option=--check_update=False; if grep -q -- --update-mode /app/server/server.py; then update_option=--update-mode=notify; fi; exec python /app/server/server.py --enable_venv=False \"$update_option\" --host=0.0.0.0 --port=\"${PORT:-8890}\""]
