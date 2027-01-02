"""Map translated passages back into TeX. Only the original project supplies TeX syntax."""
from __future__ import annotations

from dataclasses import dataclass
from functools import lru_cache
import base64
import hashlib
import json
import logging
import io
import lzma
import os
from pathlib import Path
import posixpath
import re
import shutil
import signal
import ssl
import subprocess
import sys
import tarfile
import tempfile
import threading
import time
import http.client
import zipfile

from .layout import (
    balanced_group,
    labels,
    math_macro_regex,
    noop_macros,
    rule_macros,
    split_macros,
    text_macros,
    visible,
)
from .paper_markdown import _FONT_GROUP, _FONT_GROUP_V4, Passage, passages
from .paper_source import (
    _ARG,
    _ARG_V4,
    _BEGIN,
    _END,
    _GROUP_TEXT_V4,
    _HEADING,
    _HEADING_V4,
    _KEEP,
    _KEEP_V4,
    _TITLE,
    _TITLE_V4,
    _ARG_V4,
    SourceError,
    expand,
    iter_keep_v4,
    tex_files,
)
from .repair import pieces
from .runtime import _is_windows_reserved_relpath, cache_eps_get, cache_eps_put, font_map_args, has_missing_cjk_glyph, parse_compile_failure

_BREAK = re.compile(
    r"\n[ \t]*\n(?:\s*\n)*|\\(?:begin|end)\{[^{}]+\}(?:\[[^\]]*\])?"
    r"|\\(?:maketitle|printbibliography|large|Large|normalsize|centering|item|clearpage|newpage|pagebreak|appendix)\b(?:\[[^\]]*\])?"
    r"|\\(?:bibliography(?:style)?|color|label|vspace\*?|hspace\*?)\{[^{}]*\}"
)
_BREAK_V4 = re.compile(
    r"\n[ \t]*\n(?:\s*\n)*"
    r"|\\begin\{(?:minipage|multicols\*?|IEEEbiography|IEEEbiographynophoto|spacing|adjustwidth\*?|changemargin|subtable|subfigure)\}"
    r"(?:[ \t]*\[(?:[^\[\]]|\[[^\[\]]*\])*\])*(?:[ \t]*\{[^{}]*\})+"
    r"|\\(?:begin|end)\{[^{}]+\}(?:[ \t]*\[(?:[^\[\]]|\[[^\[\]]*\])*\])?"
    r"|(?P<item>\\item\b)(?:[ \t]*\[(?P<item_lbl>[^\[\]\n]+)\])?"
    r"|\\(?:maketitle|printbibliography|normalsize|large|Large|LARGE|huge|Huge|centering|raggedright|raggedleft|clearpage|cleardoublepage|newpage|pagebreak|appendix|FloatBarrier)\b(?:\[[^\]]*\])?"
    r"|\\(?:setlength|addtolength|setcounter|addtocounter)\s*\{[^{}]*\}\s*\{[^{}]*\}"
    r"|\\(?:looseness|Urlmuskip|baselineskip|tabcolsep|itemsep|parsep|topsep|partopsep|parskip|parindent|fboxsep|fboxrule|emergencystretch|tolerance|pretolerance|clubpenalty|widowpenalty|displaywidowpenalty|predisplaypenalty|postdisplaypenalty|interlinepenalty|hyphenpenalty|exhyphenpenalty|doublehyphendemerits|finalhyphendemerits|adjdemerits|hfuzz|vfuzz|overfullrule|lineskip|lineskiplimit|normallineskip)\b"
    r"[ \t]*(?:=[ \t]*)?[+-]?[\d.]+(?:[ \t]*(?:true[ \t]*)?(?:pt|bp|in|cm|mm|pc|dd|cc|sp|em|ex|mu|fil{1,3}))?"
    r"(?:[ \t]+(?:plus|minus)[ \t]*[+-]?[\d.]+(?:[ \t]*(?:pt|bp|in|cm|mm|pc|dd|cc|sp|em|ex|mu|fil{1,3}))?)*(?:[ \t]*\\relax\b)?"
    r"|\\(?:bibliography(?:style)?|addbibresource|color|pagecolor|label|vspace\*?|hspace\*?|pagenumbering|thispagestyle|pagestyle|bibliographystyle)\{[^{}]*\}"
)
_CAPTION = re.compile(r"\\caption" + _ARG)
_CAPTION_V4 = re.compile(
    r"\\(?:(?:caption|subcaption)"
    + _ARG_V4
    + r"|captionof\s*(?:\[[^\]]*\])?\s*\{[^{}]*\}\s*\{(?P<capof>"
    + _GROUP_TEXT_V4
    + r")\})"
)
_ABSTRACT_CMD = re.compile(r"\\abstract\b[ \t]*")
_META_CMD_V4 = re.compile(
    r"\\(?:author|affil|affiliation|address|altaffiltext|email|orcid|keywords|subjclass|pacs|thanks)"
    r"\*?(?:[ \t]*\[[^\]\n]*\])*[ \t]*(?=\{)"
)
_FOOTNOTE_CMD = re.compile(r"\\(footnote|footnotetext)(?:[ \t]*\[[^\]\n]*\])?[ \t]*(?=\{)")
_NON_PROSE_FN = re.compile(
    r"\\(?:url|href|label|[cC]ite\w*)\*?(?:\[[^\]]*\])*\{[^{}]*\}|https?://[^\s{}]+"
)
_FONT_GROUP_RE = re.compile(_FONT_GROUP_V4)
_ESC_BRACKET: dict[int, str] = {}
_ESC: dict[int, str] = {ord(c): "\\" + c for c in "#$%&_{}"}
_ESC.update(
    {
        92: r"\textbackslash{}",
        94: r"\textasciicircum{}",
        126: r"\textasciitilde{}",
        # Strip invisible zero-width formatting characters that cause Missing character warnings.
        0x00AD: "",
        0x200B: "",
        0x200C: "",
        0x200D: "",
        0x2060: "",
        0xFEFF: "",
        # Normalize non-breaking and thin spaces to regular spaces.
        0x00A0: " ",
        0x2009: " ",
        0x202F: " ",
    }
)
# Render common Unicode math, Greek, arrow, and unit symbols emitted by LLMs in plain prose.
for _ch, _tex in {
    "±": r"\pm",
    "∓": r"\mp",
    "×": r"\times",
    "÷": r"\div",
    "≤": r"\leq",
    "≥": r"\geq",
    "≠": r"\neq",
    "≈": r"\approx",
    "≡": r"\equiv",
    "∼": r"\sim",
    "≃": r"\simeq",
    "≅": r"\cong",
    "∝": r"\propto",
    "∞": r"\infty",
    "∂": r"\partial",
    "∇": r"\nabla",
    "∑": r"\sum",
    "∏": r"\prod",
    "∫": r"\int",
    "√": r"\surd",
    "∈": r"\in",
    "∉": r"\notin",
    "⊂": r"\subset",
    "⊆": r"\subseteq",
    "⊃": r"\supset",
    "⊇": r"\supseteq",
    "∪": r"\cup",
    "∩": r"\cap",
    "∅": r"\emptyset",
    "∀": r"\forall",
    "∃": r"\exists",
    "¬": r"\neg",
    "∧": r"\land",
    "∨": r"\lor",
    "⊕": r"\oplus",
    "⊗": r"\otimes",
    "→": r"\rightarrow",
    "←": r"\leftarrow",
    "↔": r"\leftrightarrow",
    "⇒": r"\Rightarrow",
    "⇐": r"\Leftarrow",
    "⇔": r"\Leftrightarrow",
    "↑": r"\uparrow",
    "↓": r"\downarrow",
    "⋅": r"\cdot",
    "α": r"\alpha",
    "β": r"\beta",
    "γ": r"\gamma",
    "δ": r"\delta",
    "ε": r"\varepsilon",
    "ζ": r"\zeta",
    "η": r"\eta",
    "θ": r"\theta",
    "ι": r"\iota",
    "κ": r"\kappa",
    "λ": r"\lambda",
    "μ": r"\mu",
    "ν": r"\nu",
    "ξ": r"\xi",
    "π": r"\pi",
    "ρ": r"\rho",
    "σ": r"\sigma",
    "τ": r"\tau",
    "υ": r"\upsilon",
    "φ": r"\varphi",
    "χ": r"\chi",
    "ψ": r"\psi",
    "ω": r"\omega",
    "Γ": r"\Gamma",
    "Δ": r"\Delta",
    "Θ": r"\Theta",
    "Λ": r"\Lambda",
    "Ξ": r"\Xi",
    "Π": r"\Pi",
    "Σ": r"\Sigma",
    "Υ": r"\Upsilon",
    "Φ": r"\Phi",
    "Ψ": r"\Psi",
    "Ω": r"\Omega",
}.items():
    _ESC[ord(_ch)] = rf"\ensuremath{{{_tex}}}"
_ESC[ord("°")] = r"\ensuremath{^\circ}"
_ESC[ord("℃")] = r"\ensuremath{^\circ}C"
_ESC_BRACKET.update(_ESC)
_ESC_BRACKET[ord("[")] = "{[}"
_ESC_BRACKET[ord("]")] = "{]}"


def _is_prose_footnote(body: str) -> bool:
    cleaned = _NON_PROSE_FN.sub(" ", body)
    return any(ch.isalpha() for ch in cleaned)


# A structural boundary inside a macro definition can leave closing braces
# before an independent paragraph group. Keep those braces outside the slot.
_GROUP_AFTER_DEFINITION = re.compile(r"\}+[ \t]*\r?\n[ \t]*(?=\{\\(?:noindent|small|footnotesize|smallskip)\b)")


def _trim_outer_braces(tex: str, start: int, end: int) -> tuple[int, int]:
    """Strip unmatched boundary braces or non-font outer `{...}` wrappers around TeX prose."""
    for _ in range(4):
        while start < end and tex[start].isspace():
            start += 1
        while end > start and tex[end - 1].isspace():
            end -= 1
        raw = tex[start:end]
        if not raw or "\\" not in raw or ("{" not in raw and "}" not in raw):
            break
        open_stack: list[int] = []
        unmatched_close: list[int] = []
        first_close_at: int | None = None
        i = 0
        while i < len(raw):
            ch = raw[i]
            if ch == "\\":
                i += 2
                continue
            if ch == "{":
                open_stack.append(i)
            elif ch == "}":
                if open_stack:
                    popped = open_stack.pop()
                    if popped == 0 and first_close_at is None:
                        first_close_at = i
                else:
                    unmatched_close.append(i)
            i += 1
        changed = False
        if unmatched_close and unmatched_close[-1] == len(raw) - 1:
            end -= 1
            changed = True
        elif open_stack and open_stack[0] == 0:
            start += 1
            changed = True
        elif (
            raw[0] == "{"
            and first_close_at == len(raw) - 1
            and not _FONT_GROUP_RE.match(raw)
        ):
            start += 1
            end -= 1
            changed = True
        if not changed:
            break
    return start, end


