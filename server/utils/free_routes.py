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
_INDEX_SESSION = threading.local()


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
        with closing(self._connect()) as db, db:
            db.execute("PRAGMA journal_mode=WAL")
            db.execute("PRAGMA busy_timeout=15000")
            db.execute("BEGIN IMMEDIATE")
            db.execute("""CREATE TABLE IF NOT EXISTS pool (
                service TEXT PRIMARY KEY, next REAL DEFAULT 0, until REAL DEFAULT 0,
                probe_until REAL DEFAULT 0,
                failures INTEGER DEFAULT 0, generation INTEGER DEFAULT 0, reason TEXT DEFAULT '')""")
            db.execute("CREATE TABLE IF NOT EXISTS index_usage (second INTEGER PRIMARY KEY, tokens INTEGER)")
            version = db.execute("PRAGMA user_version").fetchone()[0]
            if version == 0:
                # Old Index rows stored the provider's Retry-After in next and
                # an additional guessed 5–30 minute embargo in until.
                db.execute("UPDATE pool SET until=next WHERE service=? AND reason='HTTP-429'", (INDEX,))
                version = 1
            if version < 2:
                columns = {row[1] for row in db.execute("PRAGMA table_info(pool)").fetchall()}
                if "probe_until" not in columns:
                    db.execute("ALTER TABLE pool ADD COLUMN probe_until REAL DEFAULT 0")
                db.execute("PRAGMA user_version=2")

    def _connect(self):
        return sqlite3.connect(self.path, timeout=15.0)

    def record_tokens(self, tokens):
        if type(tokens) is not int or not 0 < tokens < 10**8:
            return
        with closing(self._connect()) as db, db:
            now = int(time.time())
            db.execute("DELETE FROM index_usage WHERE second<=?", (now - 60,))
            db.execute("INSERT INTO index_usage VALUES (?,?) ON CONFLICT(second) "
                       "DO UPDATE SET tokens=tokens+excluded.tokens", (now, tokens))

    def acquire_detail(self, service, qps, *, primary=False):
        while True:
            try:
                with closing(self._connect()) as db, db:
                    db.execute("BEGIN IMMEDIATE")
                    db.execute("INSERT OR IGNORE INTO pool(service) VALUES (?)", (service,))
                    next_at, until, probe_until, failures, generation, reason = db.execute(
                        "SELECT next,until,probe_until,failures,generation,reason FROM pool WHERE service=?",
                        (service,)).fetchone()
                    now = time.time()
                    if until > now:
                        return None, reason, False
                    if probe_until > now:
                        return None, reason or "probing", False
                    delay = next_at - now
                    if delay > 1 / qps + 1:
                        # System clock jumped backwards; do not stall on stale QPS timestamp.
                        delay = 0
                    if service == INDEX:
                        used = db.execute("SELECT coalesce(sum(tokens),0) FROM index_usage "
                                          "WHERE second>?", (now - 60,)).fetchone()[0]
                        if used >= 100_000:
                            if primary:
                                return None, "TPM", False
                            # Standalone has no fallback. Wait outside the transaction.
                            delay = max(delay, 1)
                        elif used >= 90_000:
                            qps = min(qps, 1)
                    if delay <= 0:
                        # Keep cooldown (until) separate from the single recovery probe lease.
                        probing = bool(failures)
                        db.execute("UPDATE pool SET next=?,until=?,probe_until=? WHERE service=?",
                                   (now + 1 / qps, 0, now + 60 if probing else 0, service))
                        return generation, "", probing
            except sqlite3.Error:
                logging.getLogger(__name__).debug("Gate acquire failed for %s", service, exc_info=True)
                return 0, "", False
            time.sleep(min(delay, 1))

    def acquire(self, service, qps, *, primary=False):
        ticket, reason, _ = self.acquire_detail(service, qps, primary=primary)
        return ticket, reason

    def status(self, service):
        try:
            with closing(self._connect()) as db:
                row = db.execute("SELECT until,probe_until,reason FROM pool WHERE service=?", (service,)).fetchone()
        except sqlite3.Error:
            logging.getLogger(__name__).debug("Gate status failed for %s", service, exc_info=True)
            return 0, 0, ""
        if not row:
            return 0, 0, ""
        now = time.time()
        return max(0, row[0] - now), max(0, row[1] - now), row[2] or ""

    def remaining(self, service):
        cooldown, _, _ = self.status(service)
        return cooldown

    def finish(self, service, generation, reason="", retry_after=0, *, succeeded=True):
        try:
            with closing(self._connect()) as db, db:
                if not reason:
                    if succeeded:
                        db.execute("UPDATE pool SET until=0, probe_until=0, failures=0, reason='' "
                                   "WHERE service=? AND generation=? AND (failures>0 OR probe_until>0)",
                                   (service, generation))
                    else:
                        # Release the probe lease without resetting backoff failures.
                        db.execute("UPDATE pool SET probe_until=0 "
                                   "WHERE service=? AND generation=? AND probe_until>0",
                                   (service, generation))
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
                           "until=?, probe_until=0, reason=? WHERE service=?", (until, reason, service))
        except sqlite3.Error:
            logging.getLogger(__name__).debug("Gate finish failed for %s", service, exc_info=True)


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
            gate.finish(INDEX, ticket, succeeded=False)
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
    session = getattr(_INDEX_SESSION, "session", None) or translator.session
    response = session.post(
        BASE[INDEX] + "/chat/completions",
        headers={"Authorization": "Bearer index", "User-Agent": "Index-Translate-Client/1.0"},
        json=dict(model=INDEX_MODEL, temperature=0, max_tokens=4096, stream=False,
                  chat_template_kwargs={"enable_thinking": False},
                  messages=[{"role": "user", "content":
                             f"Translate into {target}. Return only the translation. "
                             "Preserve placeholders and style tags exactly.\n\n" + text}]),
        timeout=timeout, allow_redirects=False)
    payload = None
    if response.status_code == 200:
        try:
            payload = response.json()
        except ValueError as exc:
            raise InvalidResult("invalid chat response") from exc
        if gate is not None:
            try:
                usage = payload.get("usage") if isinstance(payload, dict) else None
                gate.record_tokens(usage.get("total_tokens") if isinstance(usage, dict) else None)
            except (ValueError, AttributeError, TypeError, sqlite3.Error):
                pass  # Accounting must not discard an otherwise valid translation.
    return _chat_result(response, "Bilibili", payload=payload)


