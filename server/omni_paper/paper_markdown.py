"""Paragraph-aligned reading and local extraction for MinerU Markdown.

The source is authoritative. Never infer a pairing by splitting a completed
translation, since a model can merge paragraphs or insert blank lines.
"""
from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
import re

from .repair import pieces


@dataclass(frozen=True)
class Block:
    kind: str
    source: str


_FENCE = re.compile(r"^ *(`{3,}|~{3,})")
_HEADING = re.compile(r"^ {0,3}#{1,6}\s+")
_LIST = re.compile(r"^\s*(?:[-+*]|\d+[.)])\s+")
_TABLE = re.compile(r"^\s*(?:\||<table\b)", re.I)
DISPLAY_ENVS = r"(?:equation|align|alignat|gather|multline|eqnarray|flalign)\*?|displaymath|math"
TEX_CITATION = r"\\(?:[cC]ite\w*|[Pp]arencite|[Tt]extcite|[Aa]utocite|[Ff]ootcite|[Nn]ocite)"
TEX_REFERENCE = r"\\(?:[cC]ref|[aA]utoref|ref|eqref|pageref|nameref)"
TEX_OPTIONS = r"\*?(?:[ \t]*\[[^\]\n]*\]){0,2}[ \t]*"
INLINE_TEX = (r"\\\(.*?\\\)|\\\$|(?<!\\)\$(?:\\.|[^$\\\n])+\$"
              r"|\\verb\*?([^\sA-Za-z])[^\n]*?\1")
_DISPLAY = re.compile(r"^(\$\$|\\\[|\\begin\{(" + DISPLAY_ENVS + r")\})")
_INLINE = re.compile(
    r"(?<!\x60)\x60+[^\x60\n]+\x60+|" + INLINE_TEX
    + r"|!?\[[^\]\n]*\]\((?:[^()\n]|\([^()\n]*\))*\)"
    r"|\[\d+(?:[\s,–-]+\d+)*\]"
    r"|~?(?:" + TEX_CITATION + "|" + TEX_REFERENCE + r"|\\(?:label|url|includegraphics))"
    + TEX_OPTIONS + r"\{[^{}\n]*\}"
    r"|\\(?:footnote|texttt|thanks)\{(?:[^{}\\]|\\.|\{(?:[^{}\\]|\\.|\{[^{}]*\})*\})*\}"
    r"|\\[%&#_{} ]"
    r"|https?://[^\s<>{}]+"
)
# Keep wrapper syntax out of the model while translating the visible text.
# Unknown commands with literal groups are opaque (including nested arguments).
_GROUP = r"\{(?:[^{}\\]|\\.|\{(?:[^{}\\]|\\.|\{[^{}]*\})*\})*\}"
_TEX_INLINE = re.compile(
    _INLINE.pattern
    + r"|(?P<opening>\\(?:emph|textbf|textit|textsc|textsf|textrm|underline|textnormal)\s*\{"
    + r"|\\(?:href|textcolor|hyperref)" + TEX_OPTIONS + r"\{[^{}\n]*\}\{)"
    + r"|(?P<closing>\})"
    + r"|\\[A-Za-z@]+\*?(?:\[[^\]\n]*\])*(?:" + _GROUP + r")+"
    + r"|\\[A-Za-z@]+\b"
)
_TEX_LEGACY = re.compile(_TEX_INLINE.pattern.replace(
    r"(?P<opening>", r"\{\\(?:bf|it|em|rm|sc|tt)\s+\\[A-Za-z@]+\}|(?P<opening>\{\\(?:bf|it|em|rm|sc|tt)\s+|"
))
# TeX line breaks and grouped font declarations can occur inside prose.
_FONT_GROUP = r"\{\\(?:bf|it|em|rm|sc|tt|small|scriptsize|footnotesize|bfseries|itshape|ttfamily)\s+"
_TEX_PROSE = re.compile(
    r"\\\\(?:\[[^\]\n]*\])?|" +
    _TEX_LEGACY.pattern.replace(r"\{\\(?:bf|it|em|rm|sc|tt)\s+", _FONT_GROUP)
)
_FONT_GROUP_V4 = (
    r"\{\\(?:bf|it|em|rm|sc|tt|tiny|scriptsize|footnotesize|small|normalsize|large|Large|LARGE|huge|Huge"
    r"|bfseries|itshape|ttfamily|scshape|rmfamily|sffamily|slshape)\s+"
)
_TEX_ASSIGN_V4 = (
    r"\\(?:looseness|Urlmuskip|baselineskip|tabcolsep|itemsep|parskip|parindent|tolerance|clubpenalty|widowpenalty)\b"
    r"[ \t]*(?:=[ \t]*)?[+-]?[\d.]+(?:[ \t]*(?:pt|bp|in|cm|mm|em|ex|mu))?"
    r"(?:[ \t]+(?:plus|minus)[ \t]*[+-]?[\d.]+(?:[ \t]*(?:pt|bp|in|cm|mm|em|ex|mu))?)*(?:[ \t]*\\relax\b)?|"
)
_TEX_PROSE_V4 = re.compile(
    _TEX_ASSIGN_V4
    + _TEX_PROSE.pattern.replace(_FONT_GROUP, _FONT_GROUP_V4).replace(r"\\[%&#_{} ]", r"\\[%&#_{} ,;:!/@]")
)
# A grouped zero-argument name (e.g. {\tf}) is one opaque marker.
_TEX_PROSE_V5 = re.compile(r"\{\\[A-Za-z@]+\}|" + _TEX_PROSE_V4.pattern)
_TOKEN = re.compile(r"⟦KEEP_\d+⟧")


