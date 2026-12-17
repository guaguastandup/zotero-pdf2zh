"""Opt-in, document-scoped reference skipping for validated BabelDOC runtimes.

Never patch installed package files. Reference paragraphs remain in the PDF;
only LLM translation and automatic terminology extraction skip them.
"""

from __future__ import annotations

import copy
import logging
from utils.hook_report import emit_marker, record as report_effect
import re
from importlib.metadata import PackageNotFoundError, version

logger = logging.getLogger(__name__)
SUPPORTED_PAIRS = {("2.9.0", "0.6.4"), ("2.10.2", "0.7.1"), ("2.10.2", "0.8.2")}

REFERENCE_HEADINGS = {
    "references", "reference list", "bibliography", "works cited",
    "literature cited", "references cited", "cited literature",
    "references and notes", "further reading", "参考文献",
}
POST_REFERENCE_HEADINGS = {
    "appendix", "appendices", "online appendix", "web appendix",
    "supplement", "supplementary material", "supplementary materials",
    "supplementary information", "supporting information",
    "data availability", "data availability statement",
    "acknowledgments", "acknowledgements", "author contributions",
    "funding", "conflict of interest", "conflicts of interest",
    "competing interests", "figure legends", "figure captions",
    "table captions",
}
NOISE_LABELS = {"header", "footer", "page", "page number", "abandon"}
HEADING_LABELS = {
    "title", "heading", "section", "section heading", "section title",
    "chapter title", "chapter heading",
}
CAPTION_LABELS = {"table caption", "figure caption", "image caption"}


def policy_supported() -> bool:
    """Fail closed when upstream private APIs have not been checked."""
    try:
        from packaging.version import Version

        pair = (str(Version(version("pdf2zh-next"))),
                str(Version(version("BabelDOC"))))
        return pair in SUPPORTED_PAIRS
    except (PackageNotFoundError, ValueError, ImportError):
        return False


def warn_native_fallback() -> None:
    logger.warning(
        "参考文献跳过仅验证 pdf2zh-next 2.9.0/BabelDOC 0.6.4 和 2.10.2/(0.7.1、0.8.2)；"
        "当前环境未经验证，本次使用原生翻译（不会修改安装的引擎）。",
    )
    # 短标记单独发给 Server, 用于更新任务消息, 用户在 Zotero 里就能
    # 看到"为什么开关没生效"; 长日志会被 rich 按终端宽度折行, 不能当信号。
    report_effect("references", "native")
    emit_marker("[ZOTERO:REF-SKIP] native")


def _normalize(text: str) -> str:
    text = re.sub(r"\s+", " ", str(text or "")).strip().casefold()
    text = re.sub(r"^(?:section\s+)?\d+(?:\.\d+)*[.)]?\s+", "", text)
    return text.strip(" .:：;；-–—_")


def _label(paragraph) -> str:
    return re.sub(
        r"[\s_-]+", " ",
        str(getattr(paragraph, "layout_label", "") or "").lower().strip(),
    )


def _text(paragraph) -> str:
    return str(getattr(paragraph, "unicode", "") or "").strip()


def _noise(paragraph) -> bool:
    text = _text(paragraph)
    return (
        not text
        or _label(paragraph) in NOISE_LABELS
        or bool(re.fullmatch(r"\d{1,4}|[ivxlcdm]{1,7}", text, re.I))
    )


_AUTHOR_YEAR = re.compile(
    r"(?i)^(?:[A-Z][A-Za-z'-]+,\s*(?:[A-Z]\.){1,3}"
    r"|[A-Z][A-Za-z'-]+\s+et\s+al\."
    r"|[A-Z][A-Za-z'-]+\s+and\s+[A-Z][A-Za-z'-]+)"
    r".{0,90}\b(?:19|20)\d{2}[a-z]?\b"
)


# e.g. "T. Abramovich, M. Ashkenazi, ..." where year/DOI may be on
# a different line. Require two author names, not a single prose initial.
_INITIAL_AUTHOR = r"(?:[A-Z]\.[ -]*){1,4}[A-Z][\w’'-]+"
_INITIAL_LIST = re.compile(rf"^{_INITIAL_AUTHOR},\s+(?:and\s+)?{_INITIAL_AUTHOR}(?=[,.]|$)")