def _slots(tex, *, slot_version=5, paragraphs_out=None):
    """Yield non-overlapping spans in source order. Leave non-prose untouched."""
    begin = _BEGIN.search(tex)
    end = _END.search(tex, begin.end())
    def record(lo, hi):
        # Store whole paragraphs before inline macros and footnotes split them into
        # translation units. Nested footnote prose belongs to its enclosing range.
        if paragraphs_out is not None and hi > lo and (not paragraphs_out or lo >= paragraphs_out[-1][1]):
            paragraphs_out.append((lo, hi))

    if slot_version < 4:
        title = _TITLE.search(tex, 0, begin.start())
        if title:
            yield (*title.span(1), "# ")

        def legacy_prose(lo, hi):
            for heading in _HEADING.finditer(tex, lo, hi):
                yield from legacy_paragraphs(lo, heading.start())
                depth = ("chapter", "section", "subsection", "subsubsection", "paragraph").index(heading[1])
                yield (*heading.span(2), "#" * (depth + 2) + " ")
                lo = heading.end()
            yield from legacy_paragraphs(lo, hi)

        def legacy_paragraphs(lo, hi):
            for boundary in _BREAK.finditer(tex, lo, hi):
                record(lo, boundary.start())
                yield lo, boundary.start(), ""
                lo = boundary.end()
            record(lo, hi)
            yield lo, hi, ""

        pos = begin.end()
        for block in _KEEP.finditer(tex, pos, end.start()):
            yield from legacy_prose(pos, block.start())
            yield from labels(tex, block, slot_version=slot_version)
            pos = block.end()
        yield from legacy_prose(pos, end.start())
        return

    preamble = tex[: begin.start()]
    noops = noop_macros(preamble)
    noop_re = (
        re.compile(r"\\(?:" + "|".join(sorted(map(re.escape, noops), key=len, reverse=True)) + r")\b[ \t]*(?=\{)")
        if noops
        else None
    )
    r_macros = rule_macros(tex)
    extra_rules_re = (
        re.compile(r"\s*\\(?:" + "|".join(sorted(map(re.escape, r_macros), key=len, reverse=True)) + r")\b(?:\s*\{\s*\})?")
        if r_macros
        else None
    )
    extra_math = math_macro_regex(tex)
    keep_re = (
        re.compile(_KEEP_V4.pattern + "|" + extra_math.pattern, re.S)
        if extra_math is not None
        else _KEEP_V4
    )

    front_spans = []
    title = _TITLE_V4.search(tex, 0, begin.start())
    if title:
        front_spans.append((title.start(1), title.end(1), "# "))
    for abs_m in _ABSTRACT_CMD.finditer(tex, 0, begin.start()):
        grp = balanced_group(tex, abs_m.end(), begin.start())
        if grp and not any(not (grp[1] <= fs or grp[0] >= fe) for fs, fe, _ in front_spans):
            front_spans.append((grp[0], grp[1], "ABS"))
    for fs, fe, fpfx in sorted(front_spans):
        if fpfx == "ABS":
            for b in _BREAK_V4.finditer(tex, fs, fe):
                record(fs, b.start())
                yield fs, b.start(), ""
                fs = b.end()
            record(fs, fe)
            yield fs, fe, ""
        else:
            yield fs, fe, fpfx

    heading_levels = ("part", "chapter", "section", "subsection", "subsubsection", "paragraph", "subparagraph")

    def prose_clean(lo, hi):
        # Skip multi-paragraph no-op macros (\eat{...}), author/address blocks, and unwrap \abstract{...}.
        cursor = lo
        while cursor < hi:
            next_noop = noop_re.search(tex, cursor, hi) if noop_re else None
            next_meta = _META_CMD_V4.search(tex, cursor, hi)
            next_abs = _ABSTRACT_CMD.search(tex, cursor, hi)
            candidates = [m for m in (next_noop, next_meta, next_abs) if m is not None]
            if not candidates:
                break
            first = min(candidates, key=lambda m: m.start())
            pos_after = first.end()
            grp = balanced_group(tex, pos_after, hi)
            if grp is None:
                cursor = pos_after
                continue
            end_grp = grp[1] + 1
            # Commands like \altaffiltext{1}{Affiliation} carry two brace groups.
            if first is next_meta and first[0].lstrip().startswith(r"\altaffiltext"):
                grp2 = balanced_group(tex, end_grp, hi)
                if grp2 is not None:
                    end_grp = grp2[1] + 1
            yield from headings_and_paragraphs(lo, first.start())
            if first is next_abs:
                yield from prose_clean(grp[0], grp[1])
            lo = cursor = end_grp
        yield from headings_and_paragraphs(lo, hi)

    def headings_and_paragraphs(lo, hi):
        for heading in _HEADING_V4.finditer(tex, lo, hi):
            yield from paragraphs(lo, heading.start())
            depth = min(5, heading_levels.index(heading[1]))
            yield (*heading.span(2), "#" * (depth + 1 if heading[1] == "part" else depth + 1) + " ")
            lo = heading.end()
        yield from paragraphs(lo, hi)

    def paragraphs(lo, hi):
        for boundary in _BREAK_V4.finditer(tex, lo, hi):
            yield from split_inline_structures(lo, boundary.start())
            if boundary["item"] and boundary["item_lbl"]:
                for ilo, ihi, _ in visible(tex, *boundary.span("item_lbl"), slot_version=slot_version):
                    yield ilo, ihi, "[]"
            lo = boundary.end()
        yield from split_inline_structures(lo, hi)

    def split_inline_structures(lo, hi):
        record(lo, hi)
        cursor = lo
        while cursor < hi:
            fn = _FOOTNOTE_CMD.search(tex, cursor, hi)
            cap = _CAPTION_V4.search(tex, cursor, hi)
            if fn is None and cap is None:
                break
            if fn is not None and (cap is None or fn.start() <= cap.start()):
                grp = balanced_group(tex, fn.end(), hi)
                if grp is None:
                    cursor = fn.end()
                    continue
                if fn[1] == "footnote" and not _is_prose_footnote(tex[grp[0] : grp[1]]):
                    # Leave URL-only footnotes inline as a single KEEP marker.
                    cursor = grp[1] + 1
                    continue
                yield lo, fn.start(), ""
                if _is_prose_footnote(tex[grp[0] : grp[1]]):
                    yield from prose_clean(grp[0], grp[1])
                lo = cursor = grp[1] + 1
            else:
                span = cap.span(1) if cap[1] is not None else cap.span("capof")
                yield lo, cap.start(), ""
                yield span[0], span[1], ""
                lo = cursor = cap.end()
        yield lo, hi, ""

    pos = begin.end()
    if slot_version >= 5 and not title:
        # Some conference styles put the title in the body, inside \twocolumn[...].
        body_title = re.compile(r"(?m)^[ \t]*\\(?:title|icmltitle)" + _ARG_V4).search(tex, pos, end.start())
        if body_title and not _HEADING_V4.search(tex, pos, body_title.start()):
            yield from prose_clean(pos, body_title.start())
            yield *body_title.span(1), "# "
            pos = body_title.end()
    for block in iter_keep_v4(tex, pos, end.start(), keep_re):
        yield from prose_clean(pos, block.start())
        yield from labels(tex, block, slot_version=slot_version, extra_rules=extra_rules_re)
        pos = block.end()
    yield from prose_clean(pos, end.start())


def _plan_slots(tex, *, slot_version=5, paragraphs_out=None):
    macros = text_macros(tex[: _BEGIN.search(tex).start()])
    slots = (
        part
        for slot in _slots(tex, slot_version=slot_version, paragraphs_out=paragraphs_out)
        for part in split_macros(tex, *slot, macros)
    )
    for start, end, prefix in slots:
        bracket_safe = prefix == "[]"
        actual_prefix = "" if bracket_safe else prefix
        raw = tex[start:end]
        if not raw.strip():
            continue
        start += len(raw) - len(raw.lstrip())
        end -= len(raw) - len(raw.rstrip())
        if slot_version >= 4:
            if slot_version >= 5:
                boundary = _GROUP_AFTER_DEFINITION.match(tex, start, end)
                if boundary:
                    start = boundary.end()
            start, end = _trim_outer_braces(tex, start, end)
            raw = tex[start:end]
            if not raw.strip():
                continue
        source = actual_prefix + " ".join(raw.split())
        # TeX quotations use matching apostrophes, unlike Markdown code spans.
        # A pair of quoted phrases must not hide all the prose between them.
        if slot_version >= 3 and "`" in source:
            source = re.sub(r"``([^`]+?)''", r"“\1”", source)
            source = re.sub(r"(?<!`)`([^`']+)'(?!')", r"‘\1’", source)
        if slot_version >= 4 and r"\-" in source:
            source = re.sub(r"(?<=[A-Za-z])\\-(?=[A-Za-z])", "", source)
        pair = next(passages(source, slot_version=slot_version))
        if pair.prompt:
            yield start, end, pair, bracket_safe


def plan(tex, *, slot_version=5):
    for start, end, pair, _ in _plan_slots(tex, slot_version=slot_version):
        yield start, end, pair


def preserved_slots(paper, skip_references, skip_tables):
    """Map source ranges to the same expanded slot numbers used by project()."""
    if not (skip_references or skip_tables):
        return []
    tex = expand(tex_files(paper.archive), native=True, main=paper.main)
    events = re.compile(
        r"\\(begin|end)\s*\{(tabular\*?|tabularx|tabulary|longtable|supertabular|"
        r"longtblr|tblr|xltabular|ltablex|thebibliography|references)\}"
        r"|\\(?:section|chapter)\*?\s*(?:\[[^\]]*\])?\s*\{([^{}]*)\}|\\appendix\b"
    )
    depth, refs, result = 0, False, []
    matches = events.finditer(tex)
    event = next(matches, None)
    for n, (start, end, _) in enumerate(plan(tex, slot_version=paper.slot_version), 1):
        while event and event.start() <= start:
            action, env, title = event.groups()
            if env:
                is_ref = env in ("thebibliography", "references")
                if (is_ref and skip_references) or (not is_ref and skip_tables):
                    depth = max(0, depth + (1 if action == "begin" else -1))
            else:
                refs = skip_references and (title or "").strip().casefold() in {
                    "references", "bibliography", "works cited", "literature cited",
                    "参考文献", "參考文獻", "références", "referencias", "literatur",
                }
            event = next(matches, None)
        if depth or refs:
            result.append(n)
    return result


def native_markdown(tex, *, slot_version=5):
    # The PDF uses the original TeX. Keep display math and layout available
    # to Markdown readers too, without ever sending those blocks to the LLM.
    rows = [(start, pair.block.source) for start, _, pair in plan(tex, slot_version=slot_version)]
    begin = _BEGIN.search(tex)
    keep_re = _KEEP_V4 if slot_version >= 4 else _KEEP
    if slot_version >= 4:
        extra_math = math_macro_regex(tex)
        if extra_math is not None:
            keep_re = re.compile(_KEEP_V4.pattern + "|" + extra_math.pattern, re.S)
    cap_re = _CAPTION_V4 if slot_version >= 4 else _CAPTION
    block_iter = (
        iter_keep_v4(tex, begin.end(), _END.search(tex, begin.end()).start(), keep_re)
        if slot_version >= 4
        else keep_re.finditer(tex, begin.end(), _END.search(tex, begin.end()).start())
    )
    for match in block_iter:
        raw = match[0]
        env_name = match[2] if slot_version >= 4 else match[1]
        if (env_name or "").rstrip("*") in ("figure", "table", "wrapfigure", "wraptable", "sidewaysfigure", "sidewaystable"):
            raw = cap_re.sub("", raw)
        fence = "`" * max([3] + [len(x) + 1 for x in re.findall(r"`+", raw)])
        rows.append((match.start(), fence + "latex\n" + raw + "\n" + fence))
    return "\n\n".join(text for _, text in sorted(rows))


LAYOUT_SKIP = re.compile(
    r"\\[vh]skip\s*[+-]?(?:\d+(?:\.\d*)?|\.\d+)\s*(?:pt|in|cm|mm|bp|pc|dd|cc|sp|em|ex)\s*\]?"
)


@dataclass(frozen=True)
class NativeReply:
    pair: Passage
    text: str
    preserve: bool = False


def _replacement(pair, completed, *, bracket_safe=False):
    esc = _ESC_BRACKET if bracket_safe else _ESC
    if LAYOUT_SKIP.fullmatch(pair.block.source):
        return pair.block.source
    if isinstance(completed, NativeReply):
        if pair != completed.pair:
            raise SourceError("paper_invalid")
        reply = re.sub(r"\s*\n\s*", " ", completed.text.strip())
        if pair.block.kind == "heading":
            reply = re.sub(r"^#{1,6}\s+", "", reply)
        # A size declaration can split a group, e.g. {\bf \large{Title}}.
        # The plain-text slot after \large is "{Title}}". Reuse only braces
        # from the source, even if the model dropped or echoed them.
        if not pair.protected and ("{" in pair.prompt or "}" in pair.prompt):
            frame = re.fullmatch(r"(\{*)[^{}]+?(\}*)", pair.prompt)
            if frame:
                left, right = frame.groups()
                reply = reply.removeprefix(left).removesuffix(right).strip()
                return left + reply.translate(esc) + right
        # XeTeX can treat adjacent Unicode letters as part of a control word.
        result = []
        control = False
        for literal, value in pieces(pair, reply):
            if control and value and value[0].isalpha():
                result.append(" ")
            result.append(value if literal else value.translate(esc))
            control = literal and bool(re.search(r"\\[A-Za-z@]+$", value))
        out = "".join(result)
        # Collapse empty consecutive line breaks (\\ \\) and dangling trailing \\ when source did not end with \\.
        out = re.sub(r"(\\\\(?:\[[^\]]*\])?)(?:\s*\\\\(?:\[[^\]]*\])?)+", r"\1", out)
        if out.rstrip().endswith(r"\\") and not re.search(r"\\\\(?:\[[^\]]*\])?\s*$", pair.block.source):
            out = re.sub(r"\s*\\\\\s*$", "", out)
        return out
    # Older standalone clients may already have expanded the markers to Markdown.
    before = pair.block.source + "\n\n> "
    if not completed.startswith(before):
        raise SourceError("paper_invalid")
    text = re.sub(r"\n> ?", " ", completed[len(before) :])
    # Reinsert only tokens copied from the source. Model output is plain text.
    parts = []
    for token in pair.protected:
        plain, sep, text = text.partition(token)
        if not sep:
            raise SourceError("paper_invalid")
        parts.extend((plain.translate(esc), token))
    parts.append(text.translate(esc))
    return "".join(parts)


_RAW_LUA_RE = re.compile(r"\\(?:directlua|latelua|luadirect|luaexec|luacode\*?)\b")
_RAW_LUA_BYTES_RE = re.compile(rb"\\(?:directlua|latelua|luadirect|luaexec|luacode\*?)\b")


def _check_luatex_safe(tex: str, assets: dict[str, bytes]) -> None:
    """Reject untrusted projects containing raw Lua execution primitives before LuaLaTeX fallback."""
    if _RAW_LUA_RE.search(tex):
        raise RuntimeError("native_lualatex_unsafe")
    for name, data in assets.items():
        if name.lower().endswith((".tex", ".sty", ".cls", ".def", ".cfg", ".clo", ".fd", ".bbx", ".cbx", ".lbx")):
            if _RAW_LUA_BYTES_RE.search(data):
                raise RuntimeError("native_lualatex_unsafe")


def _prepare_minted_and_bbm(pre: str, body: str, assets: dict[str, bytes], *, use_fontspec_bbm: bool = True) -> tuple[str, str]:
    """Handle minted v2/v3 frozen caches under -jobname=omni-result and replace Type-3 bbm10."""
    # Strip pdfTeX-only axessibility package (CVPR 2021-2022) that crashes XeTeX/LuaTeX.
    pre = re.sub(r"\\usepackage(?:\[[^\]]*\])?\{axessibility\}", "", pre)
    # epstopdf is unneeded because EPS assets are pre-converted offline; defer \epstopdfsetup stub to avoid clash with epstopdf-base.
    pre = re.sub(
        r"\\usepackage(?:\[[^\]]*\])?\{epstopdf\}",
        r"\\AtBeginDocument{\\providecommand{\\epstopdfsetup}[1]{}}",
        pre,
    )
    # Always shim minted cleanly with pure-LaTeX fancyvrb under -no-shell-escape (avoids minted v3 'Outdated style definition' errors on pre-2024 frozencache files too).
    if re.search(r"\\usepackage(?:\[[^\]]*\])?\{minted\}", pre):
        pre = re.sub(
            r"\\usepackage(?:\[[^\]]*\])?\{minted\}",
            r"\\usepackage{fancyvrb,float}\n"
            r"\\providecommand{\\listingscaption}{Listing}\n"
            r"\\makeatletter\\@ifundefined{listing}{\\newfloat{listing}{htbp}{lol}}{}\\makeatother\n"
            r"\\providecommand{\\usemintedstyle}[1]{}\\providecommand{\\setminted}[2][]{}\n"
            r"\\providecommand{\\mintinline}[3][]{\\texttt{#3}}\n"
            r"\\providecommand{\\inputminted}[3][]{\\VerbatimInput{#3}}\n"
            r"\\newenvironment{minted}[2][]{\\VerbatimEnvironment\\begin{Verbatim}}{\\end{Verbatim}}",
            pre,
        )
    # Restore legacy \@afterenddocumenthook removed in modern LaTeX2e kernel (used by 2018 quantumarticle.cls).
    pre += "\n\\makeatletter\\providecommand{\\@afterenddocumenthook}{}\\makeatother\n"

    if use_fontspec_bbm and (r"\mathbbm" in pre or r"\mathbbm" in body):
        # Strip standalone \usepackage{bbm} so Metafont bbm10 is never loaded inside no-fork sandboxes.
        pre = re.sub(r"\\usepackage(?:\[[^\]]*\])?\{\s*bbm\s*\}", "", pre)
        if not re.search(r"\\usepackage(?:\[[^\]]*\])?\{(?:fontspec|xeCJK|luatexja-fontspec)\}", pre):
            pre += "\n\\PassOptionsToPackage{no-math}{fontspec}\n\\usepackage{fontspec}\n"
        pre += "\n" + r"\newfontface\omniBbmFont{latinmodern-math.otf}" + "\n"

        def _map_bbm(m: re.Match[str]) -> str:
            arg = (m[1] or m[2] or "").strip()
            table = {
                "1": "𝟙",
                "0": "𝟘",
                "2": "𝟚",
                "C": "ℂ",
                "H": "ℍ",
                "N": "ℕ",
                "P": "ℙ",
                "Q": "ℚ",
                "R": "ℝ",
                "Z": "ℤ",
            }
            if len(arg) == 1:
                if arg in table:
                    ch = table[arg]
                elif "A" <= arg <= "Z":
                    ch = chr(0x1D538 + ord(arg) - ord("A"))
                elif "a" <= arg <= "z":
                    ch = chr(0x1D552 + ord(arg) - ord("a"))
                else:
                    return m[0]
                return rf"\mathord{{\text{{\omniBbmFont {ch}}}}}"
            return m[0]

        pre = re.sub(r"\\mathbbm\s*(?:\{([A-Za-z0-9])\}|([012]))", _map_bbm, pre)
        body = re.sub(r"\\mathbbm\s*(?:\{([A-Za-z0-9])\}|([012]))", _map_bbm, body)
    return pre, body


