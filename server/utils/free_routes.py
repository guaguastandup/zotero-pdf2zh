"""Task-local paragraph translation routes for the Python Next runner."""
from contextlib import closing
from functools import wraps
from email.utils import parsedate_to_datetime
import html
import http.client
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
ROUTES = {HYBRID: "--bing", GOOGLE: "--google", "hymt-local": "--openai"}
_TOKEN = re.compile(r"""\{v[^{}\s]+\}|<style\b[^>]*>|</style>""")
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
                if primary and next_at - now > 1:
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
    if src != dst and dst == "zh" and not re.search(r"[\u3400-\u9fff]", prose):
        clean = _TOKEN.sub(" ", result)
        heading = " ".join(words).lower() in {
            "abstract", "introduction", "related work", "methods", "results", "discussion",
            "conclusion", "conclusions", "experimental results", "materials and methods",
        }
        if (heading or (len(words) >= 2 and any(w.islower() for w in words))) and not re.search(r"[\u3400-\u9fff]", clean):
            raise InvalidResult("short source returned without Chinese")
        if len(words) >= 6:
            from collections import Counter
            def figures(value):
                return Counter(re.findall(r"\d+(?:\.\d+)?", value.replace(",", "")))
            if figures(prose) - figures(clean):
                raise InvalidResult("missing numeric evidence")
            if len(words) >= 12 and len(re.findall(r"[\u3400-\u9fff]", clean)) < len(words) * .35:
                raise InvalidResult("implausibly short translation")
            for part in re.split(r"(?<=[.!?])\s+", prose.strip()):
                if len(part.split()) >= 3 and part.casefold().strip(".!?") in clean.casefold():
                    raise InvalidResult("untranslated sentence")
    if src != dst and len(words) >= 5 and any(w.islower() for w in words):
        clean = _TOKEN.sub(" ", result)
        if " ".join(prose.split()).casefold() == " ".join(clean.split()).casefold():
            raise InvalidResult("source paragraph returned unchanged")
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


GLM = "glm-4.7-flash"
LOCAL = "hymt-local"
EDGE = "bing-edge"
LABELS = {INDEX: "Bilibili", EDGE: "Bing", LOCAL: "Hy-MT3", GLM: "GLM-4.7-Flash"}
REMOTE_LIMIT = 10


def _glm(translator, text, key):
    import requests
    # Never reuse a session carrying an Authorization header for another host.
    response = requests.post(
        "https://open.bigmodel.cn/api/paas/v4/chat/completions",
        headers={"Authorization": "Bearer " + key},
        json={"model": GLM, "thinking": {"type": "disabled"}, "stream": False,
              "messages": [{"role": "user", "content":
                            f"Translate into {translator.lang_out}. Output only the complete translation. "
                            "Preserve numbers, placeholders and style tags exactly.\n\n" + text}]},
        timeout=(2, 8), allow_redirects=False)
    return _chat_result(response, "GLM-4.7-Flash")