def _citation_like(text: str) -> bool:
    text = str(text or "").strip()
    return bool(
        # Numbered bibliography records.
        re.match(r"^(?:\[\s*\d{1,4}\s*\]|\d{1,4}[.)])\s+", text)
        # Strong bibliography-specific identifiers.
        or re.search(r"(?:doi\.org/|doi:\s*10\.|arxiv:\s*\d)", text, re.I)
        # An author-year style entry, NOT arbitrary prose mentioning 2024.
        or _INITIAL_LIST.match(text)
        or _AUTHOR_YEAR.search(text)
    )

def _is_reference_heading(paragraph) -> bool:
    return (
        _label(paragraph) not in NOISE_LABELS
        and _normalize(_text(paragraph)) in REFERENCE_HEADINGS
    )


# 裸数字开头的列表条目("1. ..." / "3) ..."): 与编号制文献条目同形,
# 但也可能是无标题附录的枚举段。方括号 "[3]" 起段几乎只属于文献。
_BARE_NUMBERED_START_RE = re.compile(r"^\d{1,4}[.)]\s")

# 文献条目组内应携带的元数据信号: 年份/doi/arXiv/ISBN/出处/页码/链接。
# 枚举散文("1. We first describe ...")整组都不会命中其中任何一项。
_ENTRY_META_RE = re.compile(
    r"(?:\b(?:19|20)\d{2}\b|doi|arxiv|isbn|issn|pp\.|\bpages\b|"
    r"proceedings|https?://)",
    re.I,
)


def _enumerated_prose_page(texts) -> bool:
    """判断一页是否为"无文献元数据的裸数字枚举散文页"。

    真编号文献条目几乎必带年份/doi/出处; 无标题附录的枚举段不带。
    页内 >= 2 组裸数字条目且全部无元数据 -> 判为散文页退出文献区。
    误判的失败方向是"多翻译"(可见、无损失), 不是吞内容。
    """
    groups = meta_groups = 0
    in_group = False
    has_meta = False
    for text in texts:
        text = str(text or "")
        if _BARE_NUMBERED_START_RE.match(text):
            if in_group:
                groups += 1
                meta_groups += 1 if has_meta else 0
            in_group = True
            has_meta = bool(_ENTRY_META_RE.search(text))
        elif in_group:
            has_meta = has_meta or bool(_ENTRY_META_RE.search(text))
    if in_group:
        groups += 1
        meta_groups += 1 if has_meta else 0
    return groups >= 2 and meta_groups == 0


# 证据专用: 文献条目"开头"的强形态(编号制/作者-年份/作者名, 姓氏, 逗号)。
# 比 _citation_like 严格——后者会命中正文散文里的 doi.org/arXiv 链接,
# 而"数据集发布段/文献计量研究"类正文恰好会密集出现这类链接。
_ENTRY_START_RE = re.compile(
    r"^(?:\[\s*\d{1,4}\s*\]|\d{1,4}[.)]\s|[A-Z][\w'’\-]+,\s*[A-Z]"
    r"|[A-Z][\w'’\-]+\s+et\s+al\.)"
)


def _entry_start(text: str) -> bool:
    text = str(text or "").strip()
    return bool(_ENTRY_START_RE.match(text) or _AUTHOR_YEAR.match(text) or _INITIAL_LIST.match(text))


def _has_bibliography_evidence(pages, page_index, para_index, heading) -> bool:
    """Reject a body subsection or contents entry named 'References'.

    Require two real-looking entries near the heading. A year in free-form
    prose is not evidence; two unrelated body paragraphs should fail open.
    """
    examples = 0
    examined = 0
    non_entries = 0
    for page in pages[page_index:]:
        start = para_index + 1 if page is pages[page_index] else 0
        for paragraph in getattr(page, "pdf_paragraph", ())[start:]:
            if _noise(paragraph):
                continue
            text = _text(paragraph)
            if _normalize(text) in POST_REFERENCE_HEADINGS:
                return False
            if _label(paragraph) in HEADING_LABELS and not _citation_like(text):
                return False
            if _entry_start(text):
                examples += 1
                if examples >= 2:
                    return True
            elif not re.match(r"^[a-z0-9&\"'(\[]", text):
                # 0.7.1 的 _records 会把长条目切成续行碎片(小写/数字/URL
                # 开头), 它们属于同一文献, 不应消耗非条目预算——否则以
                # 页尾开头、含脚注/页码杂音的文献列表会被误拒。
                non_entries += 1
                if non_entries > 2:
                    return False
            examined += 1
            if examined >= 10:
                return False
    return False

