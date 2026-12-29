"""Source offsets for human-facing labels inside otherwise opaque TeX environments."""
import re

from .paper_source import _ARG, _ARG_V4, _GROUP_TEXT, _GROUP_TEXT_V4, DISPLAY_ENVS, INLINE_TEX

_GROUP = r"\{" + _GROUP_TEXT + r"\}"
_GROUP_V4 = r"\{" + _GROUP_TEXT_V4 + r"\}"
_CAPTION = re.compile(r"\\caption" + _ARG)
_CAPTION_V4 = re.compile(
    r"\\(?:(?:caption|subcaption)" + _ARG_V4 + r"|captionof\s*(?:\[[^\]]*\])?\s*\{[^{}]*\}\s*\{(" + _GROUP_TEXT_V4 + r")\})"
)
_SUBCAPTION_OPT = re.compile(r"\\(?:subfloat|subfigure)\s*\[([^\[\]\n]+)\]\s*\{")
_TABLE = re.compile(r"\\begin\{(tabular\*?|tabularx|longtable)\}(\s*(?:\[[^\]]*\])?\s*)")
_TABLE_V4 = re.compile(r"\\begin\{(tabular\*?|tabularx|tabulary|longtable|supertabular)\}(\s*(?:\[[^\]]*\])?\s*)")
_CELL = re.compile(
    INLINE_TEX + r"|\\[&{}]|" + _GROUP + r"|(?P<sep>\\\\(?:\[[^\]]*\])?|\\tabularnewline\b|&)"
)
_CELL_V4 = re.compile(
    INLINE_TEX + r"|\\[&{}]|" + _GROUP_V4 + r"|(?P<sep>\\\\\*?(?:[ \t]*\[[^\]]*\])?|\\tabularnewline\b\*?(?:[ \t]*\[[^\]]*\])?|&)"
)
_RULE = re.compile(
    r"\s*\\(?:(?:toprule|midrule|bottomrule|hline|shline|whline|bhline|thickhline|thinhline|hdashline|firsthline|lasthline|addlinespace|tableskip)\b(?:\[[^\]]*\])?"
    r"|(?:Xhline|hlineB)\{[^{}]*\}|cdashline\{[^{}]*\}(?:\[[^\]]*\])?"
    r"|specialrule\{[^{}]*\}\s*\{[^{}]*\}\s*\{[^{}]*\}|noalign\{[^{}]*\}"
    r"|(?:cline|cmidrule)(?:\([^)]*\))?\{[^{}]*\}|rowcolor(?:\[[^\]]*\])?\{[^{}]*\}|cellcolor(?:\[[^\]]*\])?\{[^{}]*\})"
)
_SPAN = re.compile(r"\\(?:multicolumn|multirow)(?:\[[^]]*\])?\s*" + _GROUP + r"\s*" + _GROUP + r"\s*" + _ARG)
_SPAN_V4 = re.compile(
    r"\\(?:multicolumn|multirow)(?:\[[^\]]*\])?\s*"
    + _GROUP_V4
    + r"\s*(?:\[[^\]]*\])?\s*"
    + _GROUP_V4
    + r"\s*(?:\[[^\]]*\])?\s*"
    + _ARG_V4
)
_WRAPPER = re.compile(r"\\(?:textbf|textit|emph|makecell|shortstack|textrm|textsf)" + _ARG)
_WRAPPER_V4 = re.compile(
    r"\\(?:textbf|textit|emph|makecell|thead|shortstack|textrm|textsf|underline)" + _ARG_V4
)
_ALGO = re.compile(
    r"\\(?:Statex?|Require|Ensure|Return|Comment|Input|Output|KwIn|KwOut|KwData|KwResult|"
    r"STATE|REQUIRE|ENSURE|RETURN|COMMENT|INPUT|OUTPUT)\b[ \t]*"
)
_ALGO_COMMENT_V4 = re.compile(r"\\(?:tcp|tcc)\*?(?:\[[^\]]*\])?\s*\{(" + _GROUP_TEXT_V4 + r")\}")
_STEP_END = re.compile(r"\n|\\(?:;|end\b|Statex?\b|Comment\b|STATE\b|COMMENT\b|Return\b|RETURN\b)")
_NODE = re.compile(r"(?<![\w])node\b(?:\s*(?:\[[^\]\n]*\]|\([^)\n]*\)|at\b))*\s*" + _ARG)
_DEF = re.compile(
    r"\\(?:newcommand|renewcommand|providecommand)\*?\s*\{\\([A-Za-z]+)\}"
    r"\s*\[([1-9])\]\s*(?:\[[^\]]*\])?\s*" + _ARG
)
_NOOP_DEF = re.compile(
    r"\\(?:(?:newcommand|renewcommand|providecommand)\*?\s*\{\\([A-Za-z]+)\}\s*\[1\]"
    r"|def\s*\\([A-Za-z]+)#1)\s*\{\s*\}"
)
_DELIM_MATH_DEF = re.compile(
    r"\\def\s*\\([A-Za-z]+)\s*#1\s*\\([A-Za-z]+)\s*\{\s*"
    r"(?:\\begin\s*\{(?:"
    + DISPLAY_ENVS
    + r")\}|\\\[|\$\$)\s*#1\s*(?:\\[,.;:!]\s*)*(?:\\end\s*\{(?:"
    + DISPLAY_ENVS
    + r")\}|\\\]|\$\$)\s*\}"
)
_ZERO_ARG_DEF = re.compile(
    r"\\(?:(?:newcommand|renewcommand|providecommand)\*?\s*\{?\\([A-Za-z]+)\}?\s*(?:\[0\])?"
    r"|def\s*\\([A-Za-z]+))\s*\{((?:[^{}]|\{[^{}]*\})*)\}"
)
_CALL = re.compile(r"\\([A-Za-z]+)(?:\[[^\]]*\])?[ \t]*(?=\{)")
_ARG_RE = re.compile(_ARG)