def xelatex_compat(tex, assets):
    """Adapt known pdfTeX-only and legacy TeX Live constructs on the generated project, after slot matching."""
    start = _BEGIN.search(tex).start()
    pre, body = tex[:start], tex[start:]

    # Legacy LaTeX 2.09 revtex / AASTeX v5.2 classes removed from modern TeX Live.
    asset_basenames = {name.split("/")[-1].lower() for name in assets}
    if "revtex.cls" not in asset_basenames and "revtex.sty" not in asset_basenames:
        pre = re.sub(
            r"\\documentstyle\s*(?:\[([^\]]*)\])?\s*\{revtex\}",
            lambda m: (
                "\\documentclass[aps"
                + (",twocolumn" if m[1] and "multicol" in m[1] else "")
                + "]{revtex4}\n\\usepackage{epsfig}\n"
                r"\providecommand{\draft}{}\providecommand{\widetext}{}\providecommand{\narrowtext}{}"
                "\n\\let\\omniOrigMulticols\\relax"
                "\n\\newenvironment{multicols}[1]{}{}"
                "\n\\newenvironment{references}{\\begin{thebibliography}{99}}{\\end{thebibliography}}"
            ),
            pre,
            count=1,
        )
    if "aastex.cls" not in asset_basenames and re.search(r"\\documentclass\s*(?:\[[^\]]*\])?\s*\{aastex\}", pre):
        pre = re.sub(
            r"\\documentclass\s*(?:\[[^\]]*\])?\s*\{aastex\}",
            r"\\documentclass{emulateapj}\n\\let\\bm\\undefined",
            pre,
            count=1,
        )

    pre = re.sub(
        r"(?m)^[ \t]*\\pdf(?:output|minorversion|optionpdfminorversion|compresslevel|objcompresslevel|gentounicode|inclusioncopyfonts|suppresswarningpagegroup|decimaldigits|pkresolution)\s*=?\s*\d+\s*$",
        "",
        pre,
    )
    pre = re.sub(r"\\input\s*(?:\{glyphtounicode(?:\.tex)?\}|glyphtounicode(?:\.tex)?\b)", "", pre)
    # Remove 8-bit inputenc under UTF-8 XeLaTeX.
    pre = re.sub(
        r"\\usepackage\s*\[(?:latin[0-9]|cp125[0-8]|ansinew|applemac|utf8x?|ascii)\]\s*\{inputenc\}",
        "",
        pre,
        flags=re.I,
    )
    pre = re.sub(r"(\\usepackage\s*\[[^]]*?)\bpdftex(?:\s*=\s*true)?\s*,\s*", r"\1", pre)
    pre = re.sub(r"(\\usepackage\s*\[[^]]*?),\s*pdftex(?:\s*=\s*true)?\b", r"\1", pre)
    pre = re.sub(
        r"(\\usepackage\s*)\[\s*pdftex(?:\s*=\s*true)?\s*\]",
        r"\1",
        pre,
    )
    # Modern expl3 defines \fpeval in the kernel; \cs_new_eq:NN fails if already defined.
    pre = pre.replace(r"\cs_new_eq:NN \fpeval", r"\cs_set_eq:NN \fpeval")
    # Modern caption.sty throws an explicit error if legacy topcapt.sty is loaded alongside it.
    pre = re.sub(
        r"\\(?:usepackage|RequirePackage)(?:\[[^\]]*\])?\{topcapt\}",
        r"\\providecommand{\\topcaption}{\\caption}",
        pre,
    )
    # Legacy hyperref + algorithm interactions sometimes define \theHalgorithm before \newcommand{\theHalgorithm}.
    pre = re.sub(
        r"\\newcommand\*?\s*\{\\theHalgorithm\}",
        r"\\providecommand{\\theHalgorithm}{}\\renewcommand{\\theHalgorithm}",
        pre,
    )
    # siunitx v3 removed v2 options such as obeyall and group-four-digits unless [=v2] rollback is requested.
    if re.search(r"\b(?:obeyall|detect-all|group-four-digits| round-integer-to-decimal)\b", pre + body):
        pre = re.sub(
            r"(\\usepackage(?:\[[^\]]*\])?\{siunitx\})(?!\s*\[=v2\])",
            r"\1[=v2]",
            pre,
        )
    # slashbox.sty was removed from TeX Live due to licensing; diagbox is its drop-in replacement.
    if "slashbox.sty" not in asset_basenames and re.search(r"\\usepackage(?:\[[^\]]*\])?\{slashbox\}", pre):
        pre = re.sub(
            r"\\usepackage(?:\[[^\]]*\])?\{slashbox\}",
            r"\\usepackage{diagbox}\\providecommand{\\backslashbox}[2][]{\\diagbox{#1}{#2}}\\providecommand{\\slashbox}[2][]{\\diagbox{#1}{#2}}",
            pre,
        )
    pre, body = _prepare_minted_and_bbm(pre, body, assets)
    # Protect xeCJK and begindocument hooks when an author redefines \( and \) in the preamble.
    if re.search(r"\\def\s*\\\(|\\renewcommand\*?\s*\{\\\(\}", pre) and r"\usepackage{xeCJK}" in pre:
        doc_m = re.search(r"\\document(?:class|style)\b(?:\s*\[[^\]]*\])?\s*\{[^{}]+\}", pre)
        if doc_m:
            pre = (
                pre[: doc_m.end()]
                + "\n\\let\\omniStdLP\\(\\let\\omniStdRP\\)\n"
                + pre[doc_m.end() :]
            )
            pre = pre.replace(
                r"\usepackage{xeCJK}",
                r"\let\omniUsrLP\(\let\omniUsrRP\)\let\(\omniStdLP\let\)\omniStdRP"
                "\n\\usepackage{xeCJK}\n"
                r"\providecommand{\AddToHook}[2]{\AtBeginDocument{#2}}"
                "\n"
                r"\AddToHook{begindocument/end}{\let\(\omniUsrLP\let\)\omniUsrRP}",
                1,
            )

    # Ensure EPS-only graphics extension declarations also accept converted PDFs.
    pre = re.sub(
        r"\\DeclareGraphicsExtensions\s*\{([^{}]*)\}",
        lambda m: m[0] if ".pdf" in m[1].lower() else r"\DeclareGraphicsExtensions{.pdf," + m[1] + "}",
        pre,
    )
    if r"\includegraphics" in body and not re.search(r"\\(?:usepackage|RequirePackage)(?:\[[^\]]*\])?\{[^{}]*\b(?:graphicx|graphics|epsfig)\b", pre):
        pre += "\n\\usepackage{graphicx}\n"
    # breakurl installs PostScript shipout hooks. XeTeX's hyperref can break URLs itself.
    pre = re.sub(
        r"\\usepackage(?:\[[^\]]*\])?\{breakurl\}",
        lambda _: r"\AtBeginDocument{\providecommand{\burl}{\url}}",
        pre,
    )
    needs_pdf_counts = bool(
        re.search(
            r"\\pdf(?:output|compresslevel|objcompresslevel|minorversion|optionpdfminorversion|gentounicode|inclusioncopyfonts|suppresswarningpagegroup|decimaldigits|pkresolution)\b",
            pre + body,
        )
    )
    for name, data in list(assets.items()):
        low_base = name.split("/")[-1].lower()
        if low_base == "preprintcover.sty" and r"\usepackage{graphicx}" in pre:
            # Old CERN covers call RequirePackage from inside a grouped header.
            data = re.sub(
                rb"(\\newcommand\{\\PreprintCoverHeader\}\{%?\s*)\\RequirePackage\{graphicx\}",
                rb"\1",
                data,
            )
        if low_base.endswith((".cls", ".sty")):
            if re.search(rb"\\pdf(?:output|compresslevel|objcompresslevel|minorversion|gentounicode|inclusioncopyfonts)\b", data):
                needs_pdf_counts = True
            data = re.sub(
                rb"\\(?:usepackage|RequirePackage)(?:\[[^\]]*\])?\{topcapt\}",
                rb"\\providecommand{\\topcaption}{\\caption}",
                data,
            )
            data = re.sub(
                rb"\\newcommand\*?\s*\{\\theHalgorithm\}",
                rb"\\providecommand{\\theHalgorithm}{}\\renewcommand{\\theHalgorithm}",
                data,
            )
            data = data.replace(rb"\cs_new_eq:NN \fpeval", rb"\cs_set_eq:NN \fpeval")
            # ACL 2017-2020 hyperref citation box-split patch aborts under modern hyperref/XeTeX via \errmessage.
            data = data.replace(
                rb"\errmessage{\noexpand patch failed}",
                rb"\typeout{omni: hyperref patch skipped}",
            )
            data = re.sub(
                rb"([+-]?(?:\d+(?:\.\d*)?|\.\d+))px\b",
                rb"\1bp",
                data,
            )
        if low_base.endswith(".cls"):
            data = re.sub(
                rb"(\\RequirePackage\{hyperxmp\})(\s*(?:\\let[^\n]+\n\s*){0,3})(\\RequirePackage(?:\[[^\]]*\])?\{hyperref\})",
                rb"\2\3\n\1",
                data,
            )
        assets[name] = data
    if needs_pdf_counts:
        # Note: \newcount is \outer in TeX so it cannot be wrapped inside a macro body; invoke via \csname.
        counters = (
            "pdfoutput",
            "pdfcompresslevel",
            "pdfobjcompresslevel",
            "pdfminorversion",
            "pdfoptionpdfminorversion",
            "pdfgentounicode",
            "pdfinclusioncopyfonts",
            "pdfsuppresswarningpagegroup",
            "pdfdecimaldigits",
            "pdfpkresolution",
        )
        shim = "".join(
            f"\\expandafter\\ifx\\csname {c}\\endcsname\\relax\\csname newcount\\endcsname\\{c}\\fi\n"
            for c in counters
        )
        pre = shim + pre
    if r"\href" in tex and "hyperref" not in pre:
        pre += "\n\\usepackage{hyperref}\n"
    # pdfTeX defaults to 72 pixels per inch, equivalent to bp in XeTeX (avoid touching verbatim blocks).
    pre = re.sub(r"([+-]?(?:\d+(?:\.\d*)?|\.\d+))px\b", r"\1bp", pre)
    body = re.sub(
        r"(\\includegraphics\*?\[)([^\]]+)(\])",
        lambda m: m[1] + re.sub(r"([+-]?(?:\d+(?:\.\d*)?|\.\d+))px\b", r"\1bp", m[2]) + m[3],
        body,
    )
    body = re.sub(
        r"(\\(?:newcommand|renewcommand|def)\b[^\n]*?)([+-]?(?:\d+(?:\.\d*)?|\.\d+))px\b",
        lambda m: re.sub(r"([+-]?(?:\d+(?:\.\d*)?|\.\d+))px\b", r"\1bp", m[0]),
        body,
    )
    # Strip invalid 'c' float placement specifier (e.g. \begin{figure*}[!ct]) rejected under -halt-on-error.
    body = re.sub(
        r"(\\begin\{(?:figure|table)\*?\}\s*\[[!htbpH]*?)c([!htbpH]*\])",
        lambda m: (m[1] + m[2]) if (len(m[1].split("[")[-1]) + len(m[2]) > 1) else (m[1] + "t" + m[2]),
        body,
    )
    body = re.sub(
        r"(\\(?:vspace|hspace|setlength\{[^{}]*\}|addtolength\{[^{}]*\}|rule(?:\[[^\]]*\])?)\s*\{?\s*[+-]?(?:\d+(?:\.\d*)?|\.\d+))px\b",
        r"\1bp",
        body,
    )
    body = re.sub(r"([_^])(\\text(?:rm|bf|it|sf|tt)?\{[^{}]*\})", r"\1{\2}", body)
    return pre + body