def _exit_reference(paragraph, first_meaningful: bool, new_page: bool) -> bool:
    text = _normalize(_text(paragraph))
    label = _label(paragraph)
    if text in POST_REFERENCE_HEADINGS:
        return True
    if re.match(
        r"^(?:appendix|online appendix|web appendix|supplementary|"
        r"supplement|supporting information)\s+[a-z0-9](?:[.:\s]|$)",
        text,
    ) and len(text) < 100:
        return True
    # Common NeurIPS appendix format on the SAME page as the references:
    # "A. Proof of Theorem 1", "B Experimental Details", "A.1 Further Ablations".
    # Require a heading-like layout label to avoid matching author initials.
    if label in HEADING_LABELS and len(text) <= 100 and re.match(
        r"^[a-z](?:(?:\.\d+){1,3})?[.)]?\s+[a-z][a-z0-9\s,:()\-]{3,}$", text
    ):
        return True
    if new_page and first_meaningful and not _citation_like(_text(paragraph)):
        return label in HEADING_LABELS or label in CAPTION_LABELS
    return False


def _skip_ratio(pages, skipped, total_count):
    """被跳过内容占全文有效排版的物理高度比。

    0.7.1 的 _records 会把一条长文献切成 2-4 个碎片, 段数占比被碎片
    虚高(综述类论文文献区可达 40%+ 而被保险丝误杀)。垂直面积不随
    切分方式变化, 是稳定的度量; 无 bounds 的旧路径退回段数占比。
    """
    total_h = skip_h = 0.0
    saw_bounds = False
    for page in pages:
        for para in getattr(page, "pdf_paragraph", ()):
            if getattr(para, "debug_id", None) is None or _noise(para):
                continue
            height = 1.0
            lines = getattr(para, "lines", None)
            if lines:
                try:
                    height = float(sum(b[3] - b[1] for b in lines))
                    saw_bounds = True
                except Exception:
                    height = 1.0
            total_h += height
            if id(para) in skipped:
                skip_h += height
    if not saw_bounds:
        return len(skipped) / max(1, total_count)
    return skip_h / max(1e-9, total_h)


def find_reference_paragraph_ids(document) -> frozenset[int]:
    """Detect bibliography entries without page-ratio assumptions.

    Only a standalone References heading followed by >=2 citation-like
    entries activates the skip. Ambiguous documents fail open.
    """
    pages = list(getattr(document, "page", ()) or ())
    skipped: set[int] = set()
    in_references = False
    start_page = -1
    sections = 0
    for page_index, page in enumerate(pages):
        # 页级续判: 文献条目的开头形态千变万化(作者前置/缩写前置/机构名/
        # 编号[40]/数字), 逐形态匹配是无底洞; 引用标识密度(arXiv/doi/编号/
        # 作者-年份)才是稳定信号。新页引用密度不足即退出文献区; 空白页
        # 无法判断, 保持现状。
        if in_references and page_index > start_page:
            valid = [
                para
                for para in getattr(page, "pdf_paragraph", ()) or ()
                if not _noise(para)
            ]
            if valid:
                # 无标题的编号列表附录与裸数字文献条目同形, 密度判据对它
                # 失效(编号开头本身就是 citation-like)。整组都无文献
                # 元数据的散文枚举页直接退出; 方括号 [n] 开头不受此查
                # (正文几乎没有以 [n] 起段的写法)。
                if _enumerated_prose_page(_text(para) for para in valid):
                    in_references = False
                else:
                    # 占比判据: 文献页的引用标识碎片占绝对多数(实测 31%-100%),
                    # 附录/正文页 <15%。占比对页大小与碎片切分方式都不敏感。
                    # Wrapped entries can have many non-citation continuation
                    # fragments. Two distinct entry starts still establish a
                    # bibliography. Only count starts that are themselves
                    # citation-like ("[3] ...", "Peng, S. (2025) ..."): prose
                    # openings such as author-contribution lists ("Chen, L.
                    # designed ...") share the shape but are not evidence.
                    cites = sum(
                        1 for para in valid if _citation_like(_text(para))
                    )
                    entry_starts = sum(
                        1 for para in valid
                        if _entry_start(_text(para)) and _citation_like(_text(para))
                    )
                    if cites / len(valid) < 0.3 and entry_starts < 2:
                        in_references = False

        meaningful_count = 0
        for paragraph_index, paragraph in enumerate(
            getattr(page, "pdf_paragraph", ()) or ()
        ):
            first_meaningful = meaningful_count == 0
            if not _noise(paragraph):
                meaningful_count += 1
            else:
                continue

            if not in_references:
                if (
                    _is_reference_heading(paragraph)
                    and _has_bibliography_evidence(
                        pages, page_index, paragraph_index, paragraph
                    )
                ):
                    in_references = True
                    start_page = page_index
                    sections += 1
                # The References heading itself is still translated.
                continue

            if _exit_reference(
                paragraph,
                first_meaningful=first_meaningful,
                new_page=page_index > start_page,
            ):
                in_references = False
                continue

            # Only real text with a debug ID would enter the normal translator.
            if getattr(paragraph, "debug_id", None) is not None:
                skipped.add(id(paragraph))

    # Final fail-open safeguard: large "reference" regions are likely body
    # paragraphs or an undetected appendix. Short papers with a very large
    # bibliography may skip less, but will never silently lose translation.
    total = sum(
        1 for page in pages
        for para in getattr(page, "pdf_paragraph", ())
        if getattr(para, "debug_id", None) is not None and not _noise(para)
    )
    if total:
        ratio = _skip_ratio(pages, skipped, total)
        if ratio > 0.40:
            logger.warning(
                "Reference Skip: suspected false positive "
                "(%.0f%% of layout height, %s/%s fragments); "
                "preserving native translation for this document",
                ratio * 100, len(skipped), total,
            )
            report_effect("references", "fuse")
            emit_marker("[ZOTERO:REF-SKIP] fuse")
            return frozenset()
    logger.info(
        "Reference Skip: %s section(s), %s paragraph(s) preserved",
        sections, len(skipped),
    )
    # 只在真的保留了段落时上报; 空集(无参考文献/已被保险丝拦下)无需打扰用户。
    report_effect("references", "applied" if skipped else "none", count=len(skipped))
    if skipped:
        emit_marker(f"[ZOTERO:REF-SKIP] ok:{len(skipped)}")
    elif not sections:
        # 用户明确开启了跳过却一个标题都没识别到: 静默会让用户以为开关
        # 坏了(实际是本篇样式不匹配)。给一条可操作的提示。
        emit_marker("[ZOTERO:REF-SKIP] none")
    return frozenset(skipped)