def blocks(markdown: str) -> Iterator[Block]:
    """Recognize common MinerU blocks. Pass complex layout through unchanged."""
    lines = markdown.splitlines()
    i = 0
    while i < len(lines):
        if not lines[i].strip():
            i += 1
            continue
        start = i
        line = lines[i]
        stripped = line.strip()
        i += 1
        fence = _FENCE.match(line)
        display = _DISPLAY.match(stripped)
        if fence:
            marker = fence[1]
            end = re.compile(re.escape(marker[0]) + "{%d,}" % len(marker))
            while i < len(lines):
                i += 1
                if end.fullmatch(lines[i - 1].strip()):
                    break
            kind = "code"
        elif display:
            closing = "$$" if display[1] == "$$" else (
                r"\end{" + display[2] + "}" if display[2] else r"\]"
            )
            if closing not in stripped[display.end():]:
                while i < len(lines):
                    i += 1
                    if closing in lines[i - 1]:
                        break
            kind = "equation"
        elif _HEADING.match(line):
            kind = "heading"
        elif stripped.lower().startswith("<table"):
            while "</table>" not in lines[i - 1].lower() and i < len(lines):
                i += 1
            kind = "table"
        elif stripped.startswith("![") and _INLINE.fullmatch(stripped):
            kind = "image"
        else:
            kind = "paragraph"
            if (_LIST.match(line) or stripped.startswith((">", "<", "|"))
                    or line.startswith(("    ", "\t")) or re.fullmatch(r"[-_*]{3,}", stripped)
                    or ("|" in line and i < len(lines) and re.match(r"^\s*:?-{3,}\s*\|", lines[i]))):
                kind = "layout"
            while i < len(lines) and lines[i].strip():
                other = lines[i]
                if (_FENCE.match(other) or _HEADING.match(other) or _DISPLAY.match(other.strip())
                        or other.lstrip().startswith(("![", "<table"))
                        or (kind == "paragraph" and (_TABLE.match(other) or _LIST.match(other)))):
                    break
                i += 1
        yield Block(kind, "\n".join(lines[start:i]))


@dataclass(frozen=True)
class Passage:
    block: Block
    prompt: str
    protected: tuple[str, ...]

    def render(self, translation: str) -> str:
        text = "".join(value for _, value in pieces(self, translation.strip())).strip()
        # Keep one heading in the outline, with its translation underneath.
        if self.block.kind == "heading":
            text = _HEADING.sub("", text)
        return self.block.source + "\n\n" + "\n".join(
            "> " + line if line else ">" for line in text.splitlines()
        )


def passages(markdown: str, *, slot_version=4) -> Iterator[Passage]:
    for block in blocks(markdown):
        text = _HEADING.sub("", block.source) if block.kind == "heading" else block.source
        if block.kind not in ("heading", "paragraph") or _TOKEN.search(text):
            yield Passage(block, "", ())
            continue
        protected = []

        depth = 0
        malformed = False

        def protect(match):
            nonlocal depth, malformed
            if match.lastgroup == "opening":
                depth += 1
            elif match.lastgroup == "closing":
                depth -= 1
                malformed |= depth < 0
            protected.append(match[0])
            return f"⟦KEEP_{len(protected) - 1}⟧"

        inline = _INLINE
        if "\\" in text:
            inline = _TEX_PROSE_V5 if slot_version >= 5 else {1: _TEX_INLINE, 2: _TEX_LEGACY, 3: _TEX_PROSE}.get(slot_version, _TEX_PROSE_V4)
        prompt = inline.sub(protect, text)
        plain = _TOKEN.sub("", prompt)
        # Avoid sending incomplete math, unparsed markup, unbalanced braces or standalone figures.
        if inline is not _INLINE and (depth or malformed or "{" in plain or (slot_version >= 4 and "}" in plain) or "\\" in plain):
            prompt = ""
        elif slot_version >= 4 and inline is _INLINE and ("{" in plain or "}" in plain) and not re.fullmatch(r"\{*[^{}]+\}*", text):
            prompt = ""
        elif not any(c.isalpha() for c in plain) or any(x in plain for x in ("$", r"\(", r"\[", "![", "`")):
            prompt = ""
        yield Passage(block, prompt, tuple(protected))


def outline(document: list[Block]) -> Iterator[str]:
    """Use one-based source block numbers, scoped to this Markdown file."""
    yield f"{len(document)} blocks"
    for number, block in enumerate(document, 1):
        if block.kind == "heading":
            yield f"{number}  {block.source[:160]}"


def main():
    """Read only a local source file. No server, network or API keys required."""
    import argparse
    from pathlib import Path

    parser = argparse.ArgumentParser(description="Outline or read selected blocks of a source Markdown file.")
    parser.add_argument("source", type=Path)
    mode = parser.add_mutually_exclusive_group(required=True)
    mode.add_argument("--outline", action="store_true", help="Print block count and numbered headings")
    mode.add_argument("--blocks", metavar="N-M", help="Print a one-based block or inclusive range")
    args = parser.parse_args()
    try:
        document = list(blocks(args.source.read_text(encoding="utf-8-sig")))
    except (OSError, UnicodeError) as exc:
        parser.error(str(exc))
    if args.outline:
        print("\n".join(outline(document)))
        return
    match = re.fullmatch(r"([1-9]\d{0,8})(?:-([1-9]\d{0,8}))?", args.blocks)
    if not match:
        parser.error("Use --blocks 3 or --blocks 3-7")
    start, end = int(match[1]), int(match[2] or match[1])
    if not 1 <= start <= end <= len(document):
        parser.error(f"Invalid range for a document with {len(document)} blocks")
    print("\n\n".join(block.source for block in document[start - 1:end]))


if __name__ == "__main__":
    main()
