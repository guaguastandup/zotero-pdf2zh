"""Cancellable transport and shared rolling quotas. No implicit SDK retries."""

from __future__ import annotations

import asyncio
from collections import deque
from datetime import timezone
from email.utils import parsedate_to_datetime
import json
import math
import socket
import ssl
import time

from .markdown_translator import (
    MarkdownTranslateError,
    _extract_message_content,
    _read_chat_stream,
    _record_usage,
)

DEFAULTS = dict(
    qps=2, concurrency=1, rpm=0, tpm=0, retries=2, timeoutSec=600, stream=False
)
LIMITS = dict(
    qps=(1, 20),
    concurrency=(1, 20),
    rpm=(0, 10**6),
    tpm=(0, 10**9),
    retries=(0, 6),
    timeoutSec=(30, 1800),
)


def options(data, defaults=DEFAULTS):
    result = {key: data.get(key, defaults[key]) for key in DEFAULTS}
    for key, (low, high) in LIMITS.items():
        if type(result[key]) is not int or not low <= result[key] <= high:
            raise ValueError(key)
    if type(result["stream"]) is not bool:
        raise ValueError("stream")
    return result


def parameters(extra):
    if not isinstance(extra, dict):
        raise ValueError("extraData")
    result = {}
    for key, low, high in (
        ("temperature", 0, 2),
        ("top_p", 0, 1),
        ("max_tokens", 1, 10**7),
        ("max_completion_tokens", 1, 10**7),
    ):
        value = extra.get(key)
        if value is None:
            continue
        if type(value) not in (int, float) or not low <= value <= high:
            raise ValueError(key)
        if key.startswith("max") and type(value) is not int:
            raise ValueError(key)
        result[key] = value
    if "max_tokens" in result and "max_completion_tokens" in result:
        raise ValueError("max_tokens")
    mode = extra.get("thinking", "default")
    if isinstance(mode, dict):
        mode = mode.get("type")
    if mode not in ("default", "enabled", "disabled"):
        raise ValueError("thinking")
    if mode != "default":
        result["thinking"] = {"type": mode}
    if "enable_thinking" in extra:
        if type(extra["enable_thinking"]) is not bool or mode != "default":
            raise ValueError("enable_thinking")
        result["enable_thinking"] = extra["enable_thinking"]
    effort = extra.get("reasoning_effort")
    if effort and mode != "disabled" and result.get("enable_thinking", True):
        if effort not in ("low", "medium", "high", "max", "minimal", "xhigh", "none"):
            raise ValueError("reasoning_effort")
        result["reasoning_effort"] = effort
    return result


class Quota:
    """One asyncio loop owns admissions. Keep the window across successive jobs."""

    def __init__(self):
        self.window = deque()
        self.cooldown = 0

    def delay(self, now, cfg, tokens):
        while self.window and self.window[0][0] <= now - 60:
            self.window.popleft()
        wait = max(0, self.cooldown - now)
        if self.window:
            wait = max(wait, self.window[-1][0] + 1 / cfg["qps"] - now)
        if cfg["rpm"] and len(self.window) >= cfg["rpm"]:
            wait = max(wait, self.window[-cfg["rpm"]][0] + 60 - now)
        if cfg["tpm"]:
            if tokens > cfg["tpm"]:
                raise MarkdownTranslateError("TPM", reason="budget")
            excess = sum(n for _, n in self.window) + tokens - cfg["tpm"]
            for when, n in self.window:
                if excess <= 0:
                    break
                excess -= n
                wait = max(wait, when + 60 - now)
        return wait

    async def reserve(self, cfg, body, check):
        # Conservative input estimate, with explicit output cap when provided.
        size = sum(len(m["content"].encode()) for m in body["messages"]) + 32
        estimate = size + (
            body.get("max_tokens") or body.get("max_completion_tokens") or size
        )
        while True:
            check()
            now = time.monotonic()
            wait = self.delay(now, cfg, estimate)
            if wait <= 0:
                entry = [now, estimate]
                self.window.append(entry)
                return entry
            await asyncio.sleep(min(wait, 0.15))


def retry_after(value):
    try:
        seconds = float(value)
        if math.isfinite(seconds):
            return max(0, seconds)
    except (ValueError, TypeError):
        try:
            date = parsedate_to_datetime(value)
            if not date.tzinfo:
                date = date.replace(tzinfo=timezone.utc)
            return max(0, date.timestamp() - time.time())
        except (ValueError, TypeError, OverflowError, AttributeError):
            pass
    return 0