def lualatex_compat(tex: str, assets: dict[str, bytes]) -> str:
    """Adapt pdfTeX-oriented templates for LuaLaTeX via luatex85 while preserving native pdfTeX primitives."""
    start = _BEGIN.search(tex).start()
    pre, body = tex[:start], tex[start:]
    asset_basenames = {name.split("/")[-1].lower() for name in assets}
    if "aastex.cls" not in asset_basenames and re.search(r"\\documentclass\s*(?:\[[^\]]*\])?\s*\{aastex\}", pre):
        pre = re.sub(
            r"\\documentclass\s*(?:\[[^\]]*\])?\s*\{aastex\}",
            r"\\documentclass{emulateapj}\n\\let\\bm\\undefined",
            pre,
            count=1,
        )
    # Load luatex85 before \documentclass so \pdfoutput, \pdfcompresslevel, \pdfpagewidth, etc. work natively.
    pre = "\\IfFileExists{luatex85.sty}{\\RequirePackage{luatex85}}{}\n" + pre
    pre = re.sub(r"\\input\s*(?:\{glyphtounicode(?:\.tex)?\}|glyphtounicode(?:\.tex)?\b)", "", pre)
    pre = re.sub(
        r"\\usepackage\s*\[(?:latin[0-9]|cp125[0-8]|ansinew|applemac|utf8x?|ascii)\]\s*\{inputenc\}",
        "",
        pre,
        flags=re.I,
    )
    pre = re.sub(r"\\usepackage(?:\[[^\]]*\])?\{CJKutf8\}", "", pre)
    pre = pre.replace(r"\cs_new_eq:NN \fpeval", r"\cs_set_eq:NN \fpeval")
    pre = re.sub(
        r"\\(?:usepackage|RequirePackage)(?:\[[^\]]*\])?\{topcapt\}",
        r"\\providecommand{\\topcaption}{\\caption}",
        pre,
    )
    pre = re.sub(
        r"\\newcommand\*?\s*\{\\theHalgorithm\}",
        r"\\providecommand{\\theHalgorithm}{}\\renewcommand{\\theHalgorithm}",
        pre,
    )
    if re.search(r"\b(?:obeyall|detect-all|group-four-digits|round-integer-to-decimal)\b", pre + body):
        pre = re.sub(
            r"(\\usepackage(?:\[[^\]]*\])?\{siunitx\})(?!\s*\[=v2\])",
            r"\1[=v2]",
            pre,
        )
    if "slashbox.sty" not in asset_basenames and re.search(r"\\usepackage(?:\[[^\]]*\])?\{slashbox\}", pre):
        pre = re.sub(
            r"\\usepackage(?:\[[^\]]*\])?\{slashbox\}",
            r"\\usepackage{diagbox}\\providecommand{\\backslashbox}[2][]{\\diagbox{#1}{#2}}\\providecommand{\\slashbox}[2][]{\\diagbox{#1}{#2}}",
            pre,
        )
    pre, body = _prepare_minted_and_bbm(pre, body, assets)
    pre = re.sub(
        r"\\DeclareGraphicsExtensions\s*\{([^{}]*)\}",
        lambda m: m[0] if ".pdf" in m[1].lower() else r"\DeclareGraphicsExtensions{.pdf," + m[1] + "}",
        pre,
    )
    if r"\includegraphics" in body and not re.search(
        r"\\(?:usepackage|RequirePackage)(?:\[[^\]]*\])?\{[^{}]*\b(?:graphicx|graphics|epsfig)\b", pre
    ):
        pre += "\n\\usepackage{graphicx}\n"
    pre = re.sub(
        r"\\usepackage(?:\[[^\]]*\])?\{breakurl\}",
        lambda _: r"\AtBeginDocument{\providecommand{\burl}{\url}}",
        pre,
    )
    if r"\href" in tex and "hyperref" not in pre:
        pre += "\n\\usepackage{hyperref}\n"
    for name, data in list(assets.items()):
        low_base = name.split("/")[-1].lower()
        if low_base == "preprintcover.sty" and r"\usepackage{graphicx}" in pre:
            data = re.sub(
                rb"(\\newcommand\{\\PreprintCoverHeader\}\{%?\s*)\\RequirePackage\{graphicx\}",
                rb"\1",
                data,
            )
        if low_base.endswith((".cls", ".sty")):
            data = re.sub(
                rb"\\(?:usepackage|RequirePackage)(?:\[[^\]]*\])?\{topcapt\}",
                rb"\\providecommand{\\topcaption}{\\caption}",
                data,
            )
            data = re.sub(
                rb"\\newcommand\*?\s*\{\\theHalgorithm\}",
                rb"\\providecommand{\\theHalgorithm}{}\\renewcommand{\\theHalgorithm}",
                data,
            )
            data = data.replace(rb"\cs_new_eq:NN \fpeval", rb"\cs_set_eq:NN \fpeval")
            data = data.replace(
                rb"\errmessage{\noexpand patch failed}",
                rb"\typeout{omni: hyperref patch skipped}",
            )
        if low_base.endswith(".cls"):
            data = re.sub(
                rb"(\\RequirePackage\{hyperxmp\})(\s*(?:\\let[^\n]+\n\s*){0,3})(\\RequirePackage(?:\[[^\]]*\])?\{hyperref\})",
                rb"\2\3\n\1",
                data,
            )
        assets[name] = data
    body = re.sub(
        r"(\\begin\{(?:figure|table)\*?\}\s*\[[!htbpH]*?)c([!htbpH]*\])",
        lambda m: (m[1] + m[2]) if (len(m[1].split("[")[-1]) + len(m[2]) > 1) else (m[1] + "t" + m[2]),
        body,
    )
    body = re.sub(r"([_^])(\\text(?:rm|bf|it|sf|tt)?\{[^{}]*\})", r"\1{\2}", body)
    return pre + body


_CJK_FONT_CASCADE = r"""
\PassOptionsToPackage{no-math}{fontspec}
\usepackage{xeCJK}
\xeCJKsetup{AutoFakeBold=2.2,AutoFakeSlant=0.18}
"""
_LUA_CJK_FONT_CASCADE = r"""
\PassOptionsToPackage{no-math}{fontspec}
\usepackage{luatexja-fontspec}
"""
_FONT_HASHES = {
    "kai": ("Kai", "2d73eea94ad808999d90c0000c239a84a33b09d4bc6ab6c5b8bbf1eda8a7fc8b"),
    "zen": ("Zen", "4c051a78a21c4e8e9dccf1c754776d33f356b8cc6ef95d9b64761b9bae814b84"),
    "korean": ("Korean", "11f8d5de6f1b79195efba3828aaa2ec95c1178f5ae976fb23c8d53250a9938f3"),
    "sans": ("Sans", "d24f20e668efe40b0e386d635df50b453a2fbea38b17012d74597bd95f49c4e2"),
    "serif": ("Serif", "9a5deead7abdb06c34daabf70f1471fbe4bc1b2374b223a5d914fae1061dd370"),
}


_ORIG_LZMA_OPEN = lzma.open
_FONT_BYTES_CACHE: dict[tuple[str, str, int, int, int, int], tuple[bytes, bytes]] = {}


def _load_bundled_font(family: str) -> tuple[str, bytes, bytes]:
    face, digest = _FONT_HASHES[family]
    directory = Path(__file__).parent
    name = f"OmniPaper{face}SC.ttf" if family in ("sans", "serif") else face + ".ttf"
    table = directory.parent / "utils" / f"omni_font_{family}.py"
    use_table = family not in ("sans", "serif") and table.is_file()
    if family not in ("sans", "serif"):
        directory = directory.parent / "omni_fonts"
    xz_path = directory / f"{face}.ttf.xz"
    ofl_path = directory / f"{face}-OFL.txt"
    cache_key = None
    if lzma.open is _ORIG_LZMA_OPEN:
        try:
            if use_table:
                tbl_st = table.stat()
                cache_key = (family, "table", tbl_st.st_mtime_ns, tbl_st.st_size, 0, 0)
            else:
                xz_st = xz_path.stat()
                ofl_st = ofl_path.stat()
                cache_key = (
                    family,
                    "files",
                    xz_st.st_mtime_ns,
                    xz_st.st_size,
                    ofl_st.st_mtime_ns,
                    ofl_st.st_size,
                )
        except OSError as exc:
            raise RuntimeError("native_font_missing") from exc
        cached = _FONT_BYTES_CACHE.get(cache_key)
        if cached is not None:
            return name, cached[0], cached[1]
    try:
        if use_table:
            # Released updaters only accept new files in utils. Read as data, never import.
            raw, license_text = json.loads(table.read_text("utf-8").removeprefix("FONT = "))
            source: Path | io.BytesIO = io.BytesIO(base64.b64decode(raw, validate=True))
            notice = license_text.encode()
        else:
            source = xz_path
            notice = ofl_path.read_bytes()
        with lzma.open(source) as stream:
            data = stream.read(32 * 1024**2)
    except (OSError, EOFError, ValueError, TypeError, lzma.LZMAError) as exc:
        raise RuntimeError("native_font_missing") from exc
    if hashlib.sha256(data).hexdigest() != digest or b"SIL OPEN FONT LICENSE" not in notice.upper():
        raise RuntimeError("native_font_missing")
    if cache_key is not None:
        _FONT_BYTES_CACHE[cache_key] = (data, notice)
    return name, data, notice


def _font_setup(root, assets, engine, family):
    """Only project-owned filenames can reach TeX. Include the license in source exports."""
    if not isinstance(family, str) or family not in _FONT_HASHES:
        raise SourceError("paper_invalid")
    name, data, notice = _load_bundled_font(family)
    for filename, contents in ((name, data), (name + "-OFL.txt", notice)):
        path = posixpath.join(posixpath.dirname(root), filename)
        if any(k.casefold() == path.casefold() for k in assets):
            raise SourceError("paper_invalid")
        assets[path] = contents
    lua = engine == "lualatex"
    config = _LUA_CJK_FONT_CASCADE if lua else _CJK_FONT_CASCADE
    if family == "korean" and not lua:
        config += r"\xeCJKsetup{CJKspace=true}" + "\n"
    for family_name in ("main", "sans", "mono"):
        cmd = f"set{family_name}jfont" if lua else f"setCJK{family_name}font"
        config += rf"\{cmd}[Path=./]{{{name}}}" + "\n"
    return config


_SINGLE_ONLY = re.compile(
    r"\\(?:caption\w*|subcaption\w*|includegraphics|includepdf|subfloat|"
    r"[\w@]*title|thanks|footnotemark|marginpar|index|glossary|"
    r"begin|end|input|include|write|refstepcounter|stepcounter|def|newcommand)\b"
)


def _original_paragraph(raw):
    """Copy prose only. Keep the actual note, anchors and floats in the translation."""
    raw = raw.strip()
    while match := _FOOTNOTE_CMD.search(raw):
        group = balanced_group(raw, match.end(), len(raw))
        if not group:
            return ""
        raw = raw[:match.start()] + raw[group[1] + 1:]
    if _SINGLE_ONLY.search(raw):
        return ""
    # A TeX group spanning multiple ranges must not be opened or closed twice.
    depth = 0
    for token in re.finditer(r"\\.|[{}]", raw):
        if token[0] == "{":
            depth += 1
        elif token[0] == "}":
            depth -= 1
            if depth < 0:
                return ""
    if depth:
        return ""
    return raw.strip()


def _render_paragraphs(tex, changes, ranges):
    # Only body ranges are recorded. Headings, captions, table cells and math
    # environments still get their usual single replacement.
    inserts, cursor = [], 0
    for start, end, rep in changes:
        while cursor < len(ranges) and ranges[cursor][1] <= start:
            cursor += 1
        if cursor < len(ranges):
            lo, hi = ranges[cursor]
            if lo <= start and end <= hi and rep.strip() and rep.strip() != tex[start:end].strip():
                cursor += 1
                raw = tex[lo:hi]
                first = lo + len(raw) - len(raw.lstrip())
                original = _original_paragraph(raw)
                if original:
                    inserts.append((first, first, original + "\\par\\nobreak\\noindent{}"))
    parts, pos = [], 0
    for start, end, rep in sorted(changes + inserts) if inserts else changes:
        parts.extend((tex[pos:start], rep))
        pos = end
    return "".join(parts) + tex[pos:]


def _icml_running_title(tex, assets):
    """Use ICML's public short-title hook for translated titles only."""
    start = _BEGIN.search(tex).start()
    package = re.search(r"\\usepackage(?:\[[^\]]*\])?\{(icml\d{4})\}", tex[:start])
    if not package or re.search(r"\\icmltitlerunning\b", tex):
        return tex
    # Older ICML styles infer a line wrap from Latin font height alone.
    # Only adapt styles that actually have that test.
    style = next((v for k, v in assets.items() if k.split("/")[-1] == package[1] + ".sty"), b"")
    if not re.search(rb"\\ifdim\s*\\ht\s*\\titrun\s*>\s*6\.25pt", style):
        return tex
    title = re.search(r"\\icmltitle" + _ARG_V4, tex[start:])
    if not title or not re.search(r"[\u3400-\u9fff]", title[1]):
        return tex
    text = title[1].strip()
    # Prefer a short model / project name before the subtitle.
    short = re.match(r"([A-Za-z][A-Za-z0-9.+ -]{0,30})[：:]", text)
    if short:
        running = short[1].strip()
    else:
        # Don't replay arbitrary title macros or cut through their arguments.
        if re.search(r"[\\{}$#%&^_~]", text):
            return tex
        running = r"\fontsize{7}{8}\selectfont " + (text if len(text) <= 42 else text[:41] + "…")
    return tex[:start] + r"\icmltitlerunning{" + running + "}\n" + tex[start:]


