"""Best-effort restoration after a single successful model response."""
import re

_MARK = re.compile(
    r"(?:⟦|\[\[?)\s*KEEP\s*\\?_\s*(\d+|n)\s*(?:⟧|\]\]?)"
    r"|(?<![a-zA-Z])KEEP\s*\\?_\s*(\d+|n\b)", re.I,
)


def pieces(pair, text):
    """Yield (literal from source, content). Never interpret model text as TeX."""
    tokens = pair.protected
    # Atomic math and citations can move. Keep style delimiters only when
    # balanced in source order, so a lost brace never swallows the next section.
    wrappers = [i for i, token in enumerate(tokens)
                if token == "}" or token.endswith("{") and token != r"\{"
                or re.fullmatch(r"\{\\[A-Za-z]+\s+", token)]
    wrapper_set = set(wrappers)
    index = {str(i): i for i in range(len(tokens))}
    # A booktabs/table rule or leading indentation must precede the cell content.
    fixed = set()
    for i, token in enumerate(tokens):
        if not (
            token.startswith((r"\specialrule{", r"\Xhline{", r"\hlineB{", r"\rowcolor", r"\cellcolor", r"\noalign{", r"\rule{", r"\hspace"))
            or token in (r"\;", r"\,", r"\:", r"\quad", r"\qquad", r"\hline", r"\shline", r"\whline", r"\bhline", r"\thickhline", r"\thinhline", r"\hdashline", r"\toprule", r"\midrule", r"\bottomrule")
        ):
            break
        if not pair.prompt.startswith("".join(f"⟦KEEP_{k}⟧" for k in range(i + 1))):
            break
        yield True, token
        fixed.add(i)
    seen = set(fixed)
    parts = []
    pos = 0
    # Older local replies occasionally repeated the example marker verbatim.
    # Recover the position only if there is a single possible source token.
    if "⟦KEEP_数字⟧" in text and tokens:
        present = {m[1] or m[2] for m in _MARK.finditer(text)}
        missing = set(index) - present
        number = missing.pop() if len(missing) == 1 else "n"
        text = text.replace("⟦KEEP_数字⟧", f"⟦KEEP_{number}⟧")
    for match in _MARK.finditer(text):
        parts.append(text[pos:match.start()])
        pos = match.end()
        i = index.get(match[1] or match[2])
        if i is not None and i not in seen:
            parts.append(i)
            seen.add(i)
    parts.append(text[pos:])
    intact = [i for i in parts if i in wrapper_set] == wrappers
    for part in parts:
        if isinstance(part, str):
            if part:
                yield False, part
        elif intact or part not in wrapper_set:
            yield True, tokens[part]
    # Keep lost math and references visible without guessing their place in a sentence.
    for i, token in enumerate(tokens):
        if i not in seen and i not in wrapper_set:
            yield False, " "
            yield True, token
