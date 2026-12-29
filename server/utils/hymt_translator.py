"""Hy-MT3 paragraph adapter. No cloud SDK, proxy lookup or HTTP redirects."""
import csv
import hashlib
import http.client
import json
import logging
import os
import re
import socket
import threading
import time
from collections import Counter
from pathlib import Path

# Full target names for Tencent's single-user translation prompt.
LANGUAGES = dict(item.split("=") for item in """
zh=简体中文 zh-cn=简体中文 zh-hans=简体中文 zh-tw=繁体中文 zh-tr=繁体中文 zh-hant=繁体中文 zh-hk=香港繁体中文
en=英语 it=意大利语 km=高棉语 de=德语 my=缅甸语 fr=法语 vi=越南语 fa=波斯语 pt=葡萄牙语
pt-br=巴西葡萄牙语 ms=马来语 gu=古吉拉特语 es=西班牙语 id=印尼语 ur=乌尔都语 ja=日语 tl=菲律宾语
te=泰卢固语 tr=土耳其语 hi=印地语 mr=马拉地语 ru=俄语 he=希伯来语 ar=阿拉伯语 pl=波兰语
bn=孟加拉语 ko=韩语 cs=捷克语 ta=泰米尔语 th=泰语 nl=荷兰语 uk=乌克兰语 bo=藏语 mn=西里尔蒙古语
yue=粤语 ug=维吾尔语 el=希腊语 cy=威尔士语 si=僧伽罗语 ro=罗马尼亚语 ca=加泰罗尼亚语 pa=旁遮普语
hu=匈牙利语 gl=加利西亚语 sd=信德语 bg=保加利亚语 eu=巴斯克语 as=阿萨姆语 sr=塞尔维亚语
af=南非荷兰语 or=奥里亚语 hr=克罗地亚语 lb=卢森堡语 kn=卡纳达语 sk=斯洛伐克语 mt=马耳他语
ml=马拉雅拉姆语 sl=斯洛文尼亚语 eo=世界语 sa=梵语 sq=阿尔巴尼亚语 yi=意第绪语 lo=老挝语
mk=马其顿语 hy=亚美尼亚语 jv=爪哇语 be=白俄罗斯语 ka=格鲁吉亚语 su=巽他语 lt=立陶宛语
az=阿塞拜疆语 ceb=宿务语 lv=拉脱维亚语 uz=乌兹别克语 war=瓦瑞语 et=爱沙尼亚语 ky=吉尔吉斯语
sw=斯瓦希里语 fi=芬兰语 tk=土库曼语 am=阿姆哈拉语 sv=瑞典语 tg=塔吉克语 so=索马里语
da=丹麦语 tt=鞑靼语 mg=马达加斯加语 no=挪威语 nb=挪威语 ba=巴什基尔语 ht=海地克里奥尔语
nn=新挪威语 ku=库尔德语 kk-cyrl=西里尔哈萨克语 is=冰岛语 ckb=中库尔德语 mn-cyrl=西里尔蒙古语
ga=爱尔兰语 ps=普什图语 gd=苏格兰盖尔语 ne=尼泊尔语
""".split())
FORMULA = re.compile(r"\{v\d+\}")
STYLE = re.compile(r"</?style\b[^>]*>")


def prompt(text, language, glossary):
    target = LANGUAGES[language.lower().replace("_", "-")]
    prefix = f"将以下文本翻译为{target}，注意只需要输出翻译后的结果，不要额外解释："
    if FORMULA.search(text) or STYLE.search(text):
        prefix = (f"请将以下文本准确翻译为{target}。你必须在译文中原样保留所有形如 "
                  "{v0} 的占位符和所有 <style> 标签，包括属性，不可遗漏、转义或翻译。只输出译文：")
    hints = []
    budget = 1000
    lower = text.casefold()
    for source, translation in glossary:
        if source.casefold() in lower:
            hint = f"{source} 翻译成 {translation}"
            if len(hint) <= budget:
                hints.append(hint)
                budget -= len(hint) + 1
    if hints:
        prefix = "参考下面的翻译：\n" + "\n".join(hints) + "\n请严格采用所给术语。" + prefix
    return prefix + "\n\n" + text


FIRST_TOKEN_SECONDS = 120
IDLE_SECONDS = 60


def _generation_budget(chars):
    # Long paragraphs routinely take 100+ seconds on integrated graphics.
    return min(1200, max(240, 120 + chars / 6))


