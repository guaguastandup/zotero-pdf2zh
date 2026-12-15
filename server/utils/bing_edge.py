"""Explicit Microsoft Edge route for pdf2zh-next. Never switch on HTTP errors."""

FLAG = "--zotero-bing-edge"
ENDPOINT = "https://edge.microsoft.com/translate/translatetext"


class InvalidResponse(RuntimeError):
    pass


def translate(self, text, rate_limit_params=None):
    if not text.strip():
        return text
    # BaseTranslator.translate handles the limiter and cache. Do not cut the
    # tail of the paragraph or retry a refusal through a different host.
    response = self.session.post(
        ENDPOINT, params={"from": self.lang_in, "to": self.lang_out,
                          "isEnterpriseClient": "false"},
        json=[text], timeout=(6, 30), allow_redirects=False,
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