_ARG_V4_RE = re.compile(_ARG_V4)


def balanced_group(tex: str, pos: int, hi: int) -> tuple[int, int] | None:
    """Match a balanced `{...}` group starting at `pos` (after skipping optional spaces)."""
    while pos < hi and tex[pos] in " \t\n":
        pos += 1
    if pos >= hi or tex[pos] != "{":
        return None
    depth = 0
    i = pos
    while i < hi:
        ch = tex[i]
        if ch == "\\":
            i += 2
            continue
        if ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return pos + 1, i
        i += 1
    return None


def noop_macros(preamble: str) -> set[str]:
    """Identify single-argument comment-out macros such as \\newcommand{\\eat}[1]{}."""
    return {m[1] or m[2] for m in _NOOP_DEF.finditer(preamble)}


def rule_macros(preamble: str) -> set[str]:
    """Identify zero-argument table rule/color macros such as \\newcommand{\\gr}{\\rowcolor[gray]{.95}}."""
    found = set()
    for m in _ZERO_ARG_DEF.finditer(preamble):
        name = m[1] or m[2]
        body = m[3].strip()
        if "#" not in body and re.search(
            r"\\(?:rowcolor|cellcolor|hline|Xhline|shline|specialrule|noalign|toprule|midrule|bottomrule|cline|cmidrule)\b",
            body,
        ):
            found.add(name)
    return found


