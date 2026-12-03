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
            printf '%s\n' 'uv 安装失败。请检查网络、curl 和目录写权限，或先按 README 安装 uv 再重试。' >&2
            return 1
        fi
        rm -f -- "$installer"
    fi

    printf '%s\n' '正在准备 Python 3.12 和 Server 依赖。翻译时请保持此终端打开。'
    uv run --no-project --python 3.12 --with-requirements requirements.txt server.py --reuse-running --update-mode=notify "$@"
}

start_server "$@"
result=$?
if [ -t 0 ]; then
    printf '%s' '按回车关闭此窗口……'
    read -r answer
fi
exit "$result"
