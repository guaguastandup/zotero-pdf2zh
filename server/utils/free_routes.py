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
        with closing(sqlite3.connect(path)) as db, db:
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS pool (
                service TEXT PRIMARY KEY, next REAL DEFAULT 0, until REAL DEFAULT 0,
                failures INTEGER DEFAULT 0, generation INTEGER DEFAULT 0, reason TEXT DEFAULT '')""")
            db.execute("CREATE TABLE IF NOT EXISTS index_usage (second INTEGER PRIMARY KEY, tokens INTEGER)")
            if db.execute("PRAGMA user_version").fetchone()[0] == 0:
                # Old Index rows stored the provider's Retry-After in next and
                # an additional guessed 5–30 minute embargo in until.
                db.execute("UPDATE pool SET until=next WHERE service=? AND reason='HTTP-429'", (INDEX,))
                db.execute("PRAGMA user_version=1")

    def record_tokens(self, tokens):
        if type(tokens) is not int or not 0 < tokens < 10**8:
            return
        with closing(sqlite3.connect(self.path)) as db, db:
            now = int(time.time())
            db.execute("DELETE FROM index_usage WHERE second<=?", (now - 60,))
            db.execute("INSERT INTO index_usage VALUES (?,?) ON CONFLICT(second) "
                       "DO UPDATE SET tokens=tokens+excluded.tokens", (now, tokens))

    def acquire(self, service, qps, *, primary=False):
        while True:
            with closing(sqlite3.connect(self.path)) as db, db:
                db.execute("BEGIN IMMEDIATE")
                db.execute("INSERT OR IGNORE INTO pool(service) VALUES (?)", (service,))
                next_at, until, failures, generation, reason = db.execute(
                    "SELECT next,until,failures,generation,reason FROM pool WHERE service=?",
                    (service,)).fetchone()
                now = time.time()
                if until > now:
                    return None, reason
                delay = next_at - now
                if service == INDEX:
                    used = db.execute("SELECT coalesce(sum(tokens),0) FROM index_usage "
                                      "WHERE second>?", (now - 60,)).fetchone()[0]
                    if used >= 100_000:
                        if primary:
                            return None, "TPM"
                        # Standalone has no fallback. Wait outside the transaction.
                        delay = max(delay, 1)
                    elif used >= 90_000:
                        qps = min(qps, 1)
                if delay <= 0:
                    # Only one recovery probe. A killed worker cannot hold this forever.
                    db.execute("UPDATE pool SET next=?,until=? WHERE service=?",
                               (now + 1 / qps, now + 60 if failures else 0, service))
                    return generation, ""
            time.sleep(min(delay, 1))

    def remaining(self, service):
        with closing(sqlite3.connect(self.path)) as db:
            row = db.execute("SELECT until FROM pool WHERE service=?", (service,)).fetchone()
        return max(0, row[0] - time.time()) if row else 0

    def finish(self, service, generation, reason="", retry_after=0):
        with closing(sqlite3.connect(self.path)) as db, db:
            if not reason:
                db.execute("UPDATE pool SET until=0, failures=0, reason='' "
                           "WHERE service=? AND generation=? AND failures>0", (service, generation))
                return
            db.execute("BEGIN IMMEDIATE")
            failures, current = db.execute(
                "SELECT failures,generation FROM pool WHERE service=?", (service,)).fetchone()
            if current != generation:
                # A late response must never cancel a newer cooldown.
                if retry_after:
                    db.execute("UPDATE pool SET until=max(until,?) WHERE service=?",
                               (time.time() + retry_after, service))
                return
            window = (5, 15, 30, 60) if reason == "HTTP-429" else (8, 15, 30, 60)
            until = time.time() + max(retry_after, window[min(3, failures)])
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
        try:
            gate.record_tokens(getattr(getattr(result, "usage", None), "total_tokens", None))
        except sqlite3.Error:
            logging.getLogger(__name__).debug("Cannot record Index usage", exc_info=True)
        gate.finish(INDEX, ticket)
        return result

    resource.create = limited


def _index(translator, text, timeout=(6, 30), gate=None):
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
    if gate is not None and response.status_code == 200:
        try:
            gate.record_tokens(response.json().get("usage", {}).get("total_tokens"))
        except (ValueError, AttributeError, TypeError, sqlite3.Error):
            pass  # Accounting must not discard an otherwise valid translation.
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


class InvalidResult(RuntimeError):
    """No usable service response was received."""


def sentences(text):
    """Split only outside style spans. Never cut a formula, number or abbreviation."""
    parts = []
    start = depth = 0
    for match in re.finditer(r"<style\b[^>]*>|</style>|(?<=[.!?])\s+(?=[A-Z])", text):
        value = match[0]
        if value.startswith("<"):
            depth += -1 if value == "</style>" else 1
            if depth < 0:
                return [text]
        elif not depth:
            part = text[start:match.start()].strip()
            if re.search(r"\b(?:Fig|Eq|Ref|Sec|Dr|Prof|Mr|Mrs|[A-Z]|et al|e\.g|i\.e)\.$", part):
                continue
            parts.append(part)
            start = match.end()
    if depth:
        return [text]
    return [*parts, text[start:].strip()]


def chunks(text):
    """Group long paragraphs on sentence boundaries without splitting styles."""
    result = []
    for part in sentences(text):
        if result and len(result[-1]) + len(part) < 900:
            result[-1] += " " + part
        else:
            result.append(part)
    return result


class _Unavailable(RuntimeError):
    """Carry safe fragments past the engine cache without caching a partial PDF."""

    def __init__(self, detail, partial=None):
        super().__init__("HybridFreeUnavailable " + detail)
        self.partial = partial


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
        self.counts.update(unresolved=0, repaired=0)
        self.notices = set()
        self.failover = None  # Per PDF, independent of the shared HTTP cooldown.
        self.recovery_wait = 20.0
        self.recovery_attempts = 6
        self.cooldown = {}
        self.slots = {s: threading.BoundedSemaphore(local_workers if s == LOCAL else qps)
                      for s, qps in self.routes}

    def report(self):
        with self.lock:
            c = self.counts
            if sum(c.values()):
                _route_notice(f"totals Bilibili={c[INDEX]} Bing={c[EDGE]} unresolved={c['unresolved']} "
                              f"GLM={c.get(GLM, 0)} HyMT={c.get(LOCAL, 0)} repaired={c['repaired']}")

    @staticmethod
    def _read_timeout(text):
        n = len(text)
        return 8 if n <= 200 else 15 if n <= 600 else 25 if n <= 1500 else 35

    def _edge(self, translator, text):
        return bing_edge.translate(translator, text)

    def _call(self, service, translator, text):
        if service == INDEX:
            return _index(translator, text, (2, self._read_timeout(text)), self.gate)
        if service == GLM:
            return _glm(translator, text, self.glm_key)
        if service == LOCAL:
            from utils import hymt_translator
            try:
                return hymt_translator.translate(text, translator.lang_out, [], check_placeholders=False)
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
            limit = self._read_timeout(text) + 2 if service == INDEX and len(text) > 200 else REMOTE_LIMIT
            return done.result(timeout=limit)
        except TimeoutError:
            raise requests.Timeout() from None

    def translate(self, translator, text):
        if not text.strip():
            return text
        # BabelDOC needs the final text synchronously. Never hand an incomplete
        # result to the cache and attempt to fix it after layout has started.
        parts = chunks(text) if len(text) > 1500 else [text]
        try:
            outputs = []
            failure = None
            for part in parts:
                try:
                    outputs.append(self._translate_part(translator, part))
                except _Unavailable as exc:
                    failure = exc
                    outputs.append(exc.partial or part)
            if failure is not None:
                if outputs != parts:
                    failure.partial = " ".join(outputs)
                raise failure
            return " ".join(outputs)
        except Exception:
            with self.lock:
                self.counts["unresolved"] += 1
            raise

    def _notice_once(self, message):
        with self.lock:
            if message not in self.notices:
                self.notices.add(message)
                _route_notice("diagnostic · " + message)

    def _attempt(self, service, qps, translator, text, errors):
        import requests
        label = LABELS[service]
        if service == LOCAL and any(os.path.isfile(os.environ.get(key, ""))
                                    for key in ("ZOTERO_HY_PRESSURE", "ZOTERO_HY_STOPPED")):
            errors.append(f"{label}=stopped")
            return None
        with self.lock:
            until, why = self.cooldown.get(service, (0, ""))
        if time.monotonic() < until:
            errors.append(f"{label}={why}")
            return None
        ticket, reason = self.gate.acquire(service, qps, primary=service == INDEX)
        if ticket is None:
            errors.append(f"{label}={reason}")
            return None
        retry = 0
        try:
            # Route by availability only. BabelDOC owns the returned text.
            result = self._bounded(service, translator, text)
            if not isinstance(result, str) or not result.strip():
                raise InvalidResult("no response text")
        except requests.HTTPError as error:
            status = error.response.status_code
            reason = f"HTTP-{status}"
            retry = _retry_after(error.response)
            if service == GLM and status in (401, 402):
                retry = float("inf")
            elif status not in (408, 429) and not 500 <= status < 600:
                self.gate.finish(service, ticket)
                self._notice_once(f"{label} HTTP {status} · no translation received")
                raise RuntimeError(f"Hybrid Free {label} HTTP {status}") from None
        except requests.Timeout:
            reason = "timeout"
        except requests.ConnectionError:
            reason = "network"
        except (InvalidResult, bing_edge.InvalidResponse) as exc:
            self.gate.finish(service, ticket)
            errors.append(f"{label}=invalid")
            if isinstance(exc, InvalidResult):
                self._notice_once(f"{label} · response check: {exc}")
            else:
                self._notice_once(f"{label} · invalid response format")
            return None
        except Exception:
            self.gate.finish(service, ticket)
            raise
        else:
            self.gate.finish(service, ticket)
            return result

        if service in (INDEX, EDGE):
            self.gate.finish(service, ticket, reason, retry)
        else:
            # Credential and local resource state belong to this job only.
            self.gate.finish(service, ticket)
            with self.lock:
                self.cooldown[service] = (time.monotonic() + max(retry, 8), reason)
        errors.append(f"{label}={reason}")
        return None

    def _success(self, service, result, errors, repaired=False):
        with self.lock:
            self.counts[service] += 1
            self.counts["repaired"] += int(repaired)
            if service == INDEX:
                # An in-flight primary request can outlive a switch. Keep its
                # translation, but only promote it after a fallback failed.
                if self.failover and not errors:
                    return result
                self.failover = None
            reason = self.failover or "unavailable"
            state = (service, reason, repaired)
            if state != self.last:
                if service != INDEX:
                    _route_notice(f"Bilibili {reason} -> {LABELS[service]}")
                else:
                    _route_notice("Bilibili ready")
                if repaired:
                    _route_notice("recovered via " + LABELS[service])
                self.last = state
        return result

    def _translate_part(self, translator, text):
        errors = []
        with self.lock:
            # After an outage, keep the configured alternatives ahead of
            # Bilibili for this job, even after its shared cooldown expires.
            routes = self.routes[1:] + self.routes[:1] if self.failover else self.routes
        for service, qps in routes:
            result = self._attempt(service, qps, translator, text, errors)
            if result is not None:
                return self._success(service, result, errors)
            if service == INDEX:
                with self.lock:
                    self.failover = errors[-1].partition("=")[2]

        # Only wait if a recovery probe is due soon. Budget is shared by all
        # callbacks for this PDF, so an outage cannot add a delay per paragraph.
        due = [(delay, service, qps) for service, qps in routes
               if service in (INDEX, EDGE) and 0 < (delay := self.gate.remaining(service)) <= 8]
        if due:
            # Preserve the configured route order when two probes are due together.
            delay, service, qps = min(due, key=lambda item: item[0])
            with self.lock:
                retry = self.recovery_attempts > 0 and self.recovery_wait >= delay
                if retry:
                    self.recovery_attempts -= 1
                    self.recovery_wait -= delay
            if retry:
                _route_notice(f"retry {LABELS[service]} in {delay:.1f}s")
                time.sleep(delay)
                result = self._attempt(service, qps, translator, text, [])
                if result is not None:
                    return self._success(service, result, errors, repaired=True)

        detail = " ".join(sorted(errors, key=lambda item: not item.startswith("Bilibili=")))
        with self.lock:
            if self.last != detail:
                _route_notice("unavailable " + detail)
                self.last = detail
        raise _Unavailable(detail)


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
    if route == HYBRID:
        # BaseTranslator.translate caches only normal returns. The exception
        # also reaches the existing task warning marker before we recover.
        original_translate = cls.translate
        inherited = "translate" not in vars(cls)

        @wraps(original_translate)
        def with_partial(self, *args, **kwargs):
            try:
                return original_translate(self, *args, **kwargs)
            except _Unavailable as exc:
                if exc.partial is None:
                    raise
                _route_notice("kept translated fragments; unresolved text retained in source language")
                return exc.partial

        cls.translate = with_partial
    original = cls.name, cls.do_translate
    # Do not serve old Bing-dominated cache entries for this new route.
    cls.name = "hybrid-v4-" + "".join(s[0] for s, _ in pool.routes) if route == HYBRID else route
    cls.do_translate = translate

    def restore():
        cls.name, cls.do_translate = original
        if route == HYBRID:
            if inherited:
                del cls.translate
            else:
                cls.translate = original_translate
            for logger in loggers:
                logger.removeFilter(label)
            pool.report()
    return restore