# Only classify pre-send connection failures. Never expose a raw URL, headers
# or proxy credentials in a task snapshot.
CONNECT_FAILURES = {
    "connect",
    "tls",
    "tls_eof",
    "certificate",
    "dns",
    "connect_timeout",
    "proxy",
    "refused",
}


def connection_reason(exc):
    seen = set()
    while exc is not None and id(exc) not in seen:
        seen.add(id(exc))
        if isinstance(
            exc, ssl.SSLCertVerificationError
        ) or "CERTIFICATE_VERIFY_FAILED" in str(exc):
            return "certificate"
        if isinstance(exc, ssl.SSLEOFError) or "UNEXPECTED_EOF_WHILE_READING" in str(
            exc
        ):
            return "tls_eof"
        if isinstance(exc, ssl.SSLError):
            return "tls"
        if isinstance(exc, socket.gaierror):
            return "dns"
        if isinstance(exc, ConnectionRefusedError):
            return "refused"
        exc = exc.__cause__ or exc.__context__
    return "connect"


_QUOTA_HINTS = (
    "insufficient_quota",
    "insufficient_balance",
    "arrearage",
    "account_overdue",
    "billing_hard_limit",
    "balance_not_enough",
    "out of credit",
    "insufficient credit",
    "余额不足",
    "欠费",
)
_AUTH_HINTS = (
    "invalid_api_key",
    "authentication_error",
    "invalid_authentication",
    "incorrect api key",
    "unauthorized",
    "api key not valid",
)


def classify_http_error(status_code: int, raw_body: bytes) -> str:
    """Classify structured HTTP error categories without exposing or storing body text."""
    if status_code == 402:
        return "quota"
    if status_code == 401:
        return "auth"
    sample = raw_body[:16384].decode("utf-8", "ignore").lower()
    if status_code in (400, 403, 429) and any(token in sample for token in _QUOTA_HINTS):
        return "quota"
    if status_code in (400, 403) and any(token in sample for token in _AUTH_HINTS):
        return "auth"
    if status_code == 403 and not sample:
        return "auth"
    return "http"


async def send(client, url, key, body, stats):
    import httpx

    headers = {"Authorization": "Bearer " + key} if key else {}
    if body.get("stream"):
        headers["Accept"] = "text/event-stream"
    try:
        async with client.stream("POST", url, headers=headers, json=body) as response:
            if response.status_code != 200:
                err_buf = bytearray()
                try:
                    async for chunk in response.aiter_bytes():
                        err_buf.extend(chunk[: max(0, 16384 - len(err_buf))])
                        if len(err_buf) >= 16384:
                            break
                except httpx.HTTPError:
                    pass
                reason = classify_http_error(response.status_code, bytes(err_buf))
                error = MarkdownTranslateError(
                    "HTTP", reason=reason, status=response.status_code
                )
                error.retry_after = retry_after(response.headers.get("Retry-After"))
                raise error
            is_stream = "text/event-stream" in response.headers.get("content-type", "")
            buf = bytearray()
            async for chunk in response.aiter_bytes():
                buf.extend(chunk)
                if len(buf) > 8 * 1024 * 1024:
                    raise MarkdownTranslateError("size", reason="stream")
                if (
                    is_stream
                    and b"data: [DONE]" in buf[-128:]
                    and buf.rstrip().endswith(b"[DONE]")
                ):
                    break
            payload = (
                _read_chat_stream(bytes(buf).splitlines())
                if is_stream
                else json.loads(buf)
            )
    except (httpx.ConnectTimeout, httpx.PoolTimeout):
        raise MarkdownTranslateError("connect", reason="connect_timeout") from None
    except httpx.ProxyError:
        raise MarkdownTranslateError("connect", reason="proxy") from None
    except httpx.ConnectError as exc:
        raise MarkdownTranslateError("connect", reason=connection_reason(exc)) from None
    except httpx.TimeoutException:
        raise MarkdownTranslateError("timeout", reason="timeout") from None
    except (httpx.HTTPError, ValueError, UnicodeError, OSError):
        raise MarkdownTranslateError("network", reason="network") from None
    if not isinstance(payload, dict):
        raise MarkdownTranslateError("response", reason="network")
    _record_usage(stats, payload.get("usage"))
    choices = payload.get("choices")
    if not isinstance(choices, list) or not choices or not isinstance(choices[0], dict):
        raise MarkdownTranslateError("model")
    finish = choices[0].get("finish_reason")
    if finish == "length":
        raise MarkdownTranslateError("length", reason="length")
    if finish not in (None, "stop") or not isinstance(choices[0].get("message"), dict):
        raise MarkdownTranslateError("model")
    if not isinstance(choices[0]["message"].get("content"), (str, list)):
        raise MarkdownTranslateError("model")
    return _extract_message_content(payload)
