"""Request-level table policy.

An explicit mode is kept. A missing mode stays on the engine's own table path,
including when table text translation is requested. The plugin sends ``fixed``
only with the prettier-tables option, and ``preserve`` when that translation
is off. OCR and the Windows executable do not use the adapter.
"""

TABLE_MODES = ("preserve", "fixed")


def parse_table_mode(value):
    if value is None or value == "":
        return None
    if value not in TABLE_MODES:
        raise ValueError(
            "Unsupported tableMode. Available modes: preserve, fixed. "
            "Adaptive table layout is not implemented yet."
        )
    return value


def resolve_table_mode(value, *, translate_table_text, engine):
    """Return ``(mode, inferred)``.

    ``inferred`` stays false. Cell-stable layout is only an explicit ``fixed``
    request. Turning table text on without a mode must not select it.
    """
    del translate_table_text, engine
    return parse_table_mode(value), False


def runnable_table_mode(mode, *, translate_table_text, adapter_available):
    """Keep source table glyphs only where the adapter can run.

    Forced OCR and the Windows executable cannot load it. They drop
    ``preserve`` and leave the experimental table reflow off, instead of
    translating the table or failing the job.
    """
    if mode == "preserve" and not adapter_available:
        return None, False
    return mode, translate_table_text


def validate_table_runtime(mode, *, engine, winexe=False):
    if mode is None:
        return
    if engine != "pdf2zh_next":
        raise ValueError("Table modes require the pdf2zh_next Python engine.")
    if winexe:
        raise ValueError(
            "Table modes require the Python engine; disable enable_winexe. "
            "The standalone executable does not support the table adapter."
        )