def _stream(conn, body, chars):
    conn.request("POST", "/v1/chat/completions", json.dumps(body).encode(), {
        "Content-Type": "application/json", "Authorization": "Bearer " + os.environ["ZOTERO_HY_AUTH"]})
    # Retain the socket even if HTTPConnection transfers ownership to HTTPResponse.
    sock = conn.sock
    sock.settimeout(None)
    started = time.monotonic()
    deadline = started + _generation_budget(chars)
    idle = started + FIRST_TOKEN_SECONDS
    finished = threading.Event()
    expired = None

    def monitor():
        nonlocal expired
        while not finished.is_set():
            now = time.monotonic()
            remaining = min(idle, deadline) - now
            if remaining > 0:
                finished.wait(remaining)
                continue
            expired = "total deadline" if now >= deadline else "generation stalled"
            # Interrupt blocked reads and notify llama-server of the disconnect.
            try:
                sock.shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
            return

    watcher = threading.Thread(target=monitor, daemon=True)
    watcher.start()
    parts = []
    try:
        with conn.getresponse() as response:
            if response.status != 200:
                raise RuntimeError(f"Hy-MT3 local HTTP {response.status}")
            for line in response:
                if not line.startswith(b"data:"):
                    continue
                data = line[5:].strip()
                if data == b"[DONE]":
                    break
                chunk = json.loads(data)
                if "error" in chunk:
                    raise RuntimeError("Hy-MT3 stream error")
                if not chunk.get("choices"):
                    continue
                choice = chunk["choices"][0]
                token = choice.get("delta", {}).get("content")
                if token:
                    if not isinstance(token, str):
                        raise ValueError("Invalid Hy-MT3 content")
                    parts.append(token)
                    idle = time.monotonic() + IDLE_SECONDS
                if choice.get("finish_reason"):
                    if choice["finish_reason"] == "stop" and "".join(parts).strip():
                        return "".join(parts)
                    break
            raise ValueError("Hy-MT3 returned empty or truncated output")
    finally:
        finished.set()
        watcher.join()
        if expired:
            raise TimeoutError("Hy-MT3 " + expired) from None


def translate(text, language, glossary, *, check_placeholders=True):
    body = dict(model="hymt3", messages=[dict(role="user", content=prompt(text, language, glossary))],
                temperature=.7, top_p=.6, top_k=20, repeat_penalty=1.05, max_tokens=4096,
                seed=433, stream=True)
    from utils.hymt_queue import slot
    with slot(len(text)):
        conn = http.client.HTTPConnection("127.0.0.1", int(os.environ["ZOTERO_HY_PORT"]), timeout=10)
        try:
            result = _stream(conn, body, len(text))
        finally:
            conn.close()
    # Math may move with word order. Style nesting must stay intact.
    if check_placeholders and (Counter(FORMULA.findall(text)) != Counter(FORMULA.findall(result))
            or STYLE.findall(text) != STYLE.findall(result)):
        raise ValueError("Hy-MT3 changed formula or style placeholders")
    return result.strip() if check_placeholders else result


def load_glossary(path, language):
    if not path:
        return []
    target = language.lower().replace("_", "-")
    with open(path, encoding="utf-8-sig", newline="") as stream:
        return [(row["source"].strip(), row["target"].strip()) for row in csv.DictReader(stream)
                if (row.get("tgt_lng") or "").strip().lower().replace("_", "-") in ("", target)]


def install():
    from pdf2zh_next import high_level
    from pdf2zh_next.translator.base_translator import BaseTranslator
    from pdf2zh_next.translator.utils import get_rate_limiter

    failure = Path(os.environ["ZOTERO_HY_FAILURE"])
    pressure = failure.with_name("memory")
    stopped = failure.with_name("stopped")
    terminal = threading.Event()
    translated = threading.Event()
    lock = threading.Lock()

    class LocalTranslator(BaseTranslator):
        requests = 0
        last_report = 0.0

        name = "hymt3-1.8b-q8-v1"
        model = "Hy-MT3-1.8B-Q8_0"

        def do_translate(self, text, rate_limit_params=None):
            if terminal.is_set():
                raise InterruptedError("Hy-MT3 model stopped")
            started = time.monotonic()
            self.requests += 1
            try:
                if pressure.exists() or stopped.exists():
                    raise InterruptedError("Hy-MT3 model stopped")
                result = translate(text, self.lang_out, self.local_glossary)
                if not translated.is_set():
                    failure.with_name("translated").touch()
                    translated.set()
                now = time.monotonic()
                if self.requests == 1 or now - self.last_report >= 30:
                    logging.getLogger(__name__).info(
                        "Hy-MT3 #%d · %d chars · %.1fs", self.requests, len(text), now - started)
                    self.last_report = now
                return result
            except Exception as exc:
                # BabelDOC may deliberately return the original paragraph. Tell
                # the Server without storing any source text or credentials.
                with lock:
                    if not terminal.is_set():
                        failure.touch()
                        if pressure.exists() or stopped.exists() or isinstance(exc, InterruptedError):
                            terminal.set()
                            reason = "HYMT_MEMORY" if pressure.exists() else "HYMT_INFERENCE"
                            logging.getLogger(__name__).warning("[%s] Hy-MT3 local model stopped", reason)
                        else:
                            logging.getLogger(__name__).warning("Hy-MT3 local: %s", exc)
                raise

    def create(settings):
        translator = LocalTranslator(settings, get_rate_limiter(settings.translation.qps))
        translator.local_glossary = load_glossary(os.environ.get("ZOTERO_HY_CSV"), translator.lang_out)
        fingerprint = hashlib.sha256(json.dumps(translator.local_glossary).encode()).hexdigest()
        translator.add_cache_impact_parameters("glossary", fingerprint)
        return translator

    # Replace both factories in the isolated engine process. No probing an
    # unrelated OpenAI or saved term provider on a local job.
    def label(record):
        if record.getMessage() == "Using translation engine: OpenAI":
            record.msg = "Using translation engine: Hy-MT3 (local)"
            record.args = ()
        return True

    config_logger = logging.getLogger("pdf2zh_next.config.model")
    config_logger.addFilter(label)
    previous = high_level.get_translator, high_level.get_term_translator
    high_level.get_translator = high_level.get_term_translator = create

    def restore():
        config_logger.removeFilter(label)
        high_level.get_translator, high_level.get_term_translator = previous
    return restore
