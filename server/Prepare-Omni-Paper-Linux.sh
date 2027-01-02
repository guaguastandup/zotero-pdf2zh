#!/bin/sh
set -eu
cd "$(dirname "$0")"
export TEXMFHOME="${OMNI_TEXMF:-$PWD/.cache/omni-texmf}"
for candidate in "${OMNI_TEXBIN:-}" /usr/local/texlive/*/bin/* /opt/texlive/*/bin/* "$HOME/.zotero-pdf2zh/tex"/*/*/bin/* "$HOME/.TinyTeX/bin"/*; do
    if [ -n "$candidate" ] && [ -x "$candidate/xelatex" ] && [ -x "$candidate/xdvipdfmx" ]; then
        PATH="$candidate:$PATH"
        export PATH
        break
    fi
done

userns_ok() {
    command -v bwrap >/dev/null &&
        bwrap --unshare-all --ro-bind /usr /usr --dev /dev --proc /proc --tmpfs /tmp /bin/sh -c 'exit 0' >/dev/null 2>&1
}

ready() {
    command -v xelatex >/dev/null && command -v xdvipdfmx >/dev/null &&
        command -v bwrap >/dev/null && kpsewhich xeCJK.sty >/dev/null && userns_ok
}

if command -v xelatex >/dev/null && ! kpsewhich xeCJK.sty >/dev/null 2>&1; then
    for py in "$PWD/zotero-pdf2zh-next-venv/bin/python" "$PWD/.venv/bin/python" python3; do
        if command -v "$py" >/dev/null 2>&1; then
            PYTHONPATH="$PWD" "$py" -c 'from omni_paper.paper_native import prepare_missing; prepare_missing("xeCJK.sty", lambda: None); prepare_missing("ctex.sty", lambda: None)' >/dev/null 2>&1 || true
            break
        fi
    done
fi

if ! ready && command -v apt-get >/dev/null; then
    echo '检测到 Debian / Ubuntu，可通过 apt 安装本地 TeX Live、中文字体、Ghostscript 与 bubblewrap。'
    printf 'Install local TeX, fonts, ghostscript and bubblewrap via apt (several GB)? [y/N] '
    read -r answer
    case "$answer" in y|Y)
        elevate=""
        if [ "$(id -u)" != 0 ]; then elevate=sudo; fi
        $elevate apt-get update && $elevate apt-get install --no-install-recommends \
            texlive-xetex texlive-luatex texlive-lang-chinese texlive-lang-japanese texlive-latex-extra texlive-science \
            texlive-fonts-recommended texlive-bibtex-extra biber ghostscript bubblewrap
    ;; esac
elif ! ready && command -v dnf >/dev/null; then
    echo '检测到 Fedora / RHEL，可通过 dnf 安装本地 TeX Live 与 bubblewrap。'
    printf 'Install local TeX, Chinese fonts, ghostscript and bubblewrap via dnf? [y/N] '
    read -r answer
    case "$answer" in y|Y)
        elevate=""
        if [ "$(id -u)" != 0 ]; then elevate=sudo; fi
        $elevate dnf install -y texlive-scheme-medium texlive-xecjk texlive-ctex \
            biber ghostscript bubblewrap google-noto-serif-cjk-sc-fonts
    ;; esac
elif ! ready && command -v pacman >/dev/null; then
    echo '检测到 Arch Linux，可通过 pacman 安装本地 TeX Live 与 bubblewrap。'
    printf 'Install local TeX, Chinese fonts, ghostscript and bubblewrap via pacman? [y/N] '
    read -r answer
    case "$answer" in y|Y)
        elevate=""
        if [ "$(id -u)" != 0 ]; then elevate=sudo; fi
        $elevate pacman -S --needed texlive-xetex texlive-luatex texlive-langchinese texlive-langjapanese texlive-latexextra \
            texlive-science texlive-bibtexextra biber ghostscript bubblewrap noto-fonts-cjk
    ;; esac
fi

if command -v bwrap >/dev/null && ! userns_ok; then
    echo '提示：bubblewrap 被系统内核或 AppArmor 限制了非特权用户命名空间（如 Ubuntu 24.04+）。'
    echo 'Hint: Unprivileged user namespaces are restricted (e.g. sysctl kernel.apparmor_restrict_unprivileged_userns=0).'
fi

if ready; then
    echo '已找到本地 TeX 和 bubblewrap 隔离环境。Local TeX and bubblewrap are ready.'
    exit 0
fi
echo '建议优先安装本地 TeX Live、中文宏包和 bubblewrap。可选 Docker 镜像需要数 GB。'
printf 'Build optional Docker fallback image? [y/N] '
read -r answer
case "$answer" in y|Y) ;; *) exit 0;; esac
host=$(docker context inspect --format '{{.Endpoints.docker.Host}}' 2>/dev/null) || {
    echo 'Start local Docker Engine first. 请先启动本机 Docker。'; exit 1;
}
if [ -z "${DOCKER_CONTEXT:-}" ]; then host=${DOCKER_HOST:-$host}; fi
case "$host" in unix:///*) ;; *) echo 'Local Docker only. 仅支持本机 Docker。'; exit 1;; esac
echo 'One-time TeX download, several GB. 首次下载需要数 GB 空间。'
docker --host "$host" build -t omni-paper-tex:1 - < omni_paper/Dockerfile
echo 'Omni Paper is ready. 已准备好，可返回 Zotero。'