class Hybrid:
    def __init__(self, gate, *, glm_key="", local=False, local_qps=1, local_workers=1):
        self.gate = gate
        self.glm_key = glm_key
        self.routes = [(INDEX, 3)]
        if glm_key:
            self.routes.append((GLM, 1))
        if local:
            self.routes.append((LOCAL, local_qps))
        self.routes.append((EDGE, 2))
        self.lock = threading.Lock()
        self.last = None
        self.counts = {service: 0 for service, _ in self.routes}
        self.counts["unresolved"] = 0
        self.cooldown = {}
        self.slots = {s: threading.BoundedSemaphore(local_workers if s == LOCAL else qps)
                      for s, qps in self.routes}

    def report(self):
        with self.lock:
            c = self.counts
            if sum(c.values()):
                _route_notice(f"totals Bilibili={c[INDEX]} Bing={c[EDGE]} unresolved={c['unresolved']} "
                              f"GLM={c.get(GLM, 0)} HyMT={c.get(LOCAL, 0)}")

    def _edge(self, translator, text):
        try:
            return _validate(text, bing_edge.translate(translator, text), translator)
        except (InvalidResult, bing_edge.InvalidResponse):
            parts = re.split(r"(?<=[.!?])\s+(?=[A-Z])", text.strip())
            if not 2 <= len(parts) <= 4 or _TOKEN.search(text):
                raise
            results = []
            for part in parts:
                ticket, _ = self.gate.acquire(EDGE, 2)
                if ticket is None:
                    raise InvalidResult("Bing unavailable")
                value = _validate(part, bing_edge.translate(translator, part), translator)
                if value == part and len(part.split()) >= 3:
                    raise InvalidResult("untranslated sentence")
                results.append(value)
            return " ".join(results)

    def _call(self, service, translator, text):
        if service == INDEX:
            return _index(translator, text, (2, 8))
        if service == GLM:
            return _glm(translator, text, self.glm_key)
        if service == LOCAL:
            from utils import hymt_translator
            try:
                return hymt_translator.translate(text, translator.lang_out, [])
            except TimeoutError as exc:
                import requests
                raise requests.Timeout() from exc
            except (RuntimeError, OSError, http.client.HTTPException) as exc:
                import requests
                raise requests.ConnectionError() from exc
            except (ValueError, KeyError, IndexError) as exc:
                raise InvalidResult("invalid local translation") from exc
        return self._edge(translator, text)

    def _bounded(self, service, translator, text):
        # Socket read timeouts alone don't bound a slow trickle or DNS lookup.
        # Hold the slot until the actual call exits, even if its result is late.
        import requests
        from concurrent.futures import Future
        slot = self.slots[service]
        if not slot.acquire(timeout=1):
            raise InvalidResult("busy")
        if service == LOCAL:
            # The streaming adapter closes its own socket before we can fall back.
            try:
                return self._call(service, translator, text)
            finally:
                slot.release()
        done = Future()

        def run():
            try:
                done.set_result(self._call(service, translator, text))
            except Exception as exc:
                done.set_exception(exc)
            finally:
                slot.release()

        threading.Thread(target=run, daemon=True).start()
        try:
            return done.result(timeout=REMOTE_LIMIT)
        except TimeoutError:
            raise requests.Timeout() from None

    def translate(self, translator, text):
        import requests
        if not text.strip():
            return text
        errors = []
        for service, qps in self.routes:
            label = LABELS[service]
            if service == LOCAL and any(os.path.isfile(os.environ.get(key, ""))
                                        for key in ("ZOTERO_HY_PRESSURE", "ZOTERO_HY_STOPPED")):
                errors.append(f"{label}=stopped")
                continue
            with self.lock:
                until, why = self.cooldown.get(service, (0, ""))
            if time.monotonic() < until:
                errors.append(f"{label}={why}")
                continue
            ticket, reason = self.gate.acquire(service, qps, primary=service == INDEX)
            if ticket is None:
                errors.append(f"{label}={reason}")
                continue
            retry = 0
            try:
                candidate = self._bounded(service, translator, text)
                result = _validate(text, candidate, translator)
            except requests.HTTPError as error:
                status = error.response.status_code
                reason = f"HTTP-{status}"
                retry = _retry_after(error.response)
                if service == GLM and status in (401, 402):
                    retry = float("inf")  # Same credentials throughout this job.
                if status not in (408, 429) and not 500 <= status < 600 and not (
                        service == GLM and status in (401, 402)):
                    self.gate.finish(service, ticket)
                    with self.lock:
                        self.counts["unresolved"] += 1
                    raise RuntimeError(f"Hybrid Free {label} HTTP {status}") from None
            except requests.Timeout:
                reason = "timeout"
            except requests.ConnectionError:
                reason = "network"
            except (InvalidResult, bing_edge.InvalidResponse) as exc:
                self.gate.finish(service, ticket)
                errors.append(f"{label}=invalid")
                logging.getLogger(__name__).warning("Hybrid Free %s: %s", label, exc)
                continue
            except RuntimeError:
                self.gate.finish(service, ticket)
                with self.lock:
                    self.counts["unresolved"] += 1
                raise
            else:
                self.gate.finish(service, ticket)
                with self.lock:
                    self.counts[service] += 1
                    state = (service, tuple(errors))
                    if state != self.last:
                        if errors:
                            _route_notice(" ".join(errors).replace("=", " ", 1) + " -> " + label)
                        else:
                            _route_notice("Bilibili ready")
                        self.last = state
                return result
            # Quarantine locally. Never sleep through Retry-After in a PDF worker.
            with self.lock:
                self.cooldown[service] = (time.monotonic() + max(retry, 30), reason)
            self.gate.finish(service, ticket, reason if service in (INDEX, EDGE) else "", retry)
            errors.append(f"{label}={reason}")
        detail = " ".join(errors)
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
    if route == "hymt-local":
        from utils.hymt_translator import install as install_local
        return install_local()
    if route == HYBRID:
        from pdf2zh_next.translator.translator_impl.bing import BingTranslator as cls
        pool = Hybrid(_shared_gate(), glm_key=os.getenv("ZOTERO_POOL_GLM", ""),
                      local=os.getenv("ZOTERO_POOL_HY") == "1",
                      local_qps=int(os.getenv("ZOTERO_POOL_HY_QPS", "1")),
                      local_workers=int(os.getenv("ZOTERO_POOL_HY_WORKERS", "1")))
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
            try:
                return pool.translate(self, text)
            except Exception:
                # A worker can exit without reporting totals. Keep a text-free
                # signal so a delivered PDF still carries a warning.
                if marker := os.getenv("ZOTERO_POOL_MISS"):
                    try:
                        Path(marker).touch()
                    except OSError:
                        logging.getLogger(__name__).warning("Hybrid Free: cannot record failed request")
                raise
    elif route == GOOGLE:
        from pdf2zh_next.translator.translator_impl.google import GoogleTranslator as cls
        translate = _google
    else:
        raise ValueError("Unknown free route")
    original = cls.name, cls.do_translate
    # Do not serve old Bing-dominated cache entries for this new route.
    cls.name = "hybrid-v3-" + "".join(s[0] for s, _ in pool.routes) if route == HYBRID else route
    cls.do_translate = translate

    def restore():
        cls.name, cls.do_translate = original
        if route == HYBRID:
            for logger in loggers:
                logger.removeFilter(label)
            pool.report()
    return restore