def _plan_for(document) -> frozenset[int]:
    """Share one decision between terminology and translation for a document."""
    previous = getattr(document, "_zotero_reference_skip_ids", None)
    if previous is not None:
        return previous
    ids = find_reference_paragraph_ids(document)
    try:
        document._zotero_reference_skip_ids = ids
    except (AttributeError, TypeError):
        pass  # Some IL implementations may forbid extra attributes.
    return ids


# BabelDOC 0.6.4 的 Page 是 __slots__ 类, 禁止挂任意属性; 用进程内 id 映射代替。
# runner 每次翻译都起新进程, 映射随进程结束释放, 不会累积。
_REAL_PAGE_BY_ID: dict[int, object] = {}


def _real_page_of(page):
    return _REAL_PAGE_BY_ID.get(id(page), page)


def _page_without(page, skipped):
    view = copy.copy(page)
    # Nested table-page views keep a pointer to the original Document page.
    _REAL_PAGE_BY_ID[id(view)] = _real_page_of(page)
    view.pdf_paragraph = [
        paragraph for paragraph in page.pdf_paragraph
        if id(paragraph) not in skipped
    ]
    return view


class _RealPageExecutor:
    """Preserve the actual PDF page in queued translation/fallback tasks."""

    def __init__(self, executor, page, source=None):
        self.executor = executor
        self.page = page
        self.source = source

    def submit(self, function, batch, *args, **kwargs):
        if hasattr(batch, "pages"):
            batch.pages = [self.page] * len(batch.paragraphs)
        elif self.source is not None and args and args[0] is self.source:
            # Non-LLM ILTranslator passes a paragraph and then a Page.
            args = (self.page, *args[1:])
        return self.executor.submit(function, batch, *args, **kwargs)


