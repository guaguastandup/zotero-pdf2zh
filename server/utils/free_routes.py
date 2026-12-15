"""Task-local paragraph translation routes for the Python Next runner."""
from contextlib import closing
from functools import wraps
from email.utils import parsedate_to_datetime
import html
import logging
import os
from pathlib import Path
import re
import sqlite3
import threading
import time

from utils.chat_providers import BASE, INDEX, INDEX_MODEL
from utils.hook_report import emit_marker
from utils import bing_edge

HYBRID = "hybrid-free"
GOOGLE = "google"
ROUTES = {HYBRID: "--bing", GOOGLE: "--google"}
_TOKEN = re.compile(r"""\{v[^{}\s]+\}|<style id=['"]\d+['"]>|</style>""")
_RESULT = re.compile(r'class="(?:t0|result-container)">(.*?)<', re.S)


def _route_notice(message):
    emit_marker("[Hybrid Free] " + message)
    if os.environ.get("ZOTERO_NATIVE_CONSOLE") == "1":
        # pdf2zh_next forwards worker log records to its own Rich console.
        logging.getLogger(__name__).info("Hybrid Free · %s", message)


def _retry_after(response):
    value = response.headers.get("Retry-After", "")
    try:
        if value.isdecimal() and len(value) <= 12:
            return float(value)
        return max(0, parsedate_to_datetime(value).timestamp() - time.time())
    except (ValueError, TypeError, OverflowError, OSError):
        return 0


