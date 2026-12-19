#!/usr/bin/env python3
"""Export README.md to a cleanly paginated, human-readable A4 PDF via headless Chrome.

Usage:
    uv run --no-project --with markdown-it-py python tools/export_readme_pdf.py [output.pdf]
"""

from __future__ import annotations

import base64
import mimetypes
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

from markdown_it import MarkdownIt


GITHUB_ALERT_META = {
    "NOTE": ("说明", "#0969da", "#ddf4ff"),
    "TIP": ("提示", "#1a7f37", "#dafbe1"),
    "IMPORTANT": ("重要", "#8250df", "#fbefff"),
    "WARNING": ("注意", "#9a6700", "#fff8c5"),
    "CAUTION": ("警告", "#cf222e", "#ffebe9"),
}


def find_chrome() -> str:
    candidates = [
        "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
        "/Applications/Chromium.app/Contents/MacOS/Chromium",
        shutil.which("google-chrome") or "",
        shutil.which("chromium") or "",
        shutil.which("chromium-browser") or "",
        r"C:\Program Files\Google\Chrome\Application\chrome.exe",
        r"C:\Program Files (x86)\Google\Chrome\Application\chrome.exe",
    ]
    for path in candidates:
        if path and pathlib.Path(path).exists():
            return path
    raise RuntimeError("未找到 Chrome / Chromium，请先安装 Google Chrome 或 Chromium。")


def make_md() -> MarkdownIt:
    return MarkdownIt("commonmark", {"html": True, "linkify": False}).enable(
        ["table", "strikethrough"]
    )


def preprocess_github_alerts(md_text: str, md: MarkdownIt) -> str:
    """Convert GitHub-flavored > [!TYPE] blockquotes into clean HTML callouts."""
    lines = md_text.splitlines()
    out: list[str] = []
    i = 0
    while i < len(lines):
        m = re.match(r"^>\s*\[!(NOTE|TIP|IMPORTANT|WARNING|CAUTION)\]\s*$", lines[i])
        if not m:
            out.append(lines[i])
            i += 1
            continue
        kind = m.group(1)
        label, color, bg = GITHUB_ALERT_META[kind]
        body_lines: list[str] = []
        i += 1
        while i < len(lines) and lines[i].startswith(">"):
            body_lines.append(re.sub(r"^>\s?", "", lines[i]))
            i += 1
        inner_html = md.render("\n".join(body_lines))
        out.append(
            f'\n<div class="gh-alert" style="border-left-color:{color};background:{bg};">'
            f'<div class="gh-alert-title" style="color:{color};">{label}</div>'
            f'<div class="gh-alert-body">{inner_html}</div>'
            f"</div>\n"
        )
    return "\n".join(out)


def inline_local_images(html_body: str, repo_root: pathlib.Path) -> str:
    """Embed local images as data URIs so Chrome renders them reliably offline."""
    def _replace(match: re.Match[str]) -> str:
        prefix, src, suffix = match.group(1), match.group(2), match.group(3)
        if src.startswith(("http://", "https://", "data:", "file://")):
            return match.group(0)
        img_path = (repo_root / src).resolve()
        if not img_path.exists():
            return match.group(0)
        mime, _ = mimetypes.guess_type(str(img_path))
        if not mime:
            mime = "image/svg+xml" if img_path.suffix == ".svg" else "image/png"
        b64 = base64.b64encode(img_path.read_bytes()).decode("ascii")
        return f'{prefix}data:{mime};base64,{b64}{suffix}'

    return re.sub(r'(<img[^>]+src=")([^"]+)(")', _replace, html_body)