def math_macro_regex(preamble: str) -> re.Pattern[str] | None:
    """Detect paired custom display-math macros such as \\bea ... \\eea, \\be ... \\ee, or \\eq ... \\eqe."""
    opens: dict[str, list[str]] = {}
    closes: dict[str, list[str]] = {}
    for m in _ZERO_ARG_DEF.finditer(preamble):
        name = m[1] or m[2]
        body = m[3].strip()
        bm = re.match(r"^\\begin\s*\{(" + DISPLAY_ENVS + r")\}$", body)
        if bm:
            opens.setdefault(bm[1], []).append(name)
            continue
        if body in (r"\[", "$$"):
            opens.setdefault(body, []).append(name)
            continue
        em = re.match(r"^(?:\\[,.;:!]\s*)*\\end\s*\{(" + DISPLAY_ENVS + r")\}$", body)
        if em:
            closes.setdefault(em[1], []).append(name)
            continue
        if re.match(r"^(?:\\[,.;:!]\s*)*\\\]$", body):
            closes.setdefault(r"\[", []).append(name)
        elif re.match(r"^(?:\\[,.;:!]\s*)*\$\$$", body):
            closes.setdefault("$$", []).append(name)
    patterns = [
        rf"\\{re.escape(m[1])}\b.*?(?:\\{re.escape(m[2])}\b|\Z)"
        for m in _DELIM_MATH_DEF.finditer(preamble)
    ]
    for env, open_names in opens.items():
        close_names = closes.get(env)
        if close_names:
            op = "|".join(sorted(map(re.escape, open_names), key=len, reverse=True))
            cl = "|".join(sorted(map(re.escape, close_names), key=len, reverse=True))
            patterns.append(rf"\\(?:{op})\b.*?(?:\\(?:{cl})\b|\Z)")
    return re.compile("|".join(patterns), re.S) if patterns else None


def visible(tex, lo, hi, *, slot_version=3, extra_rules=None):
    span_re = _SPAN_V4 if slot_version >= 4 else _SPAN
    wrap_re = _WRAPPER_V4 if slot_version >= 4 else _WRAPPER
    for _ in range(8):
        while lo < hi and tex[lo].isspace():
            lo += 1
        while hi > lo and tex[hi - 1].isspace():
            hi -= 1
        if lo >= hi:
            return
        rule = _RULE.match(tex, lo, hi)
        if rule:
            lo = rule.end()
            continue
        if extra_rules is not None:
            er = extra_rules.match(tex, lo, hi)
            if er:
                lo = er.end()
                continue
        wrapped = span_re.fullmatch(tex, lo, hi) or wrap_re.fullmatch(tex, lo, hi)
        if wrapped:
            lo, hi = wrapped.span(1)
            continue
        # Leave identifiers, measurements, math and layout directives untouched.
        text = tex[lo:hi]
        if not re.fullmatch(r"(?:[A-Z\d._+/-]+|[a-z])", text) and not re.search(
            r"\\(?:begin|end|caption|label|draw|node)\b|(?<!\\)[&=]", text
        ):
            yield lo, hi, ""
        return


def table_cells(tex, match, end, *, slot_version=3, extra_rules=None):
    pos = match.end()
    arg_re = _ARG_V4_RE if slot_version >= 4 else _ARG_RE
    cell_re = _CELL_V4 if slot_version >= 4 else _CELL
    n_args = 1 if match[1] in ("tabular", "longtable", "supertabular") else 2
    for _ in range(n_args):
        arg = arg_re.match(tex, pos, end)
        if not arg:
            return
        pos = arg.end()
    close = tex.find(r"\end{" + match[1] + "}", pos, end)
    if close < 0:
        return
    for part in cell_re.finditer(tex, pos, close):
        if part["sep"]:
            yield from visible(tex, pos, part.start(), slot_version=slot_version, extra_rules=extra_rules)
            pos = part.end()
    yield from visible(tex, pos, close, slot_version=slot_version, extra_rules=extra_rules)