class Gate:
    """Serialize reservations, never HTTP. No paper text, URLs or keys on disk."""

    def __init__(self, path):
        self.path = path
        path.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(path)) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS pool (
                service TEXT PRIMARY KEY, next REAL DEFAULT 0, until REAL DEFAULT 0,
                failures INTEGER DEFAULT 0, generation INTEGER DEFAULT 0, reason TEXT DEFAULT '')""")

    def acquire(self, service, qps, *, primary=False):
        while True:
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("INSERT OR IGNORE INTO pool(service) VALUES (?)", (service,))
                next_at, until, failures, generation, reason = db.execute(
                    "SELECT next,until,failures,generation,reason FROM pool WHERE service=?",
                    (service,)).fetchone()
                now = time.time()
                # Old versions persisted guessed 30s–30min cooldowns in "until".
                # They are not proof that this paragraph cannot be translated.
                # "next" enforces QPS and server-specified Retry-After across jobs.
                if primary and next_at - now > 30:
                    return None, reason or "HTTP-429"
                if not primary and until > now:
                    return None, reason
                delay = next_at - now
                if delay <= 0:
                    # Only one recovery probe. A killed worker cannot hold this forever.
                    db.execute("UPDATE pool SET next=?,until=? WHERE service=?",
                               (now + 1 / qps, now + 60 if failures and not primary else 0, service))
                    return generation, ""
            time.sleep(min(delay, 1))

    def finish(self, service, generation, reason="", retry_after=0):
        with closing(sqlite3.connect(self.path)) as db, db:
            if not reason:
                db.execute("UPDATE pool SET until=0, failures=0, reason='' "
                           "WHERE service=? AND generation=? AND failures>0", (service, generation))
                return
            db.execute("BEGIN IMMEDIATE")
            failures, current = db.execute(
                "SELECT failures,generation FROM pool WHERE service=?", (service,)).fetchone()
            if service == INDEX and (retry_after or reason == "HTTP-429"):
                # Back off briefly for a bare 429. Never shorten an explicit delay.
                pause = max(retry_after, (3, 6, 12)[min(2, failures)] if reason == "HTTP-429" else 0)
                db.execute("UPDATE pool SET next=max(next, ?) WHERE service=?",
                           (time.time() + pause, service))
            if current != generation:
                # A late response must never cancel a newer cooldown.
                if retry_after:
                    db.execute("UPDATE pool SET until=max(until,?) WHERE service=?",
                               (time.time() + retry_after, service))
                return
            window = (300, 900, 1800) if reason == "HTTP-429" else (30, 60, 120)
            until = time.time() + max(retry_after, window[min(2, failures)])
            db.execute("UPDATE pool SET failures=failures+1, generation=generation+1, "
                       "until=?,reason=? WHERE service=?", (until, reason, service))


def _shared_gate():
    return Gate(Path(__file__).resolve().parents[1] / "logs" / "hybrid.sqlite3")


def limit_index_client(client):
    """Keep the ordinary Index LLM path (including glossary and JSON) single-provider."""
    from openai import RateLimitError
    gate = _shared_gate()
    resource = client.chat.completions
    create = resource.create

    @wraps(create)
    def limited(*args, **kwargs):
        ticket, reason = gate.acquire(INDEX, 5)
        if ticket is None:
            value = {"timeout": "ReadTimeout", "network": "APIConnectionError"}.get(reason, reason.replace("HTTP-", "HTTP "))
            raise RuntimeError("Bilibili cooldown: " + value)
        try:
            result = create(*args, **kwargs)
        except RateLimitError as exc:
            gate.finish(INDEX, ticket, "HTTP-429", _retry_after(exc.response))
            # Avoid Next retrying the identical rate-limited request 100 times.
            raise RuntimeError("Bilibili HTTP 429: " + str(exc)) from exc
        except Exception:
            gate.finish(INDEX, ticket)
            raise
        gate.finish(INDEX, ticket)
        return result

    resource.create = limited


class InvalidResult(ValueError):
    pass


def _validate(source, result, translator):
    if not isinstance(result, str) or not result.strip() or _TOKEN.findall(source) != _TOKEN.findall(result):
        raise InvalidResult("empty translation or damaged placeholders")
    src = (translator.lang_in or "auto").lower().split("-")[0]
    dst = (translator.lang_out or "").lower().split("-")[0]
    prose = _TOKEN.sub(" ", source)
    words = re.findall(r"[A-Za-z]{2,}", prose)
    if src != dst and len(words) >= 5 and any(w.islower() for w in words):
        clean = _TOKEN.sub(" ", result)
        if " ".join(prose.split()).casefold() == " ".join(clean.split()).casefold():
            raise InvalidResult("source paragraph returned unchanged")
        if dst == "zh" and not re.search(r"[\u3400-\u9fff]", clean):
            raise InvalidResult("missing Chinese translation")
        if dst == "zh":
            # A provider can translate the first sentence and echo the rest.
            for sentence in re.split(r"(?<=[.!?])\s+", prose.strip()):
                if len(sentence.split()) >= 7 and sentence.strip() in clean:
                    raise InvalidResult("untranslated sentence")
    return result.strip()


def _index(translator, text, timeout=(6, 30)):
    # Plain paragraphs only. Do not send an LLM prompt or batch JSON to Bing.
    target = {"zh-Hans": "zh-CN", "zh-Hant": "zh-TW"}.get(translator.lang_out, translator.lang_out)
    response = translator.session.post(
        BASE[INDEX] + "/chat/completions",
        headers={"Authorization": "Bearer index", "User-Agent": "Index-Translate-Client/1.0"},
        json=dict(model=INDEX_MODEL, temperature=0, max_tokens=4096, stream=False,
                  chat_template_kwargs={"enable_thinking": False},
                  messages=[{"role": "user", "content":
                             f"Translate into {target}. Return only the translation. "
                             "Preserve placeholders and style tags exactly.\n\n" + text}]),
        timeout=timeout, allow_redirects=False)
    return _chat_result(response, "Bilibili")


def _chat_result(response, label):
    response.raise_for_status()
    if response.status_code != 200:
        raise InvalidResult("unexpected status")
    try:
        choice = response.json()["choices"][0]
        if choice.get("finish_reason") == "content_filter" or choice["message"].get("refusal"):
            raise RuntimeError(label + " content_filter")
        if choice.get("finish_reason") not in (None, "stop"):
            raise InvalidResult("incomplete translation")
        return choice["message"]["content"]
    except (KeyError, IndexError, TypeError, AttributeError, ValueError) as exc:
        raise InvalidResult("invalid chat response") from exc


class Hybrid:
    def __init__(self, gate):
        self.gate = gate
        self.timeouts = 0
        self.lock = threading.Lock()
        self.last = None
        self.counts = {INDEX: 0, "bing-edge": 0, "unresolved": 0}

    def report(self):
        with self.lock:
            c = self.counts
            if sum(c.values()):
                _route_notice(f"totals Bilibili={c[INDEX]} "
                              f"Bing={c['bing-edge']} unresolved={c['unresolved']}")

    def _edge(self, translator, text):
        # Some Edge responses echo all or part of a paragraph. Try the individual
        # sentences once, without splitting styled spans or retrying HTTP errors.
        try:
            return _validate(text, bing_edge.translate(translator, text), translator)
        except (InvalidResult, bing_edge.InvalidResponse):
            parts = re.split(r"(?<=[.!?])\s+(?=[A-Z])", text.strip())
            if not 2 <= len(parts) <= 4 or _TOKEN.search(text):
                raise
            results = []
            for part in parts:
                ticket, _ = self.gate.acquire("bing-edge", 2)
                if ticket is None:
                    raise InvalidResult("Bing unavailable")
                value = _validate(part, bing_edge.translate(translator, part), translator)
                if value == part and len(part.split()) >= 3:
                    raise InvalidResult("untranslated sentence")
                results.append(value)
            return " ".join(results)

    def translate(self, translator, text):
        import requests
        if not text.strip():
            return text
        errors = []
        with self.lock:
            timeout = (2, 5) if self.timeouts >= 2 else (6, 30)
        gate = self.gate
        for service, qps in ((INDEX, 3), ("bing-edge", 2)):
            ticket, reason = gate.acquire(service, qps, primary=service == INDEX)
            if ticket is None:
                errors.append(reason)
                continue
            retry = 0
            try:
                if service == INDEX:
                    candidate = _index(translator, text, timeout)
                    with self.lock:
                        self.timeouts = 0
                else:
                    candidate = self._edge(translator, text)
                result = _validate(text, candidate, translator)
            except requests.HTTPError as error:
                status = error.response.status_code
                reason = f"HTTP-{status}"
                retry = _retry_after(error.response)
                if status not in (408, 429) and not 500 <= status < 600:
                    # No automatic forwarding on an explicit refusal.
                    gate.finish(service, ticket)
                    with self.lock:
                        self.counts["unresolved"] += 1
                    raise RuntimeError(f"Hybrid Free {service} HTTP {status}") from None
            except requests.Timeout:
                if service == INDEX:
                    with self.lock:
                        self.timeouts += 1
                reason = "timeout"
            except requests.ConnectionError:
                reason = "network"
            except (InvalidResult, bing_edge.InvalidResponse):
                reason = "invalid"
                # A single malformed paragraph need not disable the service for every job.
                gate.finish(service, ticket)
                errors.append(reason)
                continue
            except RuntimeError:
                # Explicit content refusal: no further provider receives the text.
                gate.finish(service, ticket)
                with self.lock:
                    self.counts["unresolved"] += 1
                raise
            else:
                gate.finish(service, ticket)
                with self.lock:
                    self.counts[service] += 1
                    state = (service, tuple(errors))
                    if state != self.last:
                        if errors:
                            _route_notice(f"Bilibili {errors[0]} -> Bing (Edge)")
                        else:
                            _route_notice("Bilibili ready")
                        self.last = state
                return result
            gate.finish(service, ticket, reason, retry)
            errors.append(reason)
        detail = f"Bilibili={errors[0]} Bing={errors[-1]}"
        with self.lock:
            self.counts["unresolved"] += 1
            if self.last != detail:
                _route_notice("unavailable " + detail)
                self.last = detail
        raise RuntimeError("HybridFreeUnavailable " + detail)


def _google(translator, text, rate_limit_params=None):
    """Keep the upstream mobile endpoint. Bound waits and never log query text."""
    import requests
    from pdf2zh_next.translator.translator_impl.google import remove_control_characters
    if not text.strip():
        return text
    parts = []
    for offset in range(0, len(text), 5000):
        if offset:
            translator.rate_limiter.wait(rate_limit_params)
        for attempt in range(2):
            try:
                r = translator.session.get(translator.endpoint,
                    params={"tl": translator.lang_out, "sl": translator.lang_in,
                            "q": text[offset:offset + 5000]},
                    headers=translator.headers, timeout=(6, 30))
            except (requests.Timeout, requests.ConnectionError) as exc:
                if not attempt:
                    time.sleep(1)
                    continue
                category = "ReadTimeout" if isinstance(exc, requests.Timeout) else "APIConnectionError"
                raise RuntimeError("Google " + category) from None
            if r.status_code >= 500 and not attempt:
                time.sleep(1)
                continue
            if r.status_code != 200:
                raise RuntimeError(f"Google HTTP {r.status_code}")
            match = _RESULT.search(r.text)
            result = remove_control_characters(html.unescape(match[1])) if match else ""
            if not result.strip():
                raise RuntimeError("GoogleInvalidResponse: no translated text")
            parts.append(result)
            break
    return " ".join(parts)


def install(route):
    if route == HYBRID:
        from pdf2zh_next.translator.translator_impl.bing import BingTranslator as cls
        pool = Hybrid(_shared_gate())
        # The upstream CLI calls this adapter "Bing" before sending any request.
        # Clarify just those two records, leaving Rich and real network errors alone.
        def label(record):
            if record.getMessage() in ("Using translation engine: Bing", "Using Bing translator"):
                record.msg = "Hybrid Free: Bilibili first (Bing adapter)"
                record.args = ()
            return True

        loggers = [logging.getLogger("pdf2zh_next." + name)
                   for name in ("config.model", "translator.utils")]
        for logger in loggers:
            logger.addFilter(label)

        def translate(self, text, rate_limit_params=None):
            return pool.translate(self, text)
    elif route == GOOGLE:
        from pdf2zh_next.translator.translator_impl.google import GoogleTranslator as cls
        translate = _google
    else:
        raise ValueError("Unknown free route")
    original = cls.name, cls.do_translate
    # Do not serve old Bing-dominated cache entries for this new route.
    cls.name = "hybrid-v2" if route == HYBRID else route
    cls.do_translate = translate

    def restore():
        cls.name, cls.do_translate = original
        if route == HYBRID:
            for logger in loggers:
                logger.removeFilter(label)
            pool.report()
    return restore