def project(paper, completed, lang, *, require_complete=False, preflight=False, engine="xelatex", font="serif", bilingual=False):
    if engine not in ("xelatex", "lualatex"):
        raise ValueError("engine")
    assets = {}
    root = []
    tex = expand(tex_files(paper.archive, assets=assets), root_out=root, native=True, main=paper.main)
    if engine == "lualatex":
        _check_luatex_safe(tex, assets)
    changes, done = [], 0
    ranges = []
    for start, end, pair, bracket_safe in _plan_slots(tex, slot_version=paper.slot_version, paragraphs_out=ranges if bilingual else None):
        if done == len(completed):
            if require_complete:
                raise SourceError("paper_invalid")
            break
        if isinstance(completed[done], NativeReply) and completed[done].preserve:
            if pair != completed[done].pair:
                raise SourceError("paper_invalid")
            done += 1
            continue
        rep = _replacement(pair, completed[done], bracket_safe=bracket_safe)
        if rep and rep[0].isalpha() and re.search(r"\\[A-Za-z@]+$", tex[:start]):
            rep = " " + rep
        if rep.rstrip().endswith(r"\\") and tex[end:].lstrip().startswith("}"):
            rep = re.sub(r"\s*\\\\(?:\[[^\]]*\])?\s*$", "", rep)
        changes.append((start, end, rep))
        done += 1
    if done != len(completed) or (not done and not preflight):
        raise SourceError("paper_invalid")
    tex = _render_paragraphs(tex, changes, ranges)
    lang_low = lang.lower().replace("_", "-")
    if lang_low.startswith("zh") or lang_low in ("ja", "ko"):
        # Keep the paper's class and text fonts. Only configure the new script.
        pos = _BEGIN.search(tex).start()
        pre = tex[:pos]
        if not re.search(r"\\(?:documentclass|usepackage)(?:\[.*?\])?\{(?:ctex\w*|xeCJK|luatexja(?:-fontspec)?)\}", pre):
            # Keep legacy OT1 math codes for bold Greek with the times package.
            if r"\usepackage{times}" in pre and "\\mathbf{\\" in tex and "{fontspec}" not in pre:
                pre += "\n" + r"\usepackage[no-math]{fontspec}" + "\n"
            trad = lang_low in ("zh-tw", "zh-hk", "zh-hant")
            fig_lbl = "圖" if trad else "图"
            ref_lbl = "參考文獻" if trad else "参考文献"
            abstract_lbl, table_lbl = "摘要", "表"
            if lang_low == "ja":
                font, abstract_lbl, fig_lbl, ref_lbl = "zen", "要旨", "図", "参考文献"
            elif lang_low == "ko":
                font, abstract_lbl, fig_lbl, table_lbl, ref_lbl = "korean", "초록", "그림", "표", "참고문헌"
            cascade = _font_setup(root[0], assets, engine, font)
            cjk_block = (
                cascade
                + f"""
\\providecommand{{\\abstractname}}{{}}
\\renewcommand{{\\abstractname}}{{{abstract_lbl}}}
\\providecommand{{\\figurename}}{{}}
\\renewcommand{{\\figurename}}{{{fig_lbl}}}
\\providecommand{{\\tablename}}{{}}
\\renewcommand{{\\tablename}}{{{table_lbl}}}
\\providecommand{{\\refname}}{{}}
\\renewcommand{{\\refname}}{{{ref_lbl}}}
"""
            )
            if preflight:
                cjk_block = cascade  # Keep source captions on the original side of Dual.
            # Insert CJK package loading at brace-depth 0 (avoiding stray unclosed '{' at end of preamble).
            depth = 0
            unclosed_at: list[int] = []
            idx = 0
            while idx < len(pre):
                ch = pre[idx]
                if ch == "\\":
                    idx += 2
                    continue
                if ch == "%":
                    nl = pre.find("\n", idx)
                    if nl < 0:
                        break
                    idx = nl + 1
                    continue
                if ch == "{":
                    unclosed_at.append(idx)
                    depth += 1
                elif ch == "}" and unclosed_at:
                    unclosed_at.pop()
                    depth -= 1
                idx += 1
            if unclosed_at:
                cut = unclosed_at[0]
                pre = pre[:cut] + "\n" + cjk_block + "\n" + pre[cut:]
            else:
                pre += cjk_block
        tex = _icml_running_title(pre + tex[pos:], assets)
    compat_fn = lualatex_compat if engine == "lualatex" else xelatex_compat
    assets[root[0]] = compat_fn(tex, assets).encode("utf-8")
    return root[0], assets


def project_zip(files):
    stream = io.BytesIO()
    with zipfile.ZipFile(stream, "w", zipfile.ZIP_DEFLATED, compresslevel=2) as z:
        for name, data in files.items():
            z.writestr(name, data)
    return stream.getvalue()


# Checksum-verified TeX Live CTAN packages for automatic user-space preparation
# across macOS, Linux, and Windows (BasicTeX, TinyTeX, minimal TeX Live, MiKTeX).
_CTAN_ARCHIVES: dict[str, str] = {
    "xfrac": "2c2604ff5b5a805ee06edb35b997f008855d0b92bba91289dd4356784672c030cc5dfb776edcd5cadb2d072d180b78808868b10f8732c7195d5c027e8f2c2b53",
    "hypcap": "e34f3031f763e3c663ccd1c80248c9967c3157e26450575d47ce3d0f2d193560",
    "xecjk": "6ed55f4d3af8948cf1097b75c417d65696a345b910686de08f53e86341565df3",
    "ctex": "e03d5db8970b259af745b6e40d03b98179abde30452beb11fcdd1969376d32f5",
    "multirow": "84b85d559d1a08c48d3250643f80f1685138334d8c267a9e952f3cab1c840ec2",
    "units": "7c85ab52a6853a5de26be145f722d7f1f89cb29058f448e9484c3905e877745e",
    "import": "65ea77d67a402d15f6884b63d731899d9c0539bfcd688644355397428496145d",
    "subfiles": "1f32c48d401242393e726621ed6681b0f055b346f4cd0cb3f9c3059f7f59d734",
    "trimspaces": "999b334584d7a6114a9fba35fc8151b8874582bbb4cfb806c9027128ad7d7236187fc6da30cf9576e07f5bb33bacac12aebead1dc39482f1a9142fa71d4a7aa8",
    "environ": "3205affa1fa7c1295488fbd81ced85dfda5f8d0e06566111a7c1001493b8e3ecf68c8ae7a98fcdb4b634af4444a220505751e21c6c595efa972e322158d8ffdd",
    "floatrow": "8dc3e59c2cfd6bf9b94ddc3ad43b694cbdaf0e170fecd681eb38e75230011637ba2712a2afa1e05a95d9abdbd15959c5c55dbf7261cb56e358ac3aa085dd9d40",
    "algorithms": "6cd2773ffc1c5feaf2574653ec2c8a674eb1783c34b54a49469eecfaf0d10f3da000a555a382601ae32561233ca7f5011c0d42bd028d33fd437d547c3cf10501",
    "algorithmicx": "f3f66dcbc7d8e361cb1c1fc6dff51c1174e6dc369323915b62bdff75f73264737aed5374f90abb149973d67b8c6fb21c07ce39ec9e5c9e60e0001035098d3d8e",
    "xstring": "213f663184838c2113939b8c3bfbeb344ed37db5dd040e0f21834675136310ed7256cc50f827f29695feb758031b9c6f859e1696c15ac57a6d3e157b7c894dc5",
    "preprint": "2d849c4395ba97b9b86db4d9b586c665ba94d7a8e3dc4e120e4eb95e142f67d1",
    "elsarticle": "5c72d0378ef50fbb651b68f5eabee926f73b9ad7ab2a60edb1c2462c7ddbe74bcaa421314b84ead64988a45da0c4d006f4411bb25913a883d4f91961eea1fe2e",
    "ieeetran": "7712cc4a26fe8b018002d3dae381c05220eeb9fb655839188c6d940cb65ff8a489aac67ba411fdd219037465f2ee7f8e2296902cc8f3ecb47e84445dfce87b4f",
    "blindtext": "a661332e727d24e89fd27780cebc5362fa49ca13441bdeba53beec0d3e2374eabdfaaf4cc9f5ff0464476196bd20f11ea8bd01ae87d311e1c2cc34e68b3a5ec0",
    "cleveref": "bd41ee9c370a3b2b7211397067970b0826571ef8c662526173f60b5f40c78ab10e771304e50d4e0d4c32413bbb229ba34cad49a04f601faf59af9d44edd8e17e",
    "enumitem": "6bbdd89a92a18e8b59c9a9f1a2da203da7c34a73fefd4974a5b4dcd8c9ab457c20e8555a2f6c01eb55ef722ae8ee4a943dbca41b905d83c8eceba2b87917baa0",
    "wrapfig": "ffa00259e8829c70cd76278c74c52807f174324e291ccdaa9e895b65d6fbeb77533bf85d5c0925ee224ffb6d0248e20f286fba9a3e8bbafdf24e7b93be332f2a",
    "subfigure": "be272480ef4d4f2f52cbdc0073eeef89aee817d7302ca34c7cf667b62d5e0ae000c61b3aa34ccd6cf16ef772bed87326bd6056b1b536de222e8d148ce33f3a55",
    "todonotes": "0cec94e9cffe1ee844eb2995c2af8d3555ec8b0841c084b939fd7d9c568b544f55c29316a50d4571c41206a4aba7209ea0d0921dd2e733f08d66e446b47ae979",
    "helvetic": "931f91344575e545590c1ab037c094ae1bb3cad8b81d8dcdf28fce87b237c1013d20e841cc1fd334c488ad0c6a08b82c7fdaa14ec162f55c31df780c7a3bb849",
    "times": "74488187fdda4db0343f11f225ca97ba27d9e612a6670673f907d8859fd9b22d6fd99edff0e91ee612ad1d879ada94d8f34ea9c8197e58d6e6e988b67ae42931",
    "courier": "ee1362c4cfc812f733caa3e110703da940b2baeaa64e9d55592d281b1d45c028f16dbd34d763eb34c3cc5c0468db80ae32ce0c70fe129f06bdc0f2c6e00c2586",
    "tabulary": "24077c90c9d39395b6ec73ba1972eea2dd21f26f23c3d312c65ff6b9cdc8af88ceebf7dc77003ebf76f2fb00e41ef53f390c4e5d93bb63282a006e4a631ec568",
    "comment": "63eea2876f5e72d34279a9d3e09b8fedf497886425b6cd45520366a6e2d488fda2a058c0aff294ca504dcd1d6b859d15dd16fd300acc25221ea0094f3f5d97a4",
    "totpages": "29a9e235bb8af53e18681cfa82f545f9aeada222af3a2ea292539134851f19f4b0c5df8797df89defd57931444b4a59fd2b4adb62fcaf71b26dbeb82948076ce",
    "hyphenat": "abde4cdf01c9753485d6fdca254885fe0dbd6dc827ed67404f5911ef440eca0c01d9ab299a2f962ccaa6e8f3d7d15be525f4387d7208214a438d377a6d745d9e",
    "wasysym": "d16faae0e804480afb051587d4da04b36a0f68b0d2fc24633f30ebb64db33584d1d49765d5428de4aa37eb8204155d76f6b23bd4baea83969b99f120b7e4d2d8",
    "wasy": "4c747ea3cfab820b803f624a32178a1d09cbb5a3c441ee423abc74caeef9217095491c0c490f11d3a6d6adf052b97492e081b2abedce6cc9c61410a8e878f5b8",
    "tabu": "4e26cb94da26d682b5495eb697beb26ca3ba09dc52951f0ee2eb957dedbfa031640b20b29c2965a61661ad3296894ae8f963470f89c37368915b0bc9363d01be",
    "soul": "0aea0aeba256d2a20a15c84e6e00b52fea973272f3bea0f9ca064d62c538f7306d8940454be80749b8dfec9e730183f39f611d090fcd8439ae3370bb61176c84",
    "breakurl": "5ef3e83e5d4c7665c3521692337cf1367fe108050444b2a8f33551af20932739bb970bfafd4fd28fad10ee6d8d9ea6d2518098510cc7ef837aa59de16a7f74f4",
    "microtype": "ef69aab2e7cca9492a4e245f28428689140a627a44241b6ce0eaa9ba961856c32a81165c10cd6b8c3f7b00a8a173a1b15dc7b04a3f0996ba6c875b0707577c4a",
    "makecell": "4b4a86d0d71d34838f76f35cae3ebdbbd7d1a9604193bd050878bb44b56389ab01a9a3d405592e8aa0b6ffeb39df476c4b50640733d6696cb5ab9d6ce59bedd0",
    "titlesec": "28a8326efdce33ae5f957c19488db30c45d332be0c7f8912a3f98cf7025d5ec04eb52024ae18e825d98af7ddaffe985248f4974a0499e81be505945b262065b0",
    "tikz-qtree": "5b00d147eef48e874d2d5c9b171e93703c728cb56f3882af4e63a41b36ebdadbd5bcae332bcfc8e091b16ee14a3a3e16c594b0f0879bdedeaacde1c1700c542d",
    "tcolorbox": "965cfe29f3e04bbe2aa64123afefc1005d1a030723af248e2cb29f77c39d7dc706db0ce8edd2fcd072e043c28b68a0e1a34dbc4acbdb471bd656a715837c3276",
    "lastpage": "11dabad848e1d7412f475893a0d615c207bb7fa280e09bf9325dd2aa942a5a15a0b19045a0cef9b3ea37e234fb3cf0b585c35f7c775634d143e7aba48cf17ec4",
    "changepage": "3a5c17fafec52d83bacffab94e8589dccc0ece0fbb88aa89a485f8e54967712e",
    "hyperxmp": "b38b9eae169c7e64b7d0a24f2bc932e7cea89d716a0130460dd095bf34116a1068056673993fc0cf901159ff4d6f8b5b68d3390f6ebf7e273bd4f4cf0f20fe3b",
    "varwidth": "48f220230ba90114afc5765154cbfc9c5cdd4dbf75e7240631a2def3e2557914a010c9006a4ca7a25f6d779cafde6670168fc329670ec830a090de9aad268518",
    "bbm-macros": "ffddddbb0913d04ad63411f84c052affdc46751b70f3d0365479e102ad8cd3884b7112799bf7311fce817ca90caad909b8d003e05693098f50d58836c944a305",
    "bbm": "e9397d8e750d506117b05dec412228e685f04c5778a6233774bc519d6d77b74d0306b9c409b13ea76254a026af4f6e6617e4580c7afb302671d4bda516bc5180",
    "ifmtarg": "f83b8fca429c4fae823ba16a9410d81537db1ddd3e5e1ee2ff583048fe9e0e7cf1e069132482ebda86615b565244133409ce864d56473e1fbd052a2e8b98ddd0",
    "xifthen": "35fc4bbef0fd81d1de5fcac7e2b1ad5529f9a047128d37827e7a4a618b78db5650e4cf937ede62b2ba3a62b18dad471f7fbd6fc31a4adf0e4fa5eab04a86a362",
    "xpatch": "05b299a20058aca84f0d953977dd6463a053394d663ed3e71f4bccee3d0ab3e398214856c07b84184a0843f541e92ef8f89e5fdb11249914860bd717ac2c2aee",
    "xurl": "b2e3dc0671924515fe44fc3f5e370e7c6df0485e00578dfe997ed12d916a4541578b015e9dfb5b60d4f2ba17c4216d5a956ba0c9c7edb8bba71969a353c630e0",
    "newtx": "0ad536f62eba6a38da9dad5e9a14dfe931eb5c185ead490e67a959f8720944e36747e145bc30c2cb17f3b69b8bdde4f645e7022b3d76a2cd8bdd3ff1b22b1120",
    "pgfplots": "efb6dd1c6979e69518f0cd0300f43c19af9a1f5105c6e343b7dedc919734b435706fc4f1f6777ba093f96419ea7a2bf08776377d8dc4043801de9a5c0a40db16",
    "kastrup": "d7cbd22ead6633284e9d114d90b2cb47924bfeb10c15eb350e4c2f82b883930c953410362313cdf8ac476a68cfa3a9b020217097909504b97a8ecd7addbc8d97",
    "hypernat": "0a803b9e7d23d364122869a89a6f181132f00b54d39f677a9d9471c336c933ba0e743fa4100636a6d3e929714a8896ce964e7614800c675ab9df7cce7e6d732c",
    "tablefootnote": "0d81a3fbcb4d81c54498f2effa0cb1b939305fb6d6cf043631b1e159b736f1b113871db16e4acd85652d20d06c27602e8724697dbce82d6b483e6d2e7e963d7a",
    "adjustbox": "c8879736812d01363af2b64648b0a6dbcd745abbb5f05d3156bfbfcd5376b057b313df4ef33eea0af66a3a7537918cd384fbf60f5984431633981ec699841994",
    "collectbox": "275cce46e172bfd0084266aaf1b26d41ccde54696b54ddbcaf77b5b3e289ddc4e55cbab46297805562934d21b90c64f988ad1e39a13ee440234c63bf8615b1c9",
    "changes": "2caffe532fcd868359d34fd785a391bdf65fe2414518101b834dc01e22871e26948b53b43bb84ad99b741f87abb3b71f18ae39117f223aab0a4dfcf67ecf8a0a",
    "xkeyval": (  # CTAN package SHA-512 digest
        "e4f77650932e1ce95396fdf884dbda84ce3e95bb494825d231ab9e8441392efe3df5e1f5214e741ebf276619ab700fb313ea7304ab0be93121ec89a11377d8a8"
    ),
    "pdfcol": "dd39b6c4a353726e10741c3adbc5483a32b7d3ab87bf29186893935e977b706d248783f9750a39bb0c547d8c796a1ac37cc77d333beb4bd7694c3a91a05dea89",
    "normalcolor": "30eb1f679130f662be2a42098958da741661e07b184beff4f6e43cbd369357761ed45be7f01e1c420de50a159e128ec72084f80ebcdf8e531454f5c227aec954",
    "ncctools": "f7ec6f6c51d2a4f071b85cf28299a4a11eeabaf225c85cd0144bb0971ec3da44ee9aeac7cdd7501d258b7e8cf25b3e3484cd60dbadf0ff3ee05767c713c12dfa",
    "forloop": "2ad233773a1f694914945dd9dd186d5b0a5058d41bea90154f2db05883503b06e1baffa0eff8a4c67cb4363316c76a7300535054d656231faad82830f0c1c358",
    "inconsolata": "a502ec67e7a1f45a3326cd57d2fef68b642a167810e797c80c4e708bec96f481c80d79a5ab6e767f63abe68c79c267a7dbc78514decb2ed4f9735d47d43065a6",
    "totcount": "7718918e5325ff8b6b5981a57d57a6b51f311aeb0711ad45e190086221c61b5960624ed49a2c6244dc5fbab6eb7f84cf13d4b98a438d99289ecb2b5712ba2d0f",
    "zref": "5b8f54f9cb3d9348cb12364e9c6f2e2a2200d2a738ad1979f589ca1ad158d2f6f28e97bf3203824e04250d725969085157b0b189eb86737f9b35e88b139f72e2",
    "framed": "be2a3ba0a9dc5a6b7aba0c4dfdb2e8e6e767b9d744383a94ebb9e9ed50c2feadf3e958c7a4bcbc20d098426ea50a05b962863ac8b9460bbbb0fa4b9ca62138bc",
    "truncate": "370a5a9f0374a109247c8b091acb32cc4ef7055dfc40a5a74de77424083be6d3c7c8067400dccc8af351963705e985f1fe45e55ea79449a6b4ed356b90380b13",
    "algorithm2e": "61966beea5db042d5527020405dbd71029ca27e23f8aebb0073bdb8721b89042",
    "caption": "ef4ae6ef70f095847d55bc407f8d55517856d33c2bcf2010e79988ac80b11acc",
    "subfig": "cf7b066c5b63056977fa4f0553ad27b623df0f1893f8ae20b9d336d81915f99d",
    "stmaryrd": "3dcd9aeeeb8c502cc0ee908838a5154f0ea03c810cbf5d4e5088c1eee44a4079",
    "doublestroke": "ae9a49b2855d2328659496e58890c60f75cb791fd0326fbc3345f0bc9c1dfc00",
    "jknapltx": "9ff08cdfbe1a0c0132048788716f3236b0de1cc8069a3f436d906085ad4010b6",
    "placeins": "ebb7331c8c769993ff30281b3f4d97267ec7cb2efca0388816ac7f3d929aeaec",
    "sttools": "2878c2ece1272f2e1ead90d337b904079d1db1ed22caea35fbefbf225d82364e",
    "dblfloatfix": "110be7ed18d1270cf2b4f000046683008313c095f7a3d0ecced6ab60b53649e5",
    "threeparttable": "0ffb31dbd52de0f350270fbfb9ff13d4b3a723332e71708e9870328123e906c0",
    "ulem": "32af1894c98d4ad86ce2fd9272e2d95f1879d99838bb0c1df16456a5c299b389",
    "relsize": "eb3b2753e30aac4f233d8cb14ebf15cb027abb4c5ff549f3eda437f2978366a6",
    "arydshln": "21c7ba164dc52ba99b5d4493619fbc6ec58a84cc5c9d2dec050c53fb77ab7031",
    "diagbox": "e5a2f93c8495bbc3abb4879255fdb78562a5cdf905c313189005ddfb794fb86e",
    "pict2e": "4910d0c9aa93fff08abd0e76e3a78f0fcced47f526c50bae63fa34fe41cc0388",
    "csquotes": "0c686d03f9edcc03842e8387d34a7378d4d0a570f75515cc9b45c17c67325210",
    "upquote": "f6b51f32fa865d979b1f78c5aebe1d545a55264cb78e484b59d06cabc6dd32dc",
    "orcidlink": "ad1b324e82599876b50325df97bbcc3ce6a24f989fa95eb4cee17118d8e5df66",
    "acronym": "56bc8e771b48b2f2583b01e3fe73c48e9d11c042ab044c396f7200846d02af13",
    "siunitx": "6c4262d2c3f6c60f125fb7a56a1ad78ed5d2e9d3be7539ff8a97507b7d29172a",
    "listings": "ba1a9cdb71d04dfbacf5ce3db3769d84849956595ab092e5cfd23082787b57c2",
    "emulateapj": "9621f001bc63a3f7be1ef6b7431f5e00c9c4db4c8e7afb2d3704f61d86cde936",
    "revtex4": "9ca842eb75469dfb51bf79780de44b60a0712f43c89216f7745792668bbc630b",
    "revtex4-1": "8d25829f93ce7b762d285692ad4ac15542f7a64c278cc46feebe37226abb3809",
    "revtex": "d25056f590995ebfe95edf1ee16057cbe8e091dec4ce9fb5aa6579c42d4adb8d",
    "aastex": "7312a2c4df784354c8fcafa276efe72be49ce8329c40c074e329a4d0ebad0002",
    "fancyvrb": "36d6d344b1e23ac8f5f673ff44ac341a6ab46fd869ada9d2e888dd6d87d81f7d",
    "newfloat": "a7081874b81036c7d236d3f42cc66a40d42a82c65cb169bf12816cc0a552aea6",
    "etoolbox": "ffb21fc7073f9cb89dbc0bd999a98b1e9b7285fc1a46056254d4a167707f0658",
    "luatex85": "ae0db9e3fb8f4837aa633f08d4fe86d75f05e19b2a21b1de9ee3c8c62851c590",
    "luatexja": "340e6b9113d4b7ed31b5c036a576fcafdcc5884b84df27c676e76fb46aba33f4",
    "luatexbase": "1a497d3bd314884a07f4eb60d22d4c3d3496233f6d8e1e89da16fb3ffb86cb65",
    "ctablestack": "acf569fb4652f87c01068d6cc29f7d57989a3e00afe0bc1d1f641bd50599713d",
}

