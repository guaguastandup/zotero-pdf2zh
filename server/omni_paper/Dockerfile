# Build from stdin with no host build context. No paper is needed during setup.
FROM debian:bookworm-slim
RUN apt-get update && DEBIAN_FRONTEND=noninteractive apt-get install -y --no-install-recommends \
    texlive-xetex texlive-luatex texlive-lang-chinese texlive-lang-japanese texlive-latex-extra texlive-science \
    texlive-fonts-recommended texlive-bibtex-extra biber ghostscript \
    && rm -rf /var/lib/apt/lists/* \
    && kpsewhich xeCJK.sty && kpsewhich luatex85.sty && kpsewhich FandolSong-Regular.otf && biber --version
USER 65534:65534
WORKDIR /tmp
ENV HOME=/tmp/home openin_any=p openout_any=p shell_escape=f
RUN mkdir -p "$HOME" && printf '%s\n' '\documentclass{article}\usepackage{xeCJK}\setCJKmainfont{FandolSong-Regular.otf}\begin{document}中文\end{document}' > smoke.tex \
    && xelatex -no-shell-escape -halt-on-error smoke.tex && test -s smoke.pdf