def install_reference_skip_policy():
    """Install process-local hooks; caller must invoke the returned restore."""
    if not policy_supported():
        warn_native_fallback()
        return lambda: None

    from packaging.version import Version
    if Version(version("BabelDOC")) in {Version("0.7.1"), Version("0.8.2")}:
        from utils.reference_layout import install_reference_layout_policy
        return install_reference_layout_policy()

    from babeldoc.format.pdf.document_il.midend.il_translator_llm_only import (
        ILTranslatorLLMOnly,
    )
    from babeldoc.format.pdf.document_il.midend.automatic_term_extractor import (
        AutomaticTermExtractor,
    )
    from babeldoc.format.pdf.document_il.midend.il_translator import ILTranslator

    original_plain_translate = ILTranslator.translate
    original_plain_page = ILTranslator.process_page
    original_translate = ILTranslatorLLMOnly.translate
    original_page = ILTranslatorLLMOnly.process_page
    original_should = ILTranslatorLLMOnly._should_translate_paragraph
    original_term_run = AutomaticTermExtractor.procress
    original_term_page = AutomaticTermExtractor.process_page

    def translate(translator, docs):
        translator._zotero_reference_skip_ids = _plan_for(docs)
        try:
            return original_translate(translator, docs)
        finally:
            translator.__dict__.pop("_zotero_reference_skip_ids", None)

    def should_translate(translator, paragraph, *args, **kwargs):
        if id(paragraph) in getattr(
            translator, "_zotero_reference_skip_ids", ()
        ):
            return False
        return original_should(translator, paragraph, *args, **kwargs)

    def process_page(
        translator, page, executor, pbar=None, tracker=None,
        executor2=None, translated_ids=None,
    ):
        skip_ids = getattr(translator, "_zotero_reference_skip_ids", ())
        to_skip = [
            p for p in page.pdf_paragraph
            if id(p) in skip_ids
        ]
        if not to_skip:
            return original_page(
                translator, page, executor, pbar, tracker, executor2, translated_ids
            )
        if translated_ids is not None:
            fresh = [
                p for p in to_skip if id(p) not in translated_ids
                and p.debug_id is not None and p.unicode is not None
            ]
            translated_ids.update(id(p) for p in to_skip)
        else:
            fresh = [
                p for p in to_skip if p.debug_id is not None and p.unicode is not None
            ]
        if pbar is not None and fresh:
            pbar.advance(len(fresh))
        return original_page(
            translator, _page_without(page, skip_ids),
            _RealPageExecutor(executor, _real_page_of(page)),
            pbar, tracker, executor2,
            translated_ids,
        )

    def plain_translate(translator, docs):
        translator._zotero_reference_skip_ids = _plan_for(docs)
        try:
            return original_plain_translate(translator, docs)
        finally:
            translator.__dict__.pop("_zotero_reference_skip_ids", None)

    def plain_page(translator, page, executor, pbar=None, tracker=None):
        skip_ids = getattr(translator, "_zotero_reference_skip_ids", ())
        to_skip = [p for p in page.pdf_paragraph if id(p) in skip_ids]
        if not to_skip:
            return original_plain_page(translator, page, executor, pbar, tracker)
        if pbar is not None:
            pbar.advance(len(to_skip))
        view = _page_without(page, skip_ids)
        return original_plain_page(
            translator, view,
            _RealPageExecutor(
                executor, _real_page_of(page), source=view
            ),
            pbar, tracker,
        )

    def term_run(extractor, docs):
        extractor._zotero_reference_skip_ids = _plan_for(docs)
        try:
            return original_term_run(extractor, docs)
        finally:
            extractor.__dict__.pop("_zotero_reference_skip_ids", None)

    def term_page(extractor, page, executor, pbar=None, tracker=None):
        skip_ids = getattr(extractor, "_zotero_reference_skip_ids", ())
        to_skip = [
            p for p in page.pdf_paragraph if id(p) in skip_ids
        ]
        if not to_skip:
            return original_term_page(extractor, page, executor, pbar, tracker)
        if pbar is not None:
            pbar.advance(len(to_skip))
        return original_term_page(
            extractor, _page_without(page, skip_ids), executor, pbar, tracker
        )

    ILTranslator.translate = plain_translate
    ILTranslator.process_page = plain_page
    ILTranslatorLLMOnly.translate = translate
    ILTranslatorLLMOnly._should_translate_paragraph = should_translate
    ILTranslatorLLMOnly.process_page = process_page
    AutomaticTermExtractor.procress = term_run
    AutomaticTermExtractor.process_page = term_page

    def restore():
        ILTranslator.translate = original_plain_translate
        ILTranslator.process_page = original_plain_page
        ILTranslatorLLMOnly.translate = original_translate
        ILTranslatorLLMOnly._should_translate_paragraph = original_should
        ILTranslatorLLMOnly.process_page = original_page
        AutomaticTermExtractor.procress = original_term_run
        AutomaticTermExtractor.process_page = original_term_page

    return restore