_FILE_TO_PACKAGE: dict[str, str] = {
    "xfrac.sty": "xfrac",
    "hypcap.sty": "hypcap",
    "xeCJK.sty": "xecjk",
    "ctex.sty": "ctex",
    "ctexart.cls": "ctex",
    "ctexhook.sty": "ctex",
    "multirow.sty": "multirow",
    "units.sty": "units",
    "nicefrac.sty": "units",
    "import.sty": "import",
    "subfiles.sty": "subfiles",
    "trimspaces.sty": "trimspaces",
    "environ.sty": "environ",
    "floatrow.sty": "floatrow",
    "algorithm.sty": "algorithms",
    "algorithmic.sty": "algorithms",
    "algorithmicx.sty": "algorithmicx",
    "algpseudocode.sty": "algorithmicx",
    "xstring.sty": "xstring",
    "fullpage.sty": "preprint",
    "authblk.sty": "preprint",
    "balance.sty": "preprint",
    "figcaps.sty": "preprint",
    "elsarticle.cls": "elsarticle",
    "IEEEtran.cls": "ieeetran",
    "blindtext.sty": "blindtext",
    "cleveref.sty": "cleveref",
    "enumitem.sty": "enumitem",
    "wrapfig.sty": "wrapfig",
    "subfigure.sty": "subfigure",
    "todonotes.sty": "todonotes",
    "phvb.tfm": "helvetic",
    "ptmr.tfm": "times",
    "pcrr8r.tfm": "courier",
    "tabulary.sty": "tabulary",
    "comment.sty": "comment",
    "totpages.sty": "totpages",
    "hyphenat.sty": "hyphenat",
    "wasysym.sty": "wasysym",
    "wasy10.tfm": "wasy",
    "tabu.sty": "tabu",
    "soul.sty": "soul",
    "breakurl.sty": "breakurl",
    "microtype.sty": "microtype",
    "makecell.sty": "makecell",
    "titlesec.sty": "titlesec",
    "tikz-qtree.sty": "tikz-qtree",
    "tcolorbox.sty": "tcolorbox",
    "lastpage.sty": "lastpage",
    "changepage.sty": "changepage",
    "chngpage.sty": "changepage",
    "hyperxmp.sty": "hyperxmp",
    "varwidth.sty": "varwidth",
    "bbm.sty": "bbm-macros",
    "bbm10.tfm": "bbm",
    "ifmtarg.sty": "ifmtarg",
    "xifthen.sty": "xifthen",
    "xpatch.sty": "xpatch",
    "xurl.sty": "xurl",
    "newtxmath.sty": "newtx",
    "newtxtext.sty": "newtx",
    "pgfplots.sty": "pgfplots",
    "binhex.tex": "kastrup",
    "hypernat.sty": "hypernat",
    "tablefootnote.sty": "tablefootnote",
    "adjustbox.sty": "adjustbox",
    "trimclip.sty": "adjustbox",
    "collectbox.sty": "collectbox",
    "changes.sty": "changes",
    "xkeyval.sty": "xkeyval",
    "pdfcol.sty": "pdfcol",
    "normalcolor.sty": "normalcolor",
    "manyfoot.sty": "ncctools",
    "forloop.sty": "forloop",
    "zi4.sty": "inconsolata",
    "inconsolata.sty": "inconsolata",
    "totcount.sty": "totcount",
    "zref.sty": "zref",
    "framed.sty": "framed",
    "truncate.sty": "truncate",
    "algorithm2e.sty": "algorithm2e",
    "caption.sty": "caption",
    "subcaption.sty": "caption",
    "subfig.sty": "subfig",
    "stmaryrd.sty": "stmaryrd",
    "dsfont.sty": "doublestroke",
    "mathrsfs.sty": "jknapltx",
    "placeins.sty": "placeins",
    "stfloats.sty": "sttools",
    "cuted.sty": "sttools",
    "flushend.sty": "sttools",
    "dblfloatfix.sty": "dblfloatfix",
    "threeparttable.sty": "threeparttable",
    "ulem.sty": "ulem",
    "relsize.sty": "relsize",
    "arydshln.sty": "arydshln",
    "diagbox.sty": "diagbox",
    "pict2e.sty": "pict2e",
    "csquotes.sty": "csquotes",
    "upquote.sty": "upquote",
    "orcidlink.sty": "orcidlink",
    "acronym.sty": "acronym",
    "siunitx.sty": "siunitx",
    "listings.sty": "listings",
    "emulateapj.cls": "emulateapj",
    "revtex4.cls": "revtex4",
    "revtex4-1.cls": "revtex4-1",
    "revtex4-2.cls": "revtex",
    "aastex701.cls": "aastex",
    "fancyvrb.sty": "fancyvrb",
    "newfloat.sty": "newfloat",
    "etoolbox.sty": "etoolbox",
    "luatex85.sty": "luatex85",
    "luatexja.sty": "luatexja",
    "luatexja-fontspec.sty": "luatexja",
    "luatexbase.sty": "luatexbase",
    "ctablestack.sty": "ctablestack",
}

_CTAN_MIRRORS = (
    "https://mirrors.tuna.tsinghua.edu.cn/CTAN",
    "https://mirrors.ustc.edu.cn/CTAN",
    "https://ctan.math.illinois.edu",
    "https://mirrors.mit.edu/CTAN",
    "https://mirrors.ctan.org",
)
_SAFE_TEX_EXTS = {
    ".sty",
    ".cls",
    ".def",
    ".clo",
    ".cfg",
    ".tex",
    ".fd",
    ".tfm",
    ".vf",
    ".pfb",
    ".otf",
    ".ttf",
    ".map",
    ".enc",
    ".bst",
    ".bbx",
    ".cbx",
    ".lbx",
    ".ltx",
    ".ldf",
    ".trsl",
    ".dict",
    ".mkii",
    ".mkiv",
}


def _ssl_context() -> ssl.SSLContext:
    try:
        import certifi

        return ssl.create_default_context(cafile=certifi.where())
    except ImportError:
        return ssl.create_default_context()


