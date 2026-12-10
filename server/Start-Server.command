#!/bin/sh
# Run from the extracted Server folder, also when launched by Finder or a desktop.
start_server() {
    cd -P -- "$(dirname -- "$0")" || return 1
    if [ ! -f server.py ] || [ ! -f requirements.txt ]; then
        printf '%s\n' '请先完整解压 server.zip，启动文件应与 server.py、requirements.txt 位于同一个文件夹。' >&2
        return 1
    fi

    # GUI sessions may omit the paths used by the uv installer or Homebrew.
    PATH="$PATH:$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PWD/.launcher-tools"
    export PATH
    if ! command -v uv >/dev/null 2>&1; then
        printf '%s\n' '首次启动：正在从 astral.sh 下载 uv 到本目录的 .launcher-tools。'
        installer=$(mktemp) || return 1
        if ! curl -fLsS --proto '=https' https://astral.sh/uv/install.sh -o "$installer" ||
           ! UV_UNMANAGED_INSTALL="$PWD/.launcher-tools" sh "$installer"; then
            rm -f -- "$installer"
            printf '%s\n' '从 astral.sh 安装 uv 失败，改用国内备用镜像 uv.agentsmirror.com。'
            installer=$(mktemp) || return 1
            # 只借用镜像下载官方安装器和 uv 程序，不执行会改写 shell 配置的 install-cn.sh。
            if ! curl -fLsS --proto '=https' \
                https://uv.agentsmirror.com/github/astral-sh/uv/releases/download/latest/uv-installer.sh \
                -o "$installer" ||
               ! UV_UNMANAGED_INSTALL="$PWD/.launcher-tools" \
                 UV_INSTALLER_GHE_BASE_URL="https://uv.agentsmirror.com/github" \
                 sh "$installer"; then
                rm -f -- "$installer"
                printf '%s\n' 'uv 安装失败。请检查网络、curl 和目录写权限，或先按 README 安装 uv 再重试。' >&2
                return 1
            fi
        fi
        rm -f -- "$installer"
    fi

    printf '%s\n' '正在准备 Python 3.12 和 Server 依赖。翻译时请保持此终端打开。'
    # Prepare separately: a Server error must never trigger another launch.
    UV_HTTP_TIMEOUT=${UV_HTTP_TIMEOUT:-30}
    UV_HTTP_RETRIES=${UV_HTTP_RETRIES:-1}
    export UV_HTTP_TIMEOUT UV_HTTP_RETRIES
    prepare() {
        uv run --no-project --python 3.12 --with-requirements requirements.txt python -c 'pass'
    }
    if ! prepare; then
        ready=false
        for source in https://pypi.tuna.tsinghua.edu.cn/simple https://mirrors.ustc.edu.cn/pypi/simple https://pypi.org/simple; do
            printf '%s\n' "环境准备失败，自动尝试依赖源：$source"
            UV_DEFAULT_INDEX=$source
            export UV_DEFAULT_INDEX
            if prepare; then ready=true; break; fi
        done
        if [ "$ready" != true ]; then
            printf '%s\n' '自动换源后仍无法准备环境。请查看上方错误：Python 下载、代理或目录权限问题不能通过更换 PyPI 源解决。' >&2
            return 1
        fi
    fi
    uv run --offline --no-project --python 3.12 --with-requirements requirements.txt server.py --reuse-running --update-mode=notify "$@"
}

start_server "$@"
result=$?
if [ -t 0 ]; then
    printf '%s' '按回车关闭此窗口……'
    read -r answer
fi
exit "$result"
