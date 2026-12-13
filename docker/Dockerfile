# syntax=docker/dockerfile:1

# 先声明一次，后面阶段还能复用，避免 ${PY_BASE} 为空
ARG PY_BASE=python:3.12-slim

# 取官方 docker CLI 二进制（只要客户端，不起守护进程）
FROM docker:27-cli AS dockercli

# 在使用它的阶段前再声明一次（多阶段必须这样）
ARG PY_BASE
FROM ${PY_BASE}

# 基础工具
RUN apt-get update && \
  apt-get install -y --no-install-recommends \
  curl unzip ca-certificates dumb-init && \
  rm -rf /var/lib/apt/lists/*

# 复制 docker 客户端到最终镜像
COPY --from=dockercli /usr/local/bin/docker /usr/local/bin/docker
RUN docker --version

ENV PYTHONDONTWRITEBYTECODE=1 \
  PYTHONUNBUFFERED=1 \
  ZOTERO_PDF2ZH_CONTAINER=1 \
  PORT=8890 \
  TZ=Asia/Shanghai \
  ZOTERO_PDF2ZH_FROM_IMAGE=awwaawwa/pdfmathtranslate-next:latest

# Default to the checked-out source. Set a URL to build a published archive instead.
ARG SERVER_ZIP_URL=""
ARG GITHUB_PROXY_PREFIX=""
WORKDIR /app
COPY server/ /app/server/
RUN set -eu; \
  if [ -n "$SERVER_ZIP_URL" ]; then \
    curl -fL --retry 3 --retry-delay 2 "${GITHUB_PROXY_PREFIX}${SERVER_ZIP_URL}" -o /tmp/server.zip; \
    rm -rf /app/server; \
    unzip -q /tmp/server.zip -d /app; \
    rm -f /tmp/server.zip; \
  fi; \
  test -f /app/server/server.py; \
  mkdir -p /opt/pdf2zh-defaults; \
  cp /app/server/config/*.example /opt/pdf2zh-defaults/

# 安装 Python 依赖（全部在容器内完成；不用 venv）默认官方 PyPI，失败时回退到 USTC
RUN python -m pip install -U pip && \
  (pip install --no-cache-dir -r /app/server/requirements.txt || \
  (echo "Primary PyPI failed, retrying via USTC mirror..." >&2 && \
  pip install --no-cache-dir -i https://mirrors.ustc.edu.cn/pypi/simple \
  -r /app/server/requirements.txt))

# Bundle the Server's pure-Python TOML reader for the delegated policy runner.
RUN python -c "from pathlib import Path; import shutil, toml; shutil.copytree(Path(toml.__file__).parent, '/opt/pdf2zh-engine-python/toml')"

# 放置 pdf2zh_next 壳脚本：把调用转给 next 镜像
# 关键：使用 --volumes-from $HOSTNAME 继承当前容器的挂载，从而在“子容器”里也能访问 /app/server/translated 与 /app/server/config
RUN printf '%s\n' \
  '#!/bin/sh' \
  'set -eu' \
  'img="${ZOTERO_PDF2ZH_FROM_IMAGE:-awwaawwa/pdfmathtranslate-next:latest}"' \
  'cid="$(cat /etc/hostname)"' \
  'needs_policy=0' \
  'for arg do case "$arg" in --deepseek|--zotero-*) needs_policy=1 ;; esac; done' \
  'if [ "$needs_policy" = 1 ] && grep -q "^def run_delegated_next(" /app/server/utils/execute.py; then' \
  '  runner=$(mktemp -d /app/server/config/.tmp/runner.XXXXXX)' \
  '  trap '\''rm -rf -- "$runner"'\'' EXIT' \
  '  cp -R /app/server/utils /opt/pdf2zh-engine-python/toml "$runner/"' \
  '  docker run --rm --volumes-from "${cid}" -e TZ -e http_proxy -e https_proxy -e HF_ENDPOINT -e PDF2ZH_WATERMARK_OUTPUT_MODE -e ZOTERO_PDF2ZH_REPORT_DIR -w "$runner" --entrypoint python "$img" -u -m utils.execute "$@"' \
  'else' \
  '  exec docker run --rm --volumes-from "${cid}" -e TZ -e http_proxy -e https_proxy -e HF_ENDPOINT -e PDF2ZH_WATERMARK_OUTPUT_MODE "$img" pdf2zh_next "$@"' \
  'fi' \
  > /usr/local/bin/pdf2zh_next && chmod +x /usr/local/bin/pdf2zh_next

# 生成启动脚本：若挂载目录里缺失配置，则用备份示例生成；随后启动 server.py
RUN printf '%s\n' \
  '#!/bin/sh' \
  'set -eu' \
  'mkdir -p /app/server/translated /app/server/config/.tmp' \
  'export TMPDIR=/app/server/config/.tmp' \
  'export ZOTERO_PDF2ZH_DELEGATED_NEXT=1' \
  'for example in /opt/pdf2zh-defaults/*.example; do cp "$example" /app/server/config/; done' \
  '# 首次启动生成 config.toml/config.json/venv.json（如果缺失）' \
  'if [ ! -f /app/server/config/config.toml ] && [ -f /opt/pdf2zh-defaults/config.toml.example ]; then' \
  '  cp /opt/pdf2zh-defaults/config.toml.example /app/server/config/config.toml' \
  'fi' \
  'if [ ! -f /app/server/config/config.json ] && [ -f /opt/pdf2zh-defaults/config.json.example ]; then' \
  '  cp /opt/pdf2zh-defaults/config.json.example /app/server/config/config.json' \
  'fi' \
  'if [ ! -f /app/server/config/venv.json ] && [ -f /opt/pdf2zh-defaults/venv.json.example ]; then' \
  '  cp /opt/pdf2zh-defaults/venv.json.example /app/server/config/venv.json' \
  'fi' \
  '# 启动 Server：使用系统环境，发现更新只通知' \
  'update_option=--check_update=False; if grep -q -- --update-mode /app/server/server.py; then update_option=--update-mode=notify; fi; exec python /app/server/server.py --enable_venv=False "$update_option" --host=0.0.0.0 --port="${PORT:-8890}"' \
  > /usr/local/bin/entrypoint.sh && chmod +x /usr/local/bin/entrypoint.sh

EXPOSE 8890
ENTRYPOINT ["/usr/bin/dumb-init", "--"]
CMD ["/usr/local/bin/entrypoint.sh"]