def _extract_ctan_archive(raw_xz: bytes, dest_root: Path, target_filename: str) -> bool:
    decoder = lzma.LZMADecompressor(memlimit=128 * 1024**2)
    raw_tar = decoder.decompress(raw_xz, max_length=48 * 1024**2 + 1)
    if not decoder.eof or decoder.unused_data or len(raw_tar) > 48 * 1024**2:
        return False
    dest_root.mkdir(parents=True, exist_ok=True)
    resolved_root = dest_root.resolve()
    files = {}
    with tarfile.open(fileobj=io.BytesIO(raw_tar), mode="r:") as archive:
        for member in archive.getmembers():
            if not member.isfile():
                continue
            rel = member.name.removeprefix("./")
            if "\\" in rel or ":" in rel or member.issparse():
                continue
            if os.name == "nt" and _is_windows_reserved_relpath(rel):
                continue
            if rel.startswith("tlpkg/"):
                continue
            if rel.startswith("texmf-dist/"):
                rel = rel[len("texmf-dist/") :]
            if not rel or ".." in rel.split("/") or not rel.startswith(("tex/", "fonts/", "bibtex/")):
                continue
            suffix = Path(rel).suffix.lower()
            if suffix not in _SAFE_TEX_EXTS:
                continue
            target = (resolved_root / rel).resolve()
            if not target.is_relative_to(resolved_root):
                continue
            if member.size > 16 * 1024**2 or member.size <= 0:
                continue
            files[target] = member
        # A missing target must not leave an unrelated package installed.
        if not any(path.name == target_filename for path in files):
            return False
        # Publish the requested file last. A stopped download or partial write
        # must never pass the cache check on the next run.
        for target in sorted(files, key=lambda path: path.name == target_filename):
            target.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.TemporaryDirectory(dir=target.parent) as temp:
                pending = Path(temp) / "part"
                with archive.extractfile(files[target]) as stream, pending.open("wb") as tmp:
                    shutil.copyfileobj(stream, tmp)
                pending.replace(target)
    return True


@lru_cache(maxsize=1)
def _catalog():
    # Ship the index in utils: 4.4.x updaters require an exact OmniPaper
    # resource set, but already verify and install new utils/*.py modules.
    from utils.texlive_catalog import ROWS

    index = {}
    for line in ROWS.splitlines():
        if line.startswith(" "):
            index[line[1:]] = package
        elif line:
            name, checksum = line.split()
            package = (name, checksum)
    return index


def package_for(filename):
    if not isinstance(filename, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,90}", filename):
        return None
    # Keep explicit exceptions (e.g. font metrics). Never turn a file name
    # supplied by the paper into a network location or a package command.
    indexed = _catalog().get(filename)
    if indexed:
        return indexed
    pkg = _FILE_TO_PACKAGE.get(filename)
    if pkg and pkg in _CTAN_ARCHIVES:
        return pkg, _CTAN_ARCHIVES[pkg]
    return None


@lru_cache(maxsize=1)
def _tex_dependencies():
    from utils.texlive_catalog import PACKAGES

    graph, probes = {}, {}
    for row in PACKAGES.splitlines():
        if row:
            pkg, size, *deps = row.split()
            graph[pkg] = int(size), deps
    # A package may install hundreds of files. Probe one representative
    # per indirect dependency, preferring an entry point or font metric.
    for name, (pkg, _) in _catalog().items():
        suffix = Path(name).suffix
        if suffix not in (".sty", ".cls", ".tfm"):
            continue
        rank = (name != pkg + ".sty", suffix != ".tfm", len(name), name)
        if pkg not in probes or rank < probes[pkg]:
            probes[pkg] = rank
    return graph, {pkg: rank[-1] for pkg, rank in probes.items()}


def _declared_packages(main, files):
    pending = [main]
    seen = set()
    local = {Path(name).name: name for name in files}
    # project() already expanded included .tex files. Follow only referenced
    # local classes/styles. Never turn arbitrary TeX tokens into commands.
    while pending and len(seen) < 64:
        key = pending.pop()
        if key in seen:
            continue
        seen.add(key)
        source = files[key][:512000].decode("utf-8", "ignore")
        source = re.sub(r"(?<!\\)%[^\n]*", "", source).split(r"\begin{document}", 1)[0]
        for cmd, names in re.findall(
            r"\\(documentclass|LoadClass|RequirePackage|usepackage)\s*"
            r"(?:\[[^\]]{0,2048}\]\s*)?\{([^{}]{1,512})\}", source
        ):
            ext = ".cls" if cmd in ("documentclass", "LoadClass") else ".sty"
            for part in names.split(","):
                name = part.strip() + ext
                if name in local:
                    pending.append(local[name])
                elif re.fullmatch(r"[a-zA-Z0-9][\w.-]{0,80}", name, re.ASCII) and package_for(name):
                    yield name


def _tex_probe():
    from . import runtime
    if sys.platform == "darwin":
        tool = _discover_macos_tex()
        return tool[0] / "kpsewhich" if tool else None
    if sys.platform == "win32":
        tool = runtime.discover_windows_tex()
        if tool and tool["flavor"] == "texlive":
            return Path(tool["bin"]) / "kpsewhich.exe"
    elif sys.platform.startswith("linux"):
        folder, _ = runtime._discover_linux_tex()
        if folder:
            return Path(folder) / "kpsewhich"
    return None


def prepare_declared(main, files, check, *, texbin=None):
    """Optional batch probe. Actual compilation remains authoritative."""
    if os.getenv("OMNI_TEX_AUTO") == "0":
        return
    direct = list(dict.fromkeys(_declared_packages(main, files)))[:64]
    if not direct:
        return
    graph, probes = _tex_dependencies()
    pending = list(direct)
    # Avoid recursively installing optional platform/language collections.
    planned = {}
    while pending and len(planned) < 80:
        name = pending.pop(0)
        info = package_for(name)
        if not info or info[0] in planned or info[0] not in graph:
            continue
        pkg = info[0]
        planned[pkg] = name
        if name in direct:
            pending.extend(probes[d] for d in graph[pkg][1] if d in probes)
    if not planned:
        return
    check()
    try:
        exe = (texbin / ("kpsewhich.exe" if os.name == "nt" else "kpsewhich")
               if texbin is not None else _tex_probe())
        if not exe or not exe.is_absolute() or not exe.is_file():
            return
        tree = Path(os.environ.get("OMNI_TEXMF", Path(__file__).resolve().parents[1] / ".cache/omni-texmf"))
        result = subprocess.run(
            [str(exe), "article.cls", *planned.values()], cwd=exe.parent,
            env=dict(os.environ, TEXMFHOME=str(tree.resolve()), MKTEXTFM="0", MKTEXPK="0"),
            stdin=subprocess.DEVNULL, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
            timeout=5, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
        )
    except (OSError, subprocess.TimeoutExpired):
        return
    found = {Path(os.fsdecode(line)).name for line in result.stdout.splitlines()}
    if "article.cls" not in found:
        return
    # Keep optional downloads bounded even for conditional imports.
    budget, count = 8 * 1024**2, 0
    for pkg, name in planned.items():
        size = graph[pkg][0]
        if name in found or size > budget or (name not in direct and size > 512 * 1024):
            continue
        check()
        if not prepare_missing(name, check):
            break
        budget -= size
        count += 1
        if count >= 12:
            break


_PACKAGE_LOCK = threading.Lock()


def prepare_missing(filename, check_cancel):
    """Install one pinned TeX Live package in the private tree, then recompile."""
    if os.getenv("OMNI_TEX_AUTO") == "0":
        return False
    info = package_for(filename)
    if not info:
        return False
    pkg, expected = info
    from .tex_setup import fetch_verified

    packages = Path(
        os.environ.get("OMNI_TEXMF", Path(__file__).resolve().parents[1] / ".cache" / "omni-texmf")
    ).resolve()
    cache = packages.parent / (packages.name + ".downloads")
    urls = [f"{mirror}/systems/texlive/tlnet/archive/{pkg}.tar.xz" for mirror in _CTAN_MIRRORS]
    # Some pinned legacy packages have left the rolling repository. Never
    # accept a different version or checksum from an archival mirror.
    if filename not in _catalog():
        urls.insert(0, f"https://ftp.math.utah.edu/pub/tex/historic/systems/texlive/2025/tlnet-final/archive/{pkg}.tar.xz")
    log = logging.getLogger(__package__ + ".local")
    check_cancel()
    with _PACKAGE_LOCK:
        check_cancel()
        try:
            if any(path.is_file() and path.stat().st_size for path in packages.rglob(filename)):
                return True
            log.info("TeX: preparing %s for %s", pkg, filename)
            archive = fetch_verified(cache, urls, expected, limit=8 * 1024**2, check=check_cancel)
            check_cancel()
            payload = archive.read_bytes()
            algo = hashlib.sha512 if len(expected) == 128 else hashlib.sha256
            if algo(payload).hexdigest() != expected:
                raise ValueError("checksum")
            if not _extract_ctan_archive(payload, packages, filename):
                raise ValueError("missing or unsupported package contents")
            archive.unlink(missing_ok=True)
            return True
        except (OSError, EOFError, ValueError, http.client.HTTPException, lzma.LZMAError, tarfile.TarError) as exc:
            log.warning("TeX: could not prepare %s (%s)", pkg, type(exc).__name__)
            return False


# Native compilation is optional. Never run downloaded TeX with an unrestricted
# compiler, even if shell escape was disabled. Keep the project on failure.
_PROFILE = """
(version 1)
(deny default)
(import "system.sb")
(allow process-exec (literal (param "ENGINE")) (literal (param "DRIVER")))
(allow file-map-executable (subpath "/usr/local/texlive") (subpath "/usr/lib")
       (subpath "/System") (subpath (param "TEXROOT")))
(allow sysctl-read file-read-metadata)
(allow mach-lookup (global-name "com.apple.FontObjectsServer")
                   (global-name "com.apple.fonts"))
(allow file-read* (subpath "/usr/lib") (subpath "/usr/share") (subpath "/usr/local/texlive")
       (subpath "/Library/TeX") (subpath "/Library/Fonts") (subpath "/System")
       (subpath (param "TEXROOT")) (subpath (param "PACKAGES"))
       (literal "/dev/null") (literal "/dev/urandom"))
(allow file-read* file-write* (subpath (param "WORK")))
(deny network* process-fork)
"""


def _discover_macos_tex() -> tuple[Path, Path, Path, Path] | None:
    candidates: list[Path] = []
    custom = os.environ.get("OMNI_TEXBIN", "").strip()
    if custom:
        candidates.append(Path(custom))
    candidates.append(Path("/Library/TeX/texbin"))
    which_xe = shutil.which("xelatex")
    if which_xe:
        candidates.append(Path(which_xe).parent)
    for tiny in (
        Path.home() / "Library" / "TinyTeX" / "bin" / "universal-darwin",
        Path.home() / "Library" / "TinyTeX" / "bin" / "arm64-darwin",
        Path.home() / "Library" / "TinyTeX" / "bin" / "x86_64-darwin",
        Path("/opt/homebrew/bin"),
        Path("/usr/local/bin"),
        Path("/opt/local/bin"),
    ):
        candidates.append(tiny)
    tl = Path("/usr/local/texlive")
    if tl.is_dir():
        candidates.extend(sorted(tl.glob("*/bin/*"), reverse=True))

    from .tex_setup import managed_bin
    managed = managed_bin()
    if managed:
        candidates.append(managed)
    for folder in candidates:
        engine = folder / "xelatex"
        driver = folder / "xdvipdfmx"
        if engine.is_file() and driver.is_file():
            real_engine = engine.resolve()
            ancestors = real_engine.parents
            tex_root = ancestors[2] if len(ancestors) >= 3 and ancestors[1].name == "bin" else real_engine.parent
            return folder, engine, driver, tex_root
    return None


def _discover_macos_gs() -> tuple[Path, Path] | None:
    candidates = [
        Path("/opt/homebrew/bin/gs"),
        Path("/usr/local/bin/gs"),
        Path("/opt/local/bin/gs"),
    ]
    which_gs = shutil.which("gs")
    if which_gs:
        candidates.insert(0, Path(which_gs))
    for path in candidates:
        if path.is_file():
            real = path.resolve()
            ancestors = real.parents
            gs_root = ancestors[2] if len(ancestors) >= 3 else real.parent
            return real, gs_root
    return None


