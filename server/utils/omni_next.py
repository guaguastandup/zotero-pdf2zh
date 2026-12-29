"""OmniPaper's isolated pdf2zh_next translator. No PDF parsing or model probes."""
import asyncio
from contextlib import asynccontextmanager
import importlib
import json
import os
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

FREE = {"bing", "bing-edge", "index-translate", "hybrid-free"}
NATIVE = FREE | {"deepl", "tencent", "azure", "azure-openai", "anythingllm", "dify",
                 "claudecode", "qwen-mt", "opencode-go"}
MARKER = re.compile(r"(⟦KEEP_\d+⟧)")


def normalize(raw):
    service = raw.get("service")
    if not isinstance(service, str) or service not in NATIVE:
        raise ValueError("api")
    if service == "bing-edge":
        service = "bing"
    fields = {}
    if service not in FREE:
        for name in ("apiUrl", "apiKey", "model"):
            value = raw.get("secretId" if service == "tencent" and name == "model" else name, "")
            if not isinstance(value, str):
                raise ValueError("api")
            fields[name] = value.strip()
        if service != "claudecode" and not fields["apiKey"]:
            raise ValueError("api")
        if service in ("tencent", "azure-openai", "opencode-go", "qwen-mt") and not fields["model"]:
            raise ValueError("api")
        if service in ("azure-openai", "dify", "anythingllm", "azure", "qwen-mt", "opencode-go"):
            url = urlsplit(fields["apiUrl"])
            if not url.hostname or url.username or url.password or url.query or url.fragment or not (
                url.scheme == "https" or (url.scheme == "http" and url.hostname in ("localhost", "::1", "127.0.0.1"))
            ):
                raise ValueError("api")
        else:
            # Never execute an arbitrary path submitted by a client.
            fields.pop("apiUrl")
        if service == "claudecode":
            fields.pop("apiKey")
            fields["model"] = fields["model"] or "sonnet"
        extra = raw.get("nextOptions") or {}
        if not isinstance(extra, dict):
            raise ValueError("api")
        fields["extraData"] = {k: extra[k] for k in ("azure_openai_api_version", "ali_domains", "go_reasoning")
                               if isinstance(extra.get(k), str) and extra[k].strip()}
    # Tencent's "model" is actually a secret ID. Only persist a display label.
    label = fields.get("model") if service in ("azure-openai", "claudecode", "qwen-mt", "opencode-go") else None
    return dict(provider="pdf2zh_next", service=service, model=label or service,
                apiUrl="http://127.0.0.1/omni-next/" + service, apiKey="", credentials=fields)


@asynccontextmanager
async def session(resolve, api, source, target, cfg):
    from omni_paper.pipeline import LocalModelError
    from omni_paper.markdown_translator import MarkdownTranslateError
    proc = None

    async def exchange(data):
        proc.stdin.write(json.dumps(data).encode() + b"\n")
        await proc.stdin.drain()
        line = await proc.stdout.readline()
        if not line:
            raise LocalModelError("next_environment")
        return json.loads(line)

    try:
        python, env = await asyncio.to_thread(resolve)
        proc = await asyncio.create_subprocess_exec(
            str(python), "-B", "-u", "-m", "utils.omni_next",
            cwd=str(Path(__file__).resolve().parents[1]), env=env,
            stdin=asyncio.subprocess.PIPE, stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL, limit=2**22,
            creationflags=0x08000000 if os.name == "nt" else 0)
        ready = await asyncio.wait_for(exchange(dict(service=api["service"], fields=api["credentials"],
                                                     source=source, target=target, qps=cfg["qps"])), 60)
        if ready.get("error"):
            raise LocalModelError(ready["error"])
    except (Exception, asyncio.CancelledError) as exc:
        if proc and proc.returncode is None:
            proc.kill()
            await proc.wait()
        if isinstance(exc, (LocalModelError, asyncio.CancelledError)):
            raise
        if isinstance(exc, asyncio.TimeoutError):
            raise LocalModelError("timeout") from exc
        raise LocalModelError("next_environment") from exc

    async def send(client, body, stats):
        try:
            reply = await exchange(body["messages"][-1]["content"])
        except asyncio.CancelledError:
            if proc.returncode is None:
                proc.kill()
            raise
        except (ValueError, OSError) as exc:
            raise LocalModelError("next_environment") from exc
        if "error" in reply:
            raise MarkdownTranslateError("Next", reason=reply["error"], status=reply.get("status"))
        return reply["text"]

    try:
        yield send
    finally:
        proc.stdin.close()
        if proc.returncode is None:
            try:
                await asyncio.wait_for(proc.wait(), 2)
            except asyncio.TimeoutError:
                proc.kill()
                await proc.wait()


