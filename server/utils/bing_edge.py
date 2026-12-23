"""Microsoft Edge route for both PDF engines. Never switch on HTTP errors."""
from contextlib import contextmanager
import threading

FLAG = "--zotero-bing-edge"
LEGACY_FLAG = "--zotero-legacy-bing-edge"
ENDPOINT = "https://edge.microsoft.com/translate/translatetext"
_REQUEST_CONTEXT = threading.local()


class InvalidResponse(RuntimeError):
    pass


@contextmanager
def request_options(*, timeout=None, session=None):
    """Apply per-call timeout/session overrides on the current thread."""
    prev_timeout = getattr(_REQUEST_CONTEXT, "timeout", None)
    prev_session = getattr(_REQUEST_CONTEXT, "session", None)
    _REQUEST_CONTEXT.timeout = timeout
    _REQUEST_CONTEXT.session = session
    try:
        yield
    finally:
        _REQUEST_CONTEXT.timeout = prev_timeout
        _REQUEST_CONTEXT.session = prev_session


def translate(self, text, rate_limit_params=None):
    if not text.strip():
        return text
    # BaseTranslator.translate handles the limiter and cache. Do not cut the
    # tail of the paragraph or retry a refusal through a different host.
    session = getattr(_REQUEST_CONTEXT, "session", None) or self.session
    timeout = getattr(_REQUEST_CONTEXT, "timeout", None) or (6, 30)
    response = session.post(
        ENDPOINT, params={"from": self.lang_in, "to": self.lang_out,
                          "isEnterpriseClient": "false"},
        json=[text], timeout=timeout, allow_redirects=False,
    )
    response.raise_for_status()
    try:
        result = response.json()[0]["translations"][0]["text"]
        if response.status_code == 200 and isinstance(result, str) and result.strip():
            return result
    except (ValueError, TypeError, KeyError, IndexError):
        pass
    raise InvalidResponse("BingEdgeInvalidResponse: no translated text")


def install_bing_edge():
    from pdf2zh_next.translator.translator_impl.bing import BingTranslator

    original = BingTranslator.do_translate, BingTranslator.name
    BingTranslator.do_translate = translate
    BingTranslator.name = "bing-edge"

    def restore():
        BingTranslator.do_translate, BingTranslator.name = original

    return restore


def legacy_main():
    from pdf2zh.pdf2zh import main
    from pdf2zh.translator import BingTranslator

    # 1.x looks up translators by class.name. Keep "bing" for selection,
    # but never reuse cached (potentially truncated) web translations.
    original = BingTranslator.__init__

    def init(self, *args, **kwargs):
        original(self, *args, **kwargs)
        self.cache.add_params("endpoint", ENDPOINT)

    BingTranslator.__init__ = init
    BingTranslator.do_translate = translate
    return main()


if __name__ == "__main__":
    raise SystemExit(legacy_main())