def build_print_html(md_path: pathlib.Path) -> str:
    repo_root = md_path.parent.resolve()
    raw = md_path.read_text(encoding="utf-8")
    md = make_md()

    pre = preprocess_github_alerts(raw, md)
    # Render Markdown inside <div align="center"> cleanly (GFM behavior)
    def _render_centered(m: re.Match[str]) -> str:
        inner = m.group(1).strip()
        return f'\n<div class="center-block">\n{md.render(inner)}\n</div>\n'

    pre = re.sub(
        r'<div\s+align="center">(.*?)</div>',
        _render_centered,
        pre,
        flags=re.S,
    )

    body = md.render(pre)
    body = inline_local_images(body, repo_root)

    return f"""<!DOCTYPE html>
<html lang="zh-CN">
<head>
<meta charset="utf-8" />
<title>Zotero PDF2zh 使用指南</title>
<style>
  @page {{
    size: A4;
    margin: 15mm 14mm 16mm 14mm;
    @bottom-center {{
      content: "Zotero PDF2zh 使用指南 · 第 " counter(page) " / " counter(pages) " 页";
      font-size: 8.5pt;
      color: #6b7280;
      font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Microsoft YaHei", sans-serif;
    }}
  }}
  @page :first {{
    margin-top: 12mm;
  }}
  * {{
    box-sizing: border-box;
  }}
  body {{
    margin: 0;
    padding: 0;
    color: #1f2328;
    font-family: -apple-system, BlinkMacSystemFont, "PingFang SC", "Hiragino Sans GB", "Microsoft YaHei", "Segoe UI", sans-serif;
    font-size: 10pt;
    line-height: 1.62;
    word-break: break-word;
  }}
  a {{
    color: #0969da;
    text-decoration: none;
  }}
  h1, h2, h3, h4 {{
    color: #111827;
    font-weight: 700;
    line-height: 1.3;
    break-after: avoid;
    page-break-after: avoid;
    break-inside: avoid;
    page-break-inside: avoid;
  }}
  h2 {{
    font-size: 14.5pt;
    margin: 16pt 0 8pt;
    padding-bottom: 4pt;
    border-bottom: 1.5px solid #e5e7eb;
  }}
  h3 {{
    font-size: 11.8pt;
    margin: 12pt 0 6pt;
  }}
  h4 {{
    font-size: 10.5pt;
    margin: 10pt 0 4pt;
  }}
  p {{
    margin: 0 0 7pt;
    orphans: 3;
    widows: 3;
  }}
  ul, ol {{
    margin: 4pt 0 8pt;
    padding-left: 18pt;
  }}
  li {{
    margin-bottom: 3.5pt;
  }}
  li > ul, li > ol {{
    margin-top: 3pt;
    margin-bottom: 4pt;
  }}
  hr {{
    border: none;
    border-top: 1px solid #e5e7eb;
    margin: 12pt 0;
  }}
  code {{
    font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace;
    font-size: 8.8pt;
    background: #f3f4f6;
    padding: 1pt 3.5pt;
    border-radius: 3pt;
    color: #1f2328;
  }}
  pre {{
    background: #f6f8fa;
    border: 1px solid #e5e7eb;
    border-radius: 6pt;
    padding: 8pt 10pt;
    margin: 6pt 0 10pt;
    overflow-x: hidden;
    white-space: pre-wrap;
    word-break: break-word;
    break-inside: avoid;
    page-break-inside: avoid;
  }}
  pre code {{
    background: none;
    padding: 0;
    font-size: 8.5pt;
    line-height: 1.5;
  }}
  blockquote {{
    margin: 6pt 0 9pt;
    padding: 6pt 10pt;
    border-left: 3pt solid #d0d7de;
    background: #f8fafc;
    color: #4b5563;
    break-inside: avoid;
    page-break-inside: avoid;
  }}
  .gh-alert {{
    margin: 8pt 0 10pt;
    padding: 7pt 11pt;
    border-left: 3.5pt solid #0969da;
    border-radius: 0 5pt 5pt 0;
    break-inside: avoid;
    page-break-inside: avoid;
  }}
  .gh-alert-title {{
    font-weight: 700;
    font-size: 9.8pt;
    margin-bottom: 3pt;
  }}
  .gh-alert-body p:last-child,
  .gh-alert-body ul:last-child {{
    margin-bottom: 0;
  }}
  table {{
    width: 100%;
    border-collapse: collapse;
    margin: 7pt 0 11pt;
    font-size: 9pt;
    line-height: 1.48;
  }}
  thead {{
    display: table-header-group;
  }}
  tr {{
    break-inside: avoid;
    page-break-inside: avoid;
  }}
  th, td {{
    border: 1px solid #d0d7de;
    padding: 5pt 7pt;
    text-align: left;
    vertical-align: top;
  }}
  th {{
    background: #f6f8fa;
    font-weight: 600;
  }}
  img {{
    max-width: 100%;
    height: auto;
    break-inside: avoid;
    page-break-inside: avoid;
  }}
  .center-block {{
    text-align: center;
    margin: 8pt 0 10pt;
    break-inside: avoid;
    page-break-inside: avoid;
  }}
  .center-block img {{
    max-height: 112mm;
    width: auto !important;
    max-width: 100%;
  }}
  img[src*="img.shields.io"],
  img[src*="contrib.rocks"] {{
    max-height: 20px !important;
    vertical-align: middle;
    margin: 1px;
  }}
  img[src*="favicon"] {{
    max-height: 48px !important;
  }}
  td img {{
    max-height: 62mm;
    width: auto !important;
    max-width: 100%;
    display: block;
    margin: 0 auto;
  }}
  small {{
    color: #57606a;
    font-size: 8.5pt;
  }}
  h2 + *, h3 + *, h4 + * {{
    break-before: avoid;
    page-break-before: avoid;
  }}
</style>
</head>
<body>
{body}
</body>
</html>
"""


def main() -> None:
    repo_root = pathlib.Path(__file__).resolve().parent.parent
    md_path = repo_root / "README.md"
    out_pdf = (
        pathlib.Path(sys.argv[1]).resolve()
        if len(sys.argv) > 1
        else repo_root / "dist" / "README.pdf"
    )
    out_pdf.parent.mkdir(parents=True, exist_ok=True)

    chrome = find_chrome()
    html_text = build_print_html(md_path)

    with tempfile.NamedTemporaryFile("w", suffix=".html", encoding="utf-8", delete=False) as f:
        f.write(html_text)
        tmp_html = pathlib.Path(f.name)

    try:
        subprocess.run(
            [
                chrome,
                "--headless=new",
                "--disable-gpu",
                "--no-pdf-header-footer",
                "--virtual-time-budget=4000",
                f"--print-to-pdf={out_pdf}",
                tmp_html.as_uri(),
            ],
            check=True,
        )
    finally:
        tmp_html.unlink(missing_ok=True)

    print(f"PDF generated successfully: {out_pdf} ({out_pdf.stat().st_size / 1024:.1f} KB)")


if __name__ == "__main__":
    main()