def make_translator(service, fields, source, target, qps):
    from pdf2zh_next.config.model import SettingsModel
    from pdf2zh_next.config.translate_engine_model import TRANSLATION_ENGINE_METADATA
    from pdf2zh_next.translator.utils import get_rate_limiter
    from utils import chat_providers, free_routes
    from utils.config_map import pdf2zh_next_service_aliases, pdf2zh_next_config_map
    if service == "tencent":
        # Some SDK builds no longer export TextTranslateRequest. Use the common
        # client, always with this task's explicit credential.
        from tencentcloud.common.common_client import CommonClient
        from tencentcloud.common.credential import Credential
        client = CommonClient("tmt", "2018-03-21", Credential(fields["model"], fields["apiKey"]), "ap-beijing")
        limiter = get_rate_limiter(max(1, int(qps)))
        class Tencent:
            name = "tencent"

            def translate(self, text, ignore_cache=True):
                limiter.wait(None)
                result = client.call_json("TextTranslate", dict(SourceText=text, Source=source,
                    Target="zh" if target == "zh-CN" else target, ProjectId=0))
                return result["Response"]["TargetText"]
        return Tencent()
    engine = pdf2zh_next_service_aliases.get(service, service)
    if service in chat_providers.BASE:
        chat_providers.install_provider(chat_providers.provider_argument(service, fields))
        fields = chat_providers.provider_config(service, fields)
    mapping = pdf2zh_next_config_map.get(engine, {})
    values = {mapping[k]: v for k, v in fields.items() if k != "extraData" and k in mapping and v}
    values.update({k: v for k, v in fields.get("extraData", {}).items() if k in mapping.get("extraData", [])})
    meta = next(m for m in TRANSLATION_ENGINE_METADATA if m.translate_engine_type.lower() == engine)
    detail = meta.setting_model_type(**values)
    detail.validate_settings()
    if hasattr(detail, "transform"):
        detail = detail.transform()
    settings = SettingsModel(translate_engine_settings=detail,
                             translation=dict(lang_in=source, lang_out=target, ignore_cache=True))
    name = detail.translate_engine_type
    module = importlib.import_module("pdf2zh_next.translator.translator_impl." + name.lower())
    translator = getattr(module, name + "Translator")(settings, get_rate_limiter(max(1, int(qps))))
    # Retry policy belongs to OmniPaper. In particular Next's OpenAI adapter
    # may otherwise retry a rate-limited call up to 100 times.
    for method in ("do_translate", "do_llm_translate"):
        fn = getattr(translator, method, None)
        if getattr(fn, "retry", None) and hasattr(fn, "__wrapped__"):
            setattr(translator, method, fn.__wrapped__.__get__(translator, type(translator)))
    if hasattr(getattr(translator, "client", None), "max_retries"):
        translator.client.max_retries = 0
    if service == "hybrid-free":
        pool = free_routes.Hybrid(free_routes._shared_gate())
        translator.do_translate = lambda text, *_: pool.translate(translator, text)
    return translator


def translate(service, translator, text):
    # Never expose TeX control markers to machine translation. Batch Bing fragments.
    parts = MARKER.split(text)
    indices = [i for i in range(0, len(parts), 2) if any(c.isalpha() for c in parts[i])]
    if not indices:
        return text
    inputs = [parts[i].strip() for i in indices]
    if service == "bing":
        from utils.bing_edge import ENDPOINT
        response = translator.session.post(ENDPOINT, params={"from": translator.lang_in,
            "to": translator.lang_out, "isEnterpriseClient": "false"}, json=inputs,
            timeout=(6, 30), allow_redirects=False)
        response.raise_for_status()
        outputs = [row["translations"][0]["text"] for row in response.json()]
    else:
        outputs = [translator.translate(chunk, ignore_cache=True) for chunk in inputs]
    if len(outputs) != len(inputs):
        raise ValueError("missing fragment")
    for i, value, original in zip(indices, outputs, inputs):
        if not isinstance(value, str) or not value.strip() or MARKER.search(value):
            raise ValueError("invalid fragment")
        parts[i] = parts[i].replace(original, value.strip())
    return "".join(parts)


def failure(service, exc):
    """Return a safe diagnostic without request bodies, credentials or URLs."""
    code = getattr(exc, "status_code", None) or getattr(getattr(exc, "response", None), "status_code", None)
    if not isinstance(code, int):
        match = re.search(r"\bHTTP (\d{3})\b", str(exc))
        code = int(match[1]) if match else None
    if code == 429 or type(exc).__name__ == "RateLimitError":
        # Do not replay accepted paid fragments.
        return {"error": "rate"} if service not in FREE else {"error": "model", "status": 429}
    if "timeout" in type(exc).__name__.lower() or "ReadTimeout" in str(exc):
        return {"error": "timeout"}
    if "ConnectionError" in type(exc).__name__ or "APIConnectionError" in str(exc):
        return {"error": "network"}
    return {"error": "model", "status": code}


def main():
    import logging
    logging.disable(logging.CRITICAL)
    stream = sys.stdout.buffer
    sys.stdout = sys.stderr

    def emit(record):
        stream.write(json.dumps(record).encode() + b"\n")
        stream.flush()

    try:
        config = json.loads(sys.stdin.buffer.readline())
        translator = make_translator(**config)
    except (ImportError, OSError):
        emit({"error": "next_environment"})
        return
    except Exception:
        emit({"error": "next_config"})
        return
    emit({"ready": True})
    for line in sys.stdin.buffer:
        try:
            emit({"text": translate(config["service"], translator, json.loads(line))})
        except Exception as exc:
            emit(failure(config["service"], exc))


if __name__ == "__main__":
    main()
