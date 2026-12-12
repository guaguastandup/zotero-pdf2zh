#!/bin/sh
# Run from the extracted Server folder, also when launched by Finder or a desktop.
start_server() {
    unset CDPATH PYTHONHOME PYTHONPATH
    export PYTHONNOUSERSITE=1 PYTHONUTF8=1
    cd -P -- "$(dirname -- "$0")" || return 1
    if [ ! -f server.py ] || [ ! -f requirements.txt ]; then
        printf '%s\n' '请先完整解压 server.zip，启动文件应与 server.py、requirements.txt 位于同一个文件夹。 Extract all of server.zip. Keep the launcher beside server.py and requirements.txt.' >&2
        return 1
    fi

    # GUI sessions may omit the paths used by the uv installer or Homebrew.
    PATH="$PATH:$HOME/.local/bin:/opt/homebrew/bin:/usr/local/bin:$PWD/.launcher-tools"
    export PATH
    if ! command -v uv >/dev/null 2>&1; then
        printf '%s\n' '首次启动：正在从 astral.sh 下载 uv 到本目录的 .launcher-tools。 Downloading uv into .launcher-tools.'
        installer=$(mktemp) || return 1
        if ! curl -fLsS --proto '=https' https://astral.sh/uv/install.sh -o "$installer" ||
           ! UV_UNMANAGED_INSTALL="$PWD/.launcher-tools" sh "$installer" ||
           [ ! -x "$PWD/.launcher-tools/uv" ]; then
            rm -f -- "$installer"
            printf '%s\n' '从 astral.sh 安装 uv 失败，改用国内备用镜像 uv.agentsmirror.com。 uv download failed. Trying a mirror.'
            installer=$(mktemp) || return 1
            # 只借用镜像下载官方安装器和 uv 程序，不执行会改写 shell 配置的 install-cn.sh。
            if ! curl -fLsS --proto '=https' \
                https://uv.agentsmirror.com/github/astral-sh/uv/releases/download/latest/uv-installer.sh \
                -o "$installer" ||
               ! UV_UNMANAGED_INSTALL="$PWD/.launcher-tools" \
                 UV_INSTALLER_GHE_BASE_URL="https://uv.agentsmirror.com/github" \
                 sh "$installer" ||
               [ ! -x "$PWD/.launcher-tools/uv" ]; then
                rm -f -- "$installer"
                printf '%s\n' 'uv 安装失败。请检查网络、curl 和目录写权限，或先按 README 安装 uv 再重试。 Check network access, curl and folder permissions, or install uv as described in the README.' >&2
                return 1
            fi
        fi
        rm -f -- "$installer"
    fi

    printf '%s\n' '正在准备 Python 3.12 和 Server 依赖。翻译时请保持此终端打开。 Preparing Python 3.12 and dependencies. Keep this window open.'
    # Prepare separately: a Server error must never trigger another launch.
    UV_HTTP_TIMEOUT=${UV_HTTP_TIMEOUT:-30}
    UV_HTTP_RETRIES=${UV_HTTP_RETRIES:-1}
    export UV_HTTP_TIMEOUT UV_HTTP_RETRIES
    prepare() {
        uv run --isolated --no-project --python 3.12 --with-requirements requirements.txt \
            python -E -s -X utf8 -c "import flask, toml, pypdf, pymupdf, packaging; import sys; print('Server Python: ' + sys.executable)"
    }
    if ! prepare; then
        ready=false
        for source in https://pypi.tuna.tsinghua.edu.cn/simple https://mirrors.ustc.edu.cn/pypi/simple https://pypi.org/simple; do
            printf '%s\n' "环境准备失败，正在重试 / Retrying with $source"
            UV_DEFAULT_INDEX=$source
            export UV_DEFAULT_INDEX
            if prepare; then ready=true; break; fi
        done
        if [ "$ready" != true ]; then
            printf '%s\n' '自动换源后仍无法准备环境。请查看上方错误：Python 下载、代理或目录权限问题不能通过更换 PyPI 源解决。 Setup failed. Check the Python download, proxy and folder permissions.' >&2
            return 1
        fi
    fi
    uv run --offline --isolated --no-project --python 3.12 --with-requirements requirements.txt \
        python -E -s -X utf8 server.py --reuse-running --update-mode=notify "$@"
}

start_server "$@"
result=$?
if [ -t 0 ]; then
    printf '%s' '按回车关闭此窗口…… Press Enter to close.'
    read -r answer
fi
exit "$result"