def _chat_result(response, label, *, payload=None):
    response.raise_for_status()
    if response.status_code != 200:
        raise InvalidResult("unexpected status")
    try:
        data = response.json() if payload is None else payload
        choice = data["choices"][0]
        finish_reason = choice.get("finish_reason")
        if finish_reason == "content_filter" or choice["message"].get("refusal"):
            raise RuntimeError(label + " content_filter")
        if finish_reason == "length":
            raise TruncatedResult("incomplete translation")
        if finish_reason not in (None, "", "stop"):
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


class TruncatedResult(InvalidResult):
    """Output was truncated by the provider's token limit on this paragraph."""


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


class _FallbackResult(Exception):
    """Return a valid fallback translation without polluting the primary route cache."""

    def __init__(self, result):
        self.result = result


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
        self._probe_cond = threading.Condition(self.lock)
        self._probing = set()
        self._recovering = None
        self._recovery_gen = 0
        self._recovery_ok = False
        self._recovery_result = None
        self._local = threading.local()
        self._sessions = {INDEX: [], EDGE: []}
        self._closed = False
        self.last = None
        self.counts = {service: 0 for service, _ in self.routes}
        self.counts.update(unresolved=0, repaired=0)
        self.notices = set()
        self.failover = None  # Per PDF, independent of the shared HTTP cooldown.
        self.recovery_wait = 20.0
        self.recovery_attempts = 6
        self.cooldown = {}
        self._denied = {}
        # Remote services can hold > qps concurrent in-flight sockets safely
        # while Gate enforces QPS; local inference stays pinned to local_workers.
        self.slots = {s: threading.BoundedSemaphore(local_workers if s == LOCAL else max(qps, 4))
                      for s, qps in self.routes}

    def close(self):
        with self.lock:
            self._closed = True
            sessions = [session for items in self._sessions.values() for session in items]
            for items in self._sessions.values():
                items.clear()
        for session in sessions:
            try:
                session.close()
            except Exception:
                pass

    def last_used_primary(self):
        return bool(getattr(self._local, "all_primary", True))

    def _borrow_session(self, translator, service):
        if service not in self._sessions:
            return None
        import requests
        session_cls = getattr(requests, "Session", None)
        base = getattr(translator, "session", None)
        if session_cls is None or not isinstance(base, session_cls):
            return None
        with self.lock:
            pool = self._sessions[service]
            if pool:
                return pool.pop()
        return session_cls()

    def _return_session(self, service, session):
        if session is None:
            return
        close_now = False
        with self.lock:
            pool = self._sessions.get(service)
            if self._closed or pool is None or len(pool) >= 8:
                close_now = True
            else:
                pool.append(session)
        if close_now:
            try:
                session.close()
            except Exception:
                pass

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

    @classmethod
    def _edge_timeout(cls, text):
        return (2, 8 if len(text) <= 200 else min(15, cls._read_timeout(text)))

    @classmethod
    def _call_limit(cls, service, text):
        if service == INDEX and len(text) > 200:
            return cls._read_timeout(text) + 2
        if service == EDGE and len(text) > 200:
            return min(15, cls._read_timeout(text)) + 2
        return REMOTE_LIMIT

    def _edge(self, translator, text):
        return bing_edge.translate(translator, text)

    def _call(self, service, translator, text):
        if service == INDEX:
            session = self._borrow_session(translator, INDEX)
            prev = getattr(_INDEX_SESSION, "session", None)
            _INDEX_SESSION.session = session
            try:
                return _index(translator, text, (2, self._read_timeout(text)), self.gate)
            finally:
                _INDEX_SESSION.session = prev
                self._return_session(INDEX, session)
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
        session = self._borrow_session(translator, EDGE)
        try:
            with bing_edge.request_options(timeout=self._edge_timeout(text), session=session):
                return self._edge(translator, text)
        finally:
            self._return_session(EDGE, session)

    def _bounded(self, service, translator, text):
        # Socket read timeouts alone don't bound a slow trickle or DNS lookup.
        # Hold the slot until the actual call exits, even if its result is late.
        import requests
        from concurrent.futures import Future
        slot = self.slots[service]
        limit = self._call_limit(service, text)
        if not slot.acquire(timeout=min(limit, 5)):
            raise requests.Timeout()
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
            return done.result(timeout=limit)
        except TimeoutError:
            raise requests.Timeout() from None

    def translate(self, translator, text):
        if not text.strip():
            self._local.all_primary = True
            return text
        # BabelDOC needs the final text synchronously. Never hand an incomplete
        # result to the cache and attempt to fix it after layout has started.
        parts = chunks(text) if len(text) > 1500 else [text]
        try:
            outputs = []
            used_services = []
            failure = None
            for part in parts:
                try:
                    outputs.append(self._translate_part(translator, part))
                    used_services.append(getattr(self._local, "last_service", INDEX))
                except _Unavailable as exc:
                    failure = exc
                    outputs.append(exc.partial or part)
            if failure is not None:
                self._local.all_primary = False
                if outputs != parts:
                    failure.partial = " ".join(outputs)
                raise failure
            self._local.all_primary = all(service == INDEX for service in used_services)
            return " ".join(outputs)
        except Exception:
            self._local.all_primary = False
            with self.lock:
                self.counts["unresolved"] += 1
            raise

    def _notice_once(self, message):
        with self.lock:
            if message not in self.notices:
                self.notices.add(message)
                _route_notice("diagnostic · " + message)

    def _wait_probe(self, service, timeout):
        deadline = time.monotonic() + timeout
        with self.lock:
            if service in self._probing:
                while service in self._probing:
                    left = deadline - time.monotonic()
                    if left <= 0:
                        return
                    self._probe_cond.wait(left)
                return
        while time.monotonic() < deadline:
            cooldown_left, probe_left, _ = self.gate.status(service)
            if cooldown_left > 0 or probe_left <= 0:
                return
            time.sleep(min(0.15, max(0.01, deadline - time.monotonic())))

    def _attempt(self, service, qps, translator, text, errors, *, allow_probe_wait=False):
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
        ticket, reason, is_probe = self.gate.acquire_detail(service, qps, primary=service == INDEX)
        if ticket is None and allow_probe_wait and service in (INDEX, EDGE):
            cooldown_left, probe_left, _ = self.gate.status(service)
            if cooldown_left <= 0 and probe_left > 0:
                self._wait_probe(service, min(probe_left, self._call_limit(service, text) + 2))
                ticket, reason, is_probe = self.gate.acquire_detail(service, qps, primary=service == INDEX)
        if ticket is None:
            self._local.last_skipped = True
            errors.append(f"{label}={reason}")
            return None
        self._local.last_skipped = False
        if is_probe:
            with self.lock:
                self._probing.add(service)
        retry = 0
        try:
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
                elif status in (401, 403) or (status not in (400, 404, 405, 408, 410, 422, 429) and not 500 <= status < 600):
                    self.gate.finish(service, ticket, succeeded=False)
                    fused = False
                    if service == INDEX and status in (401, 403):
                        with self.lock:
                            count = self._denied.get(service, 0) + 1
                            self._denied[service] = count
                            if count >= 3:
                                self.cooldown[service] = (float("inf"), reason)
                                self.failover = reason
                                fused = True
                    if fused:
                        self._notice_once(f"{label} repeated HTTP {status} · switched remaining paragraphs to fallback")
                    else:
                        self._notice_once(f"{label} HTTP {status} · no translation received")
                    raise RuntimeError(f"Hybrid Free {label} HTTP {status}") from None
            except requests.Timeout:
                reason = "timeout"
            except requests.ConnectionError:
                reason = "network"
            except TruncatedResult as exc:
                self.gate.finish(service, ticket, succeeded=False)
                errors.append(f"{label}=truncated")
                self._notice_once(f"{label} · response check: {exc}")
                return None
            except (InvalidResult, bing_edge.InvalidResponse) as exc:
                self.gate.finish(service, ticket, succeeded=False)
                errors.append(f"{label}=invalid")
                if isinstance(exc, InvalidResult):
                    self._notice_once(f"{label} · response check: {exc}")
                else:
                    self._notice_once(f"{label} · invalid response format")
                return None
            except Exception:
                self.gate.finish(service, ticket, succeeded=False)
                raise
            else:
                self.gate.finish(service, ticket)
                if service in self._denied:
                    with self.lock:
                        self._denied[service] = 0
                return result

            if service in (INDEX, EDGE):
                if reason == "HTTP-400":
                    # Bad/oversized single input should fall back without cooling down the whole provider.
                    self.gate.finish(service, ticket, succeeded=False)
                else:
                    self.gate.finish(service, ticket, reason, retry)
            else:
                # Credential and local resource state belong to this job only.
                self.gate.finish(service, ticket, succeeded=False)
                with self.lock:
                    self.cooldown[service] = (time.monotonic() + max(retry, 8), reason)
            errors.append(f"{label}={reason}")
            return None
        finally:
            if is_probe:
                with self.lock:
                    self._probing.discard(service)
                    self._probe_cond.notify_all()

    def _success(self, service, result, errors, repaired=False):
        self._local.last_service = service
        with self.lock:
            self.counts[service] += 1
            self.counts["repaired"] += int(repaired)
            if service == INDEX:
                # An in-flight primary request can outlive a switch. Keep its
                # translation, but only promote it after a fallback failed.
                if self.failover and not errors:
                    return result
                self.failover = None
            primary_error = next((item.partition("=")[2] for item in errors if item.startswith("Bilibili=")), "")
            reason = self.failover or primary_error or "unavailable"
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

    def _should_failover_primary(self, cause, text, *, skipped=False):
        if cause in ("TPM", "truncated", "HTTP-400"):
            return False
        # Do not let a brief residual cooldown on the initial health check lock
        # the whole PDF out of Bilibili before paragraph translation begins.
        if skipped and text == "Hello":
            with self.lock:
                first_call = sum(self.counts.values()) == 0
            if first_call and 0 < self.gate.remaining(INDEX) <= 8:
                return False
        return True

    def _translate_part(self, translator, text):
        errors = []
        with self.lock:
            # After an outage, keep the configured alternatives ahead of
            # Bilibili for this job, even after its shared cooldown expires.
            failed_over = bool(self.failover)
            routes = self.routes[1:] + self.routes[:1] if failed_over else self.routes
        for service, qps in routes:
            # Wait on an active probe when trying the promoted fallback (avoiding
            # unnecessary bounce-back to primary), but do not stall primary when
            # healthy fallbacks are available immediately.
            wait_probe = service != INDEX or failed_over
            result = self._attempt(service, qps, translator, text, errors, allow_probe_wait=wait_probe)
            if result is not None:
                return self._success(service, result, errors)
            if service == INDEX:
                cause = errors[-1].partition("=")[2]
                skipped = bool(getattr(self._local, "last_skipped", False))
                if self._should_failover_primary(cause, text, skipped=skipped):
                    with self.lock:
                        self.failover = cause

        # If all routes failed only because a probe was in flight on primary, wait once for it.
        for service, qps in routes:
            if service not in (INDEX, EDGE):
                continue
            cooldown_left, probe_left, _ = self.gate.status(service)
            if cooldown_left <= 0 and probe_left > 0:
                self._wait_probe(service, min(probe_left, self._call_limit(service, text) + 2))
                result = self._attempt(service, qps, translator, text, [], allow_probe_wait=True)
                if result is not None:
                    return self._success(service, result, errors, repaired=True)

        # Single-flight recovery wait: one leader sleeps for the earliest due
        # cooldown while concurrent workers pause on _probe_cond instead of
        # draining remaining paragraphs into untranslated passthrough.
        leader_target = None
        leader_delay = 0.0
        follower_target = None
        follower_ok = False
        with self.lock:
            if self._recovering is not None:
                gen = self._recovery_gen
                while self._recovering is not None and self._recovery_gen == gen:
                    self._probe_cond.wait()
                follower_ok = self._recovery_ok
                follower_target = self._recovery_result
            else:
                due = [(delay, service, qps) for service, qps in routes
                       if service in (INDEX, EDGE) and 0 < (delay := self.gate.remaining(service)) <= 15]
                if due:
                    delay, service, qps = min(due, key=lambda item: item[0])
                    if self.recovery_attempts > 0 and self.recovery_wait >= delay:
                        self.recovery_attempts -= 1
                        self.recovery_wait -= delay
                        self._recovering = (service, qps)
                        self._recovery_gen += 1
                        self._recovery_ok = False
                        self._recovery_result = None
                        leader_target = (service, qps)
                        leader_delay = delay

        if follower_target is not None:
            if follower_ok:
                service, qps = follower_target
                result = self._attempt(service, qps, translator, text, [], allow_probe_wait=True)
                if result is not None:
                    return self._success(service, result, errors, repaired=True)
        elif leader_target is not None:
            service, qps = leader_target
            ok = False
            recovered = None
            try:
                _route_notice(f"retry {LABELS[service]} in {leader_delay:.1f}s")
                time.sleep(leader_delay)
                left = self.gate.remaining(service)
                if 0 < left <= 0.1:
                    time.sleep(left)
                candidates = [(service, qps)] + [
                    (other, other_qps) for other, other_qps in routes
                    if other in (INDEX, EDGE) and other != service and self.gate.remaining(other) <= 0
                ]
                for cand, cand_qps in candidates:
                    result = self._attempt(cand, cand_qps, translator, text, [], allow_probe_wait=True)
                    if result is not None:
                        ok = True
                        recovered = (cand, cand_qps)
                        return self._success(cand, result, errors, repaired=True)
            finally:
                with self.lock:
                    self._recovery_ok = ok
                    self._recovery_result = recovered
                    self._recovering = None
                    self._probe_cond.notify_all()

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


def configured_hybrid():
    return Hybrid(_shared_gate(), glm_key=os.getenv("ZOTERO_POOL_GLM", ""),
                      local=os.getenv("ZOTERO_POOL_HY") == "1",
                      local_qps=int(os.getenv("ZOTERO_POOL_HY_QPS", "1")),
                      local_workers=int(os.getenv("ZOTERO_POOL_HY_WORKERS", "1")))


def install(route):
    if route == "hymt-local":
        from utils.hymt_translator import install as install_local
        return install_local()
    if route == HYBRID:
        from pdf2zh_next.translator.translator_impl.bing import BingTranslator as cls
        pool = configured_hybrid()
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
                result = pool.translate(self, text)
            except Exception:
                # A worker can exit without reporting totals. Keep a text-free
                # signal so a delivered PDF still carries a warning.
                if marker := os.getenv("ZOTERO_POOL_MISS"):
                    try:
                        Path(marker).touch()
                    except OSError:
                        logging.getLogger(__name__).warning("Hybrid Free: cannot record failed request")
                raise
            if not pool.last_used_primary():
                raise _FallbackResult(result)
            return result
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
            except _FallbackResult as exc:
                return exc.result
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
            pool.close()
            pool.report()
    return restore
