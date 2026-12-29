"""Skip a second model call when the first one correctly echoed a name or title.

BabelDOC treats any unchanged paragraph longer than ten tokens as a failure
and sends it through the simple translator. On DeepSeek Flash that second
call does not translate the paper title or author lines, and it removes the
spaces between those words. Keeping the first result preserves the text and
avoids the extra request. Real sentences still fall back.
"""

from __future__ import annotations

import re

_TAG = re.compile(r"</?style\b[^>]*>|\{v\d+\}|[∗†‡*]")
_EMAIL = re.compile(r"[\w.+\-]+@[\w.\-]+\.[A-Za-z]{2,}")
_WORD = re.compile(r"[A-Za-z][A-Za-z'’\-]*")
_SENTENCE_END = (".", "?", "!", "。", "？", "！", ";", "；")


def should_keep_source_echo(text: str) -> bool:
    """True when an unchanged paragraph should not be sent to the model again."""
    cleaned = _TAG.sub(" ", text or "")
    if _EMAIL.search(cleaned):
        return True
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    if not cleaned or cleaned.endswith(_SENTENCE_END):
        return False
    words = _WORD.findall(cleaned)
    if not words or len(words) > 8:
        return False
    return all(word[:1].isupper() for word in words)


def skip_source_echo_fallback(translator, paragraph, pbar) -> bool:
    """Advance the progress bar and skip the fallback request when appropriate."""
    if not getattr(translator, "use_as_fallback", False):
        return False
    text = getattr(paragraph, "unicode", "") or ""
    if not should_keep_source_echo(text):
        return False
    if pbar is not None:
        pbar.advance()
    return True


def install_source_echo_policy():
    try:
        from babeldoc.format.pdf.document_il.midend.il_translator import ILTranslator
    except ImportError:
        # BabelDOC 0.7+/0.8+ moved translation to Rust; only 0.6.x exposes ILTranslator.
        return lambda: None

    original = ILTranslator.translate_paragraph
    if getattr(original, "_zotero_source_echo", False):
        return lambda: None

    def translate_paragraph(self, paragraph, page, pbar=None, *args, **kwargs):
        if skip_source_echo_fallback(self, paragraph, pbar):
            return None
        return original(self, paragraph, page, pbar, *args, **kwargs)

    translate_paragraph._zotero_source_echo = True
    ILTranslator.translate_paragraph = translate_paragraph

    def restore():
        ILTranslator.translate_paragraph = original

    return restore