def _prepare_eps(root, files, check_cancel):
    """Convert legacy EPS in isolation before XeTeX. Do not enable shell escape."""
    eps = [name for name in list(files) if name.lower().endswith(".eps")]
    if not eps:
        return
    if len(eps) > 64:
        raise SourceError("paper_limit")
    gs_info = _discover_macos_gs()
    policy = """
(version 1)
(deny default)
(import "system.sb")
(allow process-exec (literal (param "GS")))
(allow file-read-metadata sysctl-read)
(allow file-read* file-map-executable (subpath "/usr/lib") (subpath "/System")
    (subpath "/opt/homebrew/Cellar") (subpath "/usr/local/Cellar")
    (subpath "/usr/local/share/ghostscript") (subpath "/opt/local/share/ghostscript")
    (subpath (param "GSROOT")) (subpath "/Library/Fonts")
    (literal (param "GS")) (literal "/dev/urandom") (literal "/dev/null"))
(allow file-read* file-write* (subpath (param "WORK")))
(deny network* process-fork)
"""
    deadline = time.monotonic() + 45
    remaining = 48 * 1024**2
    generated = {}
    removed = []
    for name in eps:
        check_cancel()
        pdf = name[:-4] + ".pdf"
        if pdf in files:
            continue
        cached = cache_eps_get(files[name])
        if cached is not None:
            remaining -= len(cached)
            if remaining < 0:
                raise SourceError("paper_limit")
            generated[pdf] = cached
            removed.append(name)
            continue
        if not gs_info or not Path("/usr/bin/sandbox-exec").is_file():
            raise RuntimeError("native_eps_unavailable")
        gs, gs_root = gs_info
        with tempfile.TemporaryDirectory(prefix="omni-figure-", ignore_cleanup_errors=True) as tmp:
            work = Path(tmp).resolve()
            (work / "input.eps").write_bytes(files[name])
            output = work / "output.pdf"
            cmd = [
                "/usr/bin/sandbox-exec",
                "-D",
                f"GS={gs}",
                "-D",
                f"GSROOT={gs_root}",
                "-D",
                f"WORK={work}",
                "-p",
                policy,
                str(gs),
                "-dSAFER",
                "-dBATCH",
                "-dNOPAUSE",
                "-dEPSCrop",
                "-sDEVICE=pdfwrite",
                "-sOutputFile=output.pdf",
                "input.eps",
            ]
            with subprocess.Popen(
                cmd,
                cwd=work,
                env={"HOME": str(work), "TMPDIR": tmp},
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            ) as child:
                try:
                    while child.poll() is None:
                        check_cancel()
                        if time.monotonic() > deadline:
                            raise TimeoutError("native_timeout")
                        if output.exists() and output.stat().st_size > remaining:
                            raise SourceError("paper_limit")
                        time.sleep(0.05)
                finally:
                    if child.poll() is None:
                        try:
                            os.killpg(child.pid, signal.SIGKILL)
                        except (ProcessLookupError, PermissionError):
                            child.kill()
                if child.returncode or not output.is_file() or output.is_symlink():
                    raise RuntimeError("native_eps_failed")
            remaining -= output.stat().st_size
            if remaining < 0:
                raise SourceError("paper_limit")
            data = output.read_bytes()
            if not data.startswith(b"%PDF-") or b"%%EOF" not in data[-1024:]:
                raise RuntimeError("native_eps_failed")
            cache_eps_put(files[name], data)
            generated[pdf] = data
            removed.append(name)
    for name in removed:
        files.pop(name, None)
    files.update(generated)
    files[root] = re.sub(
        rb"(\\(?:includegraphics|plotone|epsffile|epsfbox)\*?(?:\[[^\]]*\])?\s*\{[^{}]+)\.eps\}",
        rb"\1.pdf}",
        files[root],
        flags=re.I,
    )
    files[root] = re.sub(
        rb"(\\plottwo\s*\{[^{}]+?)(?:\.eps)?(\}\s*\{[^{}]+?)(?:\.eps)?(\})",
        lambda m: (
            (m[1] + b".pdf" if (m[1].split(b"{")[-1].decode("ascii", "ignore") + ".pdf") in generated else m[0][: len(m[1])])
            + (m[2] + b".pdf" if (m[2].split(b"{")[-1].decode("ascii", "ignore") + ".pdf") in generated else m[2])
            + m[3]
        ),
        files[root],
        flags=re.I,
    )
    files[root] = re.sub(
        rb"(\\(?:epsfig|psfig)\s*\{[^{}]*?\b(?:file|figure)\s*=\s*[^{},\s]+)\.eps\b",
        rb"\1.pdf",
        files[root],
        flags=re.I,
    )


def compile_project(root, files, check_cancel, *, engine="xelatex", defer_missing=False):
    from .runtime import compile_container, compile_local

    local_fn = _compile_macos if sys.platform == "darwin" else compile_local
    kw = {"engine": engine} if engine != "xelatex" else {}
    try:
        return local_fn(root, files, check_cancel, **kw)
    except RuntimeError as exc:
        missing = "reason=missing " in getattr(exc, "detail", "")
        # Let the pipeline repair the local tree before probing Docker.
        if missing and defer_missing:
            exc.deferred_container = True
            raise
        recoverable = missing or str(exc) in {
            "native_compiler_unavailable",
            "native_bwrap_userns",
            "native_biber_missing",
            "native_bibtex_missing",
        }
        if not recoverable:
            raise
        check_cancel()
        try:
            return compile_container(root, files, check_cancel, **kw)
        except RuntimeError as fallback:
            if not str(fallback).startswith("native_runtime_"):
                raise
            if "missing xeCJK.sty" in getattr(exc, "detail", ""):
                error = RuntimeError("native_cjk_missing")
                error.detail = exc.detail
                raise error from exc
            raise exc


_LUATEX_CACHE_LOCK = threading.Lock()


def _ensure_macos_luatex_cache(sandbox: str, lua_engine: Path, tex_root: Path, packages: Path, check_cancel) -> Path | None:
    """Build a trusted font/JFM cache once without any untrusted paper files; copy into ephemeral workdirs."""
    cache_dir = (Path(__file__).resolve().parents[1] / ".cache" / "omni-luatex-cache").resolve()
    if (cache_dir / "luatex-cache").is_dir():
        return cache_dir
    with _LUATEX_CACHE_LOCK:
        if (cache_dir / "luatex-cache").is_dir():
            return cache_dir
        check_cancel()
        try:
            with tempfile.TemporaryDirectory(prefix="omni-luawarm-", ignore_cleanup_errors=True) as tmp:
                warm = Path(tmp).resolve()
                tvar = warm / "texmf-var"
                tvar.mkdir(parents=True, exist_ok=True)
                (warm / "warm.tex").write_text(
                    "\\IfFileExists{luatex85.sty}{\\RequirePackage{luatex85}}{}\n"
                    "\\documentclass{article}\n"
                    "\\PassOptionsToPackage{no-math}{fontspec}\n"
                    "\\IfFileExists{luatexja-fontspec.sty}{\\usepackage{luatexja-fontspec}"
                    "}{\\usepackage{fontspec}}\n"
                    "\\begin{document}ok\\end{document}\n",
                    encoding="utf-8",
                )
                cmd = [
                    sandbox,
                    "-D",
                    f"WORK={warm}",
                    "-D",
                    f"PACKAGES={packages}",
                    "-D",
                    f"TEXROOT={tex_root}",
                    "-D",
                    f"ENGINE={lua_engine.resolve()}",
                    "-D",
                    f"DRIVER={lua_engine.resolve()}",
                    "-p",
                    _PROFILE,
                    str(lua_engine),
                    "-no-shell-escape",
                    "-interaction=nonstopmode",
                    "warm.tex",
                ]
                subprocess.run(
                    cmd,
                    cwd=warm,
                    env={
                        "HOME": str(warm),
                        "TMPDIR": str(warm) + "/",
                        "TEXMFVAR": str(tvar),
                        "PATH": str(lua_engine.parent) + ":/usr/bin:/bin",
                        "TEXMFHOME": str(packages),
                        "openin_any": "p",
                        "openout_any": "p",
                        "shell_escape": "f",
                    },
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=45,
                )
                if (tvar / "luatex-cache").is_dir():
                    cache_dir.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    staging = cache_dir.parent / f".omni-luatex-cache.{os.getpid()}"
                    shutil.rmtree(staging, ignore_errors=True)
                    shutil.copytree(tvar, staging)
                    if not cache_dir.exists():
                        staging.replace(cache_dir)
                    else:
                        shutil.rmtree(staging, ignore_errors=True)
                    return cache_dir
        except (OSError, subprocess.SubprocessError):
            return None
    return cache_dir if (cache_dir / "luatex-cache").is_dir() else None


def _compile_macos(root, files, check_cancel, *, engine="xelatex"):
    sandbox = "/usr/bin/sandbox-exec"
    if sys.platform != "darwin" or not Path(sandbox).is_file():
        raise RuntimeError("native_compiler_unavailable")
    discovered = _discover_macos_tex()
    if discovered is None:
        raise RuntimeError("native_compiler_unavailable")
    tool, xe_engine, driver, tex_root = discovered
    use_lua = engine == "lualatex"
    compiler = (tool / "lualatex") if use_lua else xe_engine
    if use_lua and not compiler.is_file():
        raise RuntimeError("native_compiler_unavailable")
    packages = Path(
        os.environ.get("OMNI_TEXMF", Path(__file__).resolve().parents[1] / ".cache" / "omni-texmf")
    ).resolve()
    lua_cache = _ensure_macos_luatex_cache(sandbox, compiler, tex_root, packages, check_cancel) if use_lua else None
    _prepare_eps(root, files, check_cancel)
    with tempfile.TemporaryDirectory(prefix="omni-native-", ignore_cleanup_errors=True) as tmp:
        work = Path(tmp).resolve()
        for name, data in files.items():
            dest = (work / name).resolve()
            if not dest.is_relative_to(work) or dest == work or dest.exists():
                raise SourceError("paper_invalid")
            dest.parent.mkdir(parents=True, exist_ok=True)
            dest.write_bytes(data)
        tvar = work / ".omni-texmf-var"
        if use_lua and lua_cache is not None:
            shutil.copytree(lua_cache, tvar, dirs_exist_ok=True)
        else:
            tvar.mkdir(parents=True, exist_ok=True)
        main = work / root
        cwd = main.parent
        env = dict(
            HOME=str(work),
            TMPDIR=str(work) + "/",
            TEXMFVAR=str(tvar),
            PATH=str(tool) + ":/usr/bin:/bin",
            TEXMFHOME=str(packages),
            openin_any="p",
            openout_any="p",
            shell_escape="f",
            MKTEXTFM="0",
            MKTEXPK="0",
            MKTEXMF="0",
        )
        prefix = [
            sandbox,
            "-D",
            f"WORK={work}",
            "-D",
            f"PACKAGES={packages}",
            "-D",
            f"TEXROOT={tex_root}",
            "-D",
            f"ENGINE={compiler.resolve()}",
            "-D",
            f"DRIVER={(compiler if use_lua else driver).resolve()}",
            "-p",
            _PROFILE,
        ]
        deadline = time.monotonic() + 90

        def run(*args, profile=None, extra_env=None):
            check_cancel()
            with subprocess.Popen(
                (profile or prefix) + list(args),
                cwd=cwd,
                env={**env, **(extra_env or {})},
                stdin=subprocess.DEVNULL,
                stdout=subprocess.DEVNULL,
                stderr=subprocess.DEVNULL,
                start_new_session=True,
            ) as child:
                try:
                    while child.poll() is None:
                        check_cancel()
                        if time.monotonic() > deadline:
                            raise TimeoutError("native_timeout")
                        try:
                            child.wait(timeout=0.25)
                        except subprocess.TimeoutExpired:
                            pass
                finally:
                    if child.poll() is None:
                        try:
                            os.killpg(child.pid, signal.SIGKILL)
                        except (ProcessLookupError, PermissionError):
                            child.kill()
                if child.returncode:
                    error_log = cwd / (job + (".blg" if profile else ".log"))
                    details = b""
                    if error_log.is_file():
                        with error_log.open("rb") as handle:
                            details = handle.read(4_000_000)
                    raise parse_compile_failure(
                        details,
                        Path(args[0]).name,
                        child.returncode,
                        bibliography=bool(profile),
                    )

        job = "omni-result"
        bbl = cwd / (job + ".bbl")
        supplied = main.with_suffix(".bbl")
        has_db = not (supplied.is_file() and supplied.stat().st_size) and any(
            name.lower().endswith(".bib") for name in files
        )
        if supplied.is_file() and not has_db and supplied != bbl:
            bbl.write_bytes(supplied.read_bytes())
        prev_aux = None
        engine_flags = ([] if use_lua else ["-no-pdf"]) + [
            "-no-shell-escape",
            "-no-parse-first-line",
            "-halt-on-error",
            "-interaction=nonstopmode",
            "-jobname=" + job,
            "./" + main.name,
        ]
        for iteration in range(4):
            run(compiler, *engine_flags)
            with (cwd / (job + ".log")).open("rb") as handle:
                log = handle.read(4_000_000)
            if has_missing_cjk_glyph(log):
                raise RuntimeError("native_font_missing")
            aux = cwd / (job + ".aux")
            aux_bytes = aux.read_bytes()[:4_000_000] if aux.is_file() else b""
            if iteration == 0 and has_db:
                backend = (
                    "biber"
                    if (cwd / (job + ".bcf")).is_file()
                    else "bibtex"
                    if b"\\bibdata{" in aux_bytes and b"\\bibstyle{" in aux_bytes
                    else None
                )
                if backend:
                    exe = tool / backend
                    if not exe.exists():
                        exe = packages / "bin" / backend
                    if not exe.is_file():
                        which_bib = shutil.which(backend)
                        if which_bib:
                            exe = Path(which_bib)
                    if not exe.is_file():
                        raise RuntimeError("native_" + backend + "_missing")
                    bib_profile = _PROFILE.replace(
                        '(literal (param "ENGINE")) (literal (param "DRIVER"))',
                        '(literal (param "BIB"))',
                    )
                    options, extra = [], {}
                    if backend == "biber":
                        # Only the pre-installed Perl runtime may execute. A
                        # downloaded project never gets executable permissions.
                        runtime = work.parent / (work.name + "-perl")
                        runtime.mkdir(mode=0o700)
                        extra["PAR_GLOBAL_TMPDIR"] = str(runtime)
                        options = ["--noconf"]
                        bib_profile = bib_profile.replace(
                            "(deny network* process-fork)",
                            '(allow process-exec file-map-executable file-read* file-write* (subpath (param "PAR"))) (deny network*)',
                        )
                    bib_args = [
                        sandbox,
                        "-D",
                        f"WORK={work}",
                        "-D",
                        f"BIB={exe.resolve()}",
                        "-D",
                        f"TEXROOT={tex_root}",
                        "-D",
                        f"PACKAGES={packages}",
                        "-D",
                        f"PAR={runtime if backend == 'biber' else packages}",
                        "-p",
                        bib_profile,
                    ]
                    try:
                        run(exe, *options, job, profile=bib_args, extra_env=extra)
                    finally:
                        if backend == "biber":
                            shutil.rmtree(runtime, ignore_errors=True)
                    if not bbl.is_file() or not bbl.stat().st_size:
                        raise RuntimeError("native_bibliography_failed")
                    continue
            if not any(hint in log for hint in (b"Rerun", b"undefined references", b"undefined citations")):
                break
            aux_hash = hashlib.sha256(aux_bytes).digest() if aux_bytes else None
            if aux_hash is not None and aux_hash == prev_aux:
                break
            prev_aux = aux_hash
        if bbl.is_file() and bbl.stat().st_size <= 4_000_000:
            files[str(supplied.relative_to(work))] = bbl.read_bytes()
        if not use_lua:
            run(driver, *font_map_args(packages), "-o", job + ".pdf", job + ".xdv")
        path = cwd / (job + ".pdf")
        if not path.is_file():
            raise RuntimeError("native_pdf_invalid")
        if path.stat().st_size > 96 * 1024**2:
            raise SourceError("paper_limit")
        result = path.read_bytes()
        if not result.startswith(b"%PDF-"):
            raise RuntimeError("native_pdf_invalid")
        return result