def labels(tex, block, *, slot_version=3, extra_rules=None):
    env_grp = block[2] if slot_version >= 4 and block.re.groups >= 2 else block[1]
    kind = (env_grp or "").rstrip("*")
    if slot_version < 4:
        if kind not in (
            "table",
            "figure",
            "tabular",
            "tabularx",
            "longtable",
            "algorithm",
            "algorithmic",
            "tikzpicture",
        ):
            return
        start, end = block.span()
        spans = [(*m.span(1), "") for m in _CAPTION.finditer(tex, start, end)]
        for table in _TABLE.finditer(tex, start, end):
            spans.extend(table_cells(tex, table, end))
        if kind in ("algorithm", "algorithmic"):
            for step in _ALGO.finditer(tex, start, end):
                pos = step.end()
                group = _ARG_RE.match(tex, pos, end)
                if group:
                    spans.extend(visible(tex, *group.span(1)))
                else:
                    stop = _STEP_END.search(tex, pos, end)
                    spans.extend(visible(tex, pos, stop.start() if stop else end))
        if kind in ("tikzpicture", "figure"):
            for node in _NODE.finditer(tex, start, end):
                spans.extend(visible(tex, *node.span(1)))
        cursor = start
        for lo, hi, prefix in sorted(spans):
            if lo >= cursor:
                yield lo, hi, prefix
                cursor = hi
        return

    allowed = (
        "table",
        "figure",
        "wrapfigure",
        "wraptable",
        "sidewaysfigure",
        "sidewaystable",
        "tabular",
        "tabularx",
        "tabulary",
        "longtable",
        "supertabular",
        "algorithm",
        "algorithm2e",
        "algocf",
        "algorithmic",
        "tikzpicture",
    )
    if kind not in allowed:
        return
    start, end = block.span()
    spans = []
    for m in _CAPTION_V4.finditer(tex, start, end):
        grp = 1 if m[1] is not None else 2
        spans.append((*m.span(grp), ""))
    for sub in _SUBCAPTION_OPT.finditer(tex, start, end):
        for lo, hi, _ in visible(tex, *sub.span(1), slot_version=slot_version):
            spans.append((lo, hi, "[]"))
    for table in _TABLE_V4.finditer(tex, start, end):
        spans.extend(table_cells(tex, table, end, slot_version=slot_version, extra_rules=extra_rules))
    if kind in ("algorithm", "algorithm2e", "algocf", "algorithmic"):
        for step in _ALGO.finditer(tex, start, end):
            pos = step.end()
            group = _ARG_V4_RE.match(tex, pos, end)
            if group:
                spans.extend(visible(tex, *group.span(1), slot_version=slot_version))
            else:
                stop = _STEP_END.search(tex, pos, end)
                spans.extend(visible(tex, pos, stop.start() if stop else end, slot_version=slot_version))
        for comment in _ALGO_COMMENT_V4.finditer(tex, start, end):
            spans.extend(visible(tex, *comment.span(1), slot_version=slot_version))
    if kind in ("tikzpicture", "figure", "wrapfigure", "sidewaysfigure"):
        for node in _NODE.finditer(tex, start, end):
            spans.extend(visible(tex, *node.span(1), slot_version=slot_version))
    cursor = start
    for lo, hi, prefix in sorted(spans):
        if lo >= cursor:
            yield lo, hi, prefix
            cursor = hi


def text_macros(preamble):
    """Infer text positions only for explicit presentational macro arguments."""
    result = {}
    for match in _DEF.finditer(preamble):
        body = match[3]
        indexes = set()
        for arg in re.finditer(r"\\(?:emph|textbf|textit|textsf|textrm|underline|textsc)\s*\{#([1-9])\}", body):
            if body.count("#" + arg[1]) == 1:
                indexes.add(int(arg[1]))
        if indexes:
            result[match[1]] = (int(match[2]), indexes)
    return result


def split_macros(tex, lo, hi, prefix, macros, depth=0):
    if macros and depth < 8:
        for call in _CALL.finditer(tex, lo, hi):
            if call.start() < lo or call[1] not in macros:
                continue
            # Do not split math or the inside of another command.
            before = tex[lo : call.start()]
            if (
                before.count("{") != before.count("}")
                or before.count("$") % 2
                or before.count(r"\(") != before.count(r"\)")
            ):
                continue
            count, indexes = macros[call[1]]
            pos, args = call.end(), []
            for index in range(1, count + 1):
                arg = _ARG_RE.match(tex, pos, hi)
                if not arg:
                    break
                if index in indexes:
                    args.append(arg.span(1))
                pos = arg.end()
            else:
                yield lo, call.start(), prefix
                for start, stop in args:
                    yield from split_macros(tex, start, stop, "", macros, depth + 1)
                lo, prefix = pos, ""
    yield lo, hi, prefix
