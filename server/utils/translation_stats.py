"""Task-scoped translation usage, timing and estimated-cost statistics.

The Server prefers structured usage returned by an engine.  When an engine
only writes token usage to its Rich console output, this module extracts the
figures from logs already scoped to one Server ``task_id`` (never from a fixed
local log path chosen by a client).  Missing data is always reported as
``None`` with a fixed reason code; it is never replaced by a fabricated zero.

Costs are estimates from a maintainable pricing map, not provider billing.
"""

from __future__ import annotations

import copy
import json
import math
import os
import re
from urllib.parse import urlsplit
from typing import Any, Dict, Iterable, List, Optional

# Prices are supplied explicitly by the operator, never distributed here.
DEFAULT_PRICING_VERSION = None
DEFAULT_PRICING_SOURCE = "config_pricing"
DEFAULT_PRICING: Dict[str, Any] = {"version": None, "source": None, "models": {}, "providers": {}}

_ANSI_OSC_RE = re.compile(r"\x1b\][^\x07\x1b]*(?:\x07|\x1b\\)")
_ANSI_CSI_RE = re.compile(r"\x1b\[[0-9;?]*[ -/]*[@-~]")
_ANSI_ESC_RE = re.compile(r"\x1b[@-Z\\-_]")
_LEADING_PREFIX_RE = re.compile(
    r"^(?:\[\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}\]\s*)?"
    r"(?:\[job:([0-9a-fA-F-]{36})\]\s*)?"
)
_BRACKET_TIME_RE = re.compile(r"^\[\d{1,2}:\d{2}:\d{2}\]\s*")
_RICH_HEADER_RE = re.compile(
    r"^(?:\[\d{2}/\d{2}/\d{2} \d{2}:\d{2}:\d{2}\]\s*)?"
    r"(?:INFO|WARNING|ERROR|DEBUG)\s+INFO:([A-Za-z0-9_.]+):(.*)$"
)
_RICH_TAIL_RE = re.compile(r"\s+[A-Za-z0-9_]+\.py:\d+\s*$")
_PROGRESS_RE = re.compile(r"(?:-{2,}|━{2,}|█{2,}|#{3,}|─{2,})")
_DURATION_RE = re.compile(r"\d+:\d{2}")
_MODEL_RE = re.compile(
    r"\b(?:openai_model|azure_openai_model|model)\s*=\s*"
    r"([A-Za-z0-9][A-Za-z0-9._:@+\/-]{0,99})"
)
_TIME_COST_RE = re.compile(r"Time\s*Cost\s*:\s*([0-9]+(?:\.[0-9]+)?)\s*s\b", re.I)
_LABEL_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._:@+\/-]{0,119}$")
_REASON_RE = re.compile(r"^[a-z0-9_]{1,80}$")

_MAIN_LABEL = r"Main\s*Translator\s*:"
_TOTAL_LABEL = r"Total\s*Token\s*Usage\s*:"
_TOKEN_LABEL = r"(?<!Total\s)Token\s*Usage\s*:"
_NEXT_LABEL_RE = re.compile(
    rf"(?:{_MAIN_LABEL}|{_TOTAL_LABEL}|(?<!Total\s)Token\s*Usage\s*:)"
)


def _safe_label(value: Any) -> Optional[str]:
    if not isinstance(value, str):
        return None
    text = value.strip()
    if not text or not _LABEL_RE.match(text) or ".." in text:
        return None
    if text.startswith("/") or "\\" in text or "://" in text:
        return None
    return text


def _safe_reason(value: Any) -> Optional[str]:
    if not isinstance(value, str):
        return None
    text = value.strip()
    return text if _REASON_RE.match(text) else None


def _number(value: Any, integer: bool = False) -> Optional[float]:
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    try:
        finite = math.isfinite(value)
    except (OverflowError, TypeError, ValueError):
        return None
    if not finite or value < 0:
        return None
    if integer and int(value) != value:
        return None
    return float(value) if not integer else int(value)


def _parse_count(value: str) -> Optional[int]:
    try:
        text = value.strip()
        if text.endswith(",") and not text.endswith(",,"):
            text = text[:-1]
        if not re.fullmatch(r"(?:\d+|\d{1,3}(?:,\d{3})+)", text):
            return None
        return int(text.replace(",", ""))
    except (TypeError, ValueError):
        return None


def normalize_log_text(text: Any, task_id: Optional[str] = None) -> str:
    """Normalize one task's log stream for tolerant usage extraction.

    * strips ANSI control codes, Server timestamps and ``[job:<id>]`` prefixes
    * ignores lines attributed to other jobs and terminal progress bars
    * joins Rich-wrapped continuation lines (``To`` + ``ken Usage:``) while
      keeping different Rich records as separate logical blocks
    """
    if not text:
        return ""
    raw = _ANSI_OSC_RE.sub("", str(text))
    raw = _ANSI_CSI_RE.sub("", raw)
    raw = _ANSI_ESC_RE.sub("", raw)
    raw = raw.replace("\r\n", "\n").replace("\r", "\n")
    blocks: List[str] = []
    current: Optional[str] = None

    def flush():
        nonlocal current
        if current is not None:
            if current.strip():
                blocks.append(current.strip())
            current = None

    for line in raw.split("\n"):
        if not line.strip():
            continue
        job_match = _LEADING_PREFIX_RE.match(line)
        job_id = job_match.group(1) if job_match else None
        if task_id and job_id and job_id.lower() != task_id.lower():
            continue
        content = line[job_match.end():] if job_match else line
        content = _BRACKET_TIME_RE.sub("", content)
        stripped = content.strip()
        if not stripped:
            continue
        if _PROGRESS_RE.search(stripped) and _DURATION_RE.search(stripped):
            continue
        header = _RICH_HEADER_RE.match(stripped)
        if header:
            flush()
            body = _RICH_TAIL_RE.sub("", header.group(2)).strip()
            current = body
            continue
        if content[:1].isspace():
            # Rich continuation fragment of the current console record.
            if current is None:
                current = stripped
            else:
                current += stripped
            continue
        flush()
        blocks.append(stripped)
    flush()
    return "\n".join(blocks)


def _label_matches(text: str, label: str):
    for match in re.finditer(label, text, re.I):
        if label == _TOKEN_LABEL and re.search(r"\bTotal\s*$", text[max(0, match.start()-80):match.start()], re.I):
            continue
        yield match


def _extract_section(text: str, label: str) -> Optional[Dict[str, Optional[int]]]:
    matches = list(_label_matches(text, label))
    if not matches:
        return None
    last = matches[-1]
    start = last.end()
    limit = min(len(text), start + 400)
    tail = text[start:limit]
    next_label = _NEXT_LABEL_RE.search(tail)
    if next_label:
        tail = tail[:next_label.start()]
    count = r"(\S+)"
    cached_match = re.search(r"Cache\s*Hit\s*Prompt\s*" + count, tail, re.I)
    cached = _parse_count(cached_match.group(1)) if cached_match else None
    without_cached = re.sub(r"Cache\s*Hit\s*Prompt\s*" + count, " ", tail, flags=re.I)
    total_match = re.search(r"Total\s*" + count, without_cached, re.I)
    prompt_match = re.search(r"Prompt\s*" + count, without_cached, re.I)
    completion_match = re.search(r"Completion\s*" + count, without_cached, re.I)
    def repeated_conflict(pattern: str) -> bool:
        values = [_parse_count(m.group(1)) for m in re.finditer(pattern + count, tail, re.I)]
        return len(values) > 1 and (None in values or len(set(values)) > 1)
    total = _parse_count(total_match.group(1)) if total_match else None
    prompt = _parse_count(prompt_match.group(1)) if prompt_match else None
    completion = _parse_count(completion_match.group(1)) if completion_match else None
    invalid = any(match is not None and value is None for match, value in (
        (cached_match, cached), (total_match, total), (prompt_match, prompt),
        (completion_match, completion))) or bool(
            re.search(r"Cache\s*Hit\s*Prompt\b", tail, re.I) and not cached_match
        ) or any(repeated_conflict(pattern) for pattern in (
            r"Cache\s*Hit\s*Prompt\s*", r"(?<!Hit\s)Prompt\s*",
            r"Completion\s*", r"Total\s*"))
    if total is None and prompt is None and completion is None and cached is None:
        return None
    return {
        "total_tokens": total,
        "prompt_tokens": prompt,
        "cached_input_tokens": cached,
        "completion_tokens": completion,
        "_invalid": invalid,
    }


def _section_to_public(raw: Optional[Dict[str, Optional[int]]]) -> Optional[Dict[str, Optional[int]]]:
    if not raw:
        return None
    section = {
        "input_tokens": raw.get("prompt_tokens"),
        "cached_input_tokens": raw.get("cached_input_tokens"),
        "output_tokens": raw.get("completion_tokens"),
        "total_tokens": raw.get("total_tokens"),
    }
    if all(section[key] is None for key in section):
        return None
    return section


def parse_usage_from_log(
    log_texts: Iterable[Any], task_id: Optional[str] = None
) -> Dict[str, Any]:
    """Parse token usage from task-scoped engine logs.

    ``Main Translator`` and ``Total Token Usage`` are kept separately and
    never added together; top-level usage uses Total when present, otherwise
    Main.  Missing information stays ``None`` with a reason code.
    """
    normalized = "\n".join(
        norm for norm in (normalize_log_text(text, task_id) for text in log_texts if text) if norm
    )
    main_raw = _extract_section(normalized, _MAIN_LABEL)
    total_raw = _extract_section(normalized, _TOTAL_LABEL)
    if main_raw is None and total_raw is None:
        # Older/variant logs may print a single unnamed usage block.
        single = _extract_section(normalized, _TOKEN_LABEL)
        if single is not None:
            total_raw = single
    main = _section_to_public(main_raw)
    total = _section_to_public(total_raw)
    top = total or main
    if top is None:
        return {
            "input_tokens": None,
            "cached_input_tokens": None,
            "output_tokens": None,
            "total_tokens": None,
            "source": "unavailable",
            "reason": "token_usage_not_found",
            "main_translator": None,
            "total_token_usage": None,
        }
    return {
        **top,
        "source": "engine_log",
        "reason": None,
        "main_translator": main,
        "total_token_usage": total,
    }


def _conflicting_usage_records(log_texts: Iterable[Any], task_id: Optional[str]) -> bool:
    """Identical whole-stream copies are one capture; repeated records may be retries."""
    streams = list(dict.fromkeys(normalize_log_text(t, task_id) for t in log_texts if t))
    legacy, total = set(), set()
    for text in streams:
        for label, target in ((_TOKEN_LABEL, legacy), (_TOTAL_LABEL, total)):
            for marker in _label_matches(text, label):
                tail = text[marker.end():]
                next_marker = _NEXT_LABEL_RE.search(tail)
                block = text[marker.start():marker.end()] + (tail[:next_marker.start()] if next_marker else tail)
                section = _extract_section(block, label)
                target.add(tuple(section.get(k) for k in
                    ("total_tokens", "prompt_tokens", "cached_input_tokens", "completion_tokens")) if section else None)
    if legacy and total and legacy != total:
        return True
    for label in (_TOTAL_LABEL, _MAIN_LABEL, _TOKEN_LABEL):
        observed = set()
        for text in streams:
            markers = list(_label_matches(text, label))
            if len(markers) > 1:
                return True
            if markers:
                section = _extract_section(text[markers[0].start():], label)
                observed.add(tuple(section.get(k) for k in
                    ("total_tokens", "prompt_tokens", "cached_input_tokens", "completion_tokens"))
                    if section else None)
        if len(observed) > 1:
            return True
    return False


def _invalid_usage_records(log_texts: Iterable[Any], task_id: Optional[str]) -> bool:
    for raw in log_texts:
        text = normalize_log_text(raw, task_id)
        for label in (_TOTAL_LABEL, _MAIN_LABEL, _TOKEN_LABEL):
            for marker in _label_matches(text, label):
                section = _extract_section(text[marker.start():], label)
                if section is None or section.get("_invalid"):
                    return True
                if any(section.get(k) is None for k in ("total_tokens", "prompt_tokens", "completion_tokens")):
                    return True
                if section["total_tokens"] != section["prompt_tokens"] + section["completion_tokens"]:
                    return True
                if section.get("cached_input_tokens") is not None and section["cached_input_tokens"] > section["prompt_tokens"]:
                    return True
    return False


def _layer_conflicts(main: Any, total: Any) -> bool:
    if not isinstance(main, dict) or not isinstance(total, dict):
        return False
    for key in ("input_tokens", "cached_input_tokens", "output_tokens", "total_tokens"):
        a, b = main.get(key), total.get(key)
        if a is not None and b is not None and a > b:
            return True
    return False


def provider_from_endpoint(service: Any, api_url: Any) -> Optional[str]:
    """Only explicit, canonical endpoints identify a billing provider."""
    if not isinstance(service, str) or not isinstance(api_url, str) or not api_url.strip():
        return None
    try:
        endpoint = urlsplit(api_url.strip() if "://" in api_url else "https://" + api_url.strip())
        if endpoint.scheme != "https" or endpoint.username or endpoint.password or endpoint.port not in (None, 443):
            return "provider_uncertain"
        host = (endpoint.hostname or "").lower().rstrip(".")
    except ValueError:
        return "provider_uncertain"
    provider = {"api.openai.com": "openai", "api.deepseek.com": "deepseek",
                "api.siliconflow.cn": "siliconflow", "dashscope.aliyuncs.com": "aliyun"}.get(host)
    service_name = service.strip().lower()
    fixed = {"deepseek": "deepseek", "siliconflow": "siliconflow", "silicon": "siliconflow",
             "aliyundashscope": "aliyun"}.get(service_name)
    if not fixed and service_name not in ("openai", "openailiked", "openaicompatible", "openai-compatible"):
        return "provider_uncertain"
    if fixed and provider and fixed != provider:
        return "provider_conflict"
    return provider or "provider_uncertain"


def parse_timing_from_log(
    log_texts: Iterable[Any], task_id: Optional[str] = None
) -> Optional[float]:
    normalized = "\n".join(
        norm for norm in (normalize_log_text(text, task_id) for text in log_texts if text) if norm
    )
    matches = list(_TIME_COST_RE.finditer(normalized))
    if not matches:
        return None
    try:
        value = float(matches[-1].group(1))
    except (TypeError, ValueError):
        return None
    return value if value >= 0 else None


def _models_from_log(log_texts: Iterable[Any], task_id: Optional[str] = None) -> set:
    models = set()
    for text in log_texts:
        if not text:
            continue
        for match in _MODEL_RE.finditer(normalize_log_text(text, task_id)):
            model = _safe_label(match.group(1))
            if model:
                models.add(model)
    return models


def parse_model_from_log(log_texts: Iterable[Any], task_id: Optional[str] = None) -> Optional[str]:
    models = _models_from_log(log_texts, task_id)
    return next(iter(models)) if len(models) == 1 else None


def default_pricing() -> Dict[str, Any]:
    return copy.deepcopy(DEFAULT_PRICING)


def _merge_pricing(base: Dict[str, Any], override: Any) -> Dict[str, Any]:
    if not isinstance(override, dict):
        return base
    merged = copy.deepcopy(base)
    if isinstance(override.get("version"), str) and override["version"].strip():
        merged["version"] = _safe_label(override["version"]) or merged["version"]
    if isinstance(override.get("source"), str) and override["source"].strip():
        merged["source"] = _safe_label(override["source"]) or merged["source"]
    for section in ("models", "providers"):
        incoming = override.get(section)
        if not isinstance(incoming, dict):
            continue
        target = merged.setdefault(section, {})
        if section == "models":
            for name, price in incoming.items():
                if isinstance(name, str) and isinstance(price, dict):
                    target[name] = price
        else:
            for provider, models in incoming.items():
                if not isinstance(provider, str) or not isinstance(models, dict):
                    continue
                slot = target.setdefault(provider, {})
                if isinstance(slot, dict):
                    for name, price in models.items():
                        if isinstance(name, str) and isinstance(price, dict):
                            slot[name] = price
    return merged


def load_pricing(config_dir: Optional[str] = None) -> Dict[str, Any]:
    """Load an explicitly configured local price map."""
    pricing = default_pricing()
    override_path = os.environ.get("PDF2ZH_PRICING_FILE", "").strip()
    if not override_path and config_dir:
        candidate = os.path.join(str(config_dir), "pricing.json")
        if os.path.isfile(candidate):
            override_path = candidate
    if override_path and os.path.isfile(override_path):
        try:
            with open(override_path, "r", encoding="utf-8") as handle:
                override = json.load(handle)
            pricing = _merge_pricing(pricing, override)
            if pricing.get("source") == DEFAULT_PRICING_SOURCE:
                pricing["source"] = "config_pricing"
        except (OSError, ValueError, TypeError):
            # Invalid optional config never breaks translation.
            pass
    return pricing


def _price_lookup(
    pricing: Dict[str, Any], model: Optional[str], provider: Optional[str] = None
) -> Optional[Dict[str, Any]]:
    if not model:
        return None
    if not provider and "/" in model:
        return None
    models = pricing.get("models") if isinstance(pricing.get("models"), dict) else {}
    providers = pricing.get("providers") if isinstance(pricing.get("providers"), dict) else {}
    candidates = []
    if provider:
        provider_models = providers.get(provider)
        if isinstance(provider_models, dict):
            candidates.append(provider_models)
    if "/" in model:
        prov, bare = model.split("/", 1)
        if provider and provider != prov:
            return None
        provider_models = providers.get(prov)
        if isinstance(provider_models, dict):
            candidates.append({bare: provider_models.get(bare), model: provider_models.get(bare)})
        if not provider or prov == provider:
            candidates.append({model: models.get(model)})
    if not provider and "/" not in model:
        # A bare generic price is safe only when no provider-specific table
        # identifies the same model with potentially different pricing.
        if not any(isinstance(table, dict) and model in table for table in providers.values()):
            candidates.append(models)
    elif provider and model.startswith(provider + "/"):
        candidates.append({model: models.get(model)})
    elif provider:
        candidates.append(models)
    for table in candidates:
        if not isinstance(table, dict):
            continue
        entry = table.get(model)
        if isinstance(entry, dict):
            return entry
        if "/" in model:
            bare = model.split("/", 1)[1]
            entry = table.get(bare)
            if isinstance(entry, dict):
                return entry
    return None


def estimate_cost(
    model: Optional[str],
    usage: Dict[str, Any],
    pricing: Optional[Dict[str, Any]] = None,
    provider: Optional[str] = None,
) -> Dict[str, Any]:
    """Estimate USD cost from top-level usage; never fabricates zeros."""
    pricing = pricing if isinstance(pricing, dict) else default_pricing()
    source = _safe_label(pricing.get("source")) or DEFAULT_PRICING_SOURCE
    version = _safe_label(pricing.get("version")) or DEFAULT_PRICING_VERSION
    unavailable = {
        "estimated_usd": None,
        "pricing_source": None,
        "pricing_version": None,
        "is_estimate": False,
    }
    if not model:
        return {**unavailable, "reason": "model_unknown"}
    entry = _price_lookup(pricing, model, provider)
    if not entry:
        return {
            **unavailable,
            "pricing_source": source,
            "pricing_version": version,
            "reason": "model_pricing_not_configured",
        }
    input_rate = _number(entry.get("input_per_million"))
    output_rate = _number(entry.get("output_per_million"))
    cached_rate = _number(entry.get("cached_input_per_million"))
    if input_rate is None or output_rate is None or cached_rate is None:
        return {
            **unavailable,
            "pricing_source": source,
            "pricing_version": version,
            "reason": "pricing_entry_invalid",
        }
    prompt = _number(usage.get("input_tokens"), integer=True)
    completion = _number(usage.get("output_tokens"), integer=True)
    cached = _number(usage.get("cached_input_tokens"), integer=True)
    total = _number(usage.get("total_tokens"), integer=True)
    if any(usage.get(k) is not None and _number(usage.get(k), integer=True) is None
           for k in ("input_tokens", "output_tokens", "cached_input_tokens", "total_tokens")):
        return {**unavailable, "reason": "invalid_usage"}
    if prompt is None or completion is None:
        return {
            **unavailable,
            "pricing_source": source,
            "pricing_version": version,
            "reason": "usage_incomplete_for_cost",
        }
    if total is not None and total != prompt + completion:
        return {**unavailable, "reason": "inconsistent_usage_total"}
    if cached is None:
        if cached_rate != input_rate:
            return {**unavailable, "pricing_source": source, "pricing_version": version,
                    "reason": "cached_usage_unknown"}
        cached = 0  # Rates are identical; the sum is unchanged.
    if cached > prompt:
        return {
            **unavailable,
            "pricing_source": source,
            "pricing_version": version,
            "reason": "cached_tokens_exceed_prompt",
        }
    estimated = (
        (prompt - cached) * input_rate
        + cached * cached_rate
        + completion * output_rate
    ) / 1_000_000
    if not math.isfinite(estimated):
        return {**unavailable, "reason": "cost_calculation_invalid"}
    return {
        "estimated_usd": round(estimated, 9),
        "pricing_source": source,
        "pricing_version": version,
        "is_estimate": True,
        "reason": None,
        "billing_note": "Estimated from token usage and pricing map; not actual provider billing.",
    }


def _normalize_structured_usage(raw: Any) -> Optional[Dict[str, Any]]:
    if not isinstance(raw, dict):
        return None
    usage = raw.get("usage") if isinstance(raw.get("usage"), dict) else raw
    if not isinstance(usage, dict):
        return None
    section = {
        "input_tokens": _number(usage.get("input_tokens"), integer=True),
        "cached_input_tokens": _number(usage.get("cached_input_tokens"), integer=True),
        "output_tokens": _number(usage.get("output_tokens"), integer=True),
        "total_tokens": _number(usage.get("total_tokens"), integer=True),
    }
    if all(section[key] is None for key in section):
        return None
    main = usage.get("main_translator")
    total = usage.get("total_token_usage")
    normalized_main = None
    normalized_total = None
    for key, target in ((main, "main"), (total, "total")):
        if isinstance(key, dict):
            public = {
                "input_tokens": _number(key.get("input_tokens"), integer=True),
                "cached_input_tokens": _number(key.get("cached_input_tokens"), integer=True),
                "output_tokens": _number(key.get("output_tokens"), integer=True),
                "total_tokens": _number(key.get("total_tokens"), integer=True),
            }
            if any(v is not None for v in public.values()):
                if target == "main":
                    normalized_main = public
                else:
                    normalized_total = public
    return {
        **section,
        "source": "structured_engine",
        "reason": None,
        "main_translator": normalized_main,
        "total_token_usage": normalized_total,
        "model": _safe_label(usage.get("model")),
    }


def _structured_usage_issue(raw: Any) -> Optional[str]:
    if not isinstance(raw, dict):
        return None
    if "usage" in raw and not isinstance(raw["usage"], dict):
        return "invalid_structured_usage"
    usage = raw.get("usage") if isinstance(raw.get("usage"), dict) else raw
    keys = ("input_tokens", "cached_input_tokens", "output_tokens", "total_tokens")
    if not any(k in usage for k in keys) and not any(k in usage for k in ("main_translator", "total_token_usage")):
        return "incomplete_structured_usage" if "usage" in raw else None
    if usage.get("input_tokens") is None or usage.get("output_tokens") is None:
        return "incomplete_structured_usage"
    for section in (usage, usage.get("main_translator"), usage.get("total_token_usage")):
        if section is None:
            continue
        if not isinstance(section, dict):
            return "invalid_structured_usage"
        if any(section.get(k) is not None and _number(section.get(k), integer=True) is None for k in keys):
            return "invalid_structured_usage"
        prompt, cached, completion, total = (section.get(k) for k in keys)
        if prompt is not None and cached is not None and cached > prompt:
            return "invalid_structured_usage"
        if total is not None and (prompt is None or completion is None or total != prompt + completion):
            return "invalid_structured_usage"
    total_layer = usage.get("total_token_usage")
    if isinstance(total_layer, dict):
        for key in keys:
            if usage.get(key) is not None and total_layer.get(key) is not None and usage[key] != total_layer[key]:
                return "inconsistent_structured_layers"
    if _layer_conflicts(usage.get("main_translator"), total_layer if isinstance(total_layer, dict) else usage):
        return "inconsistent_structured_layers"
    return None


def build_translation_stats(
    task_id: Optional[str] = None,
    task_record: Optional[Dict[str, Any]] = None,
    log_texts: Optional[Iterable[Any]] = None,
    structured: Any = None,
    server_seconds: Optional[float] = None,
    pricing: Optional[Dict[str, Any]] = None,
    config_dir: Optional[str] = None,
    provider: Optional[str] = None,
) -> Dict[str, Any]:
    """Build the public ``translationStats`` object attached to task results."""
    task_record = task_record if isinstance(task_record, dict) else {}
    texts = [text for text in (log_texts or []) if text]
    pricing = pricing if isinstance(pricing, dict) else load_pricing(config_dir)

    structured_root = structured if isinstance(structured, dict) else None
    structured_issue = ("invalid_structured_usage" if structured is not None and structured_root is None
                        else _structured_usage_issue(structured_root))
    structured_usage = _normalize_structured_usage(structured_root)
    if structured_usage is None and "usage" in task_record and not isinstance(task_record.get("usage"), dict):
        structured_issue = "invalid_structured_usage"
    if structured_usage is None and isinstance(task_record.get("usage"), dict):
        if not structured_issue:
            structured_issue = _structured_usage_issue({"usage": task_record.get("usage")})
            structured_usage = _normalize_structured_usage(task_record.get("usage"))
    structured_model = None

    if structured_usage is not None:
        structured_model = structured_usage.get("model")
        usage = {
            "model": None,
            **{key: structured_usage.get(key) for key in (
                "input_tokens", "cached_input_tokens", "output_tokens", "total_tokens"
            )},
            "source": "structured_engine",
            "reason": None,
            "main_translator": structured_usage.get("main_translator"),
            "total_token_usage": structured_usage.get("total_token_usage"),
        }
        log_model = None
    else:
        parsed = parse_usage_from_log(texts, task_id)
        log_model = parse_model_from_log(texts, task_id)
        usage = {"model": None, **parsed}

    model = None
    for candidate in (
        structured_root.get("model") if structured_root else None,
        structured_model,
        log_model,
        task_record.get("modelName"),
        task_record.get("model"),
    ):
        model = _safe_label(candidate)
        if model:
            break
    usage["model"] = model

    # Timing: Server-measured elapsed time and engine-reported time are
    # distinct.  The plugin replaces end_to_end_seconds with the client-side
    # wall-clock value when it has one.
    engine_seconds = None
    if isinstance(structured_root, dict):
        structured_timing = structured_root.get("timing")
        if isinstance(structured_timing, dict):
            engine_seconds = _number(structured_timing.get("engine_seconds"))
        if engine_seconds is None:
            engine_seconds = _number(structured_root.get("engine_seconds"))
    if engine_seconds is None:
        engine_seconds = parse_timing_from_log(texts, task_id)
    if engine_seconds is None and isinstance(task_record.get("engineSeconds"), (int, float)):
        engine_seconds = _number(task_record.get("engineSeconds"))
    server_value = _number(server_seconds)
    if server_value is None and isinstance(task_record.get("serverSeconds"), (int, float)):
        server_value = _number(task_record.get("serverSeconds"))
    timing_reason = None
    if server_value is None and engine_seconds is None:
        timing_reason = "timing_not_reported"
    timing = {
        "server_seconds": round(server_value, 3) if server_value is not None else None,
        "end_to_end_seconds": None,
        "engine_seconds": round(engine_seconds, 3) if engine_seconds is not None else None,
        "reason": timing_reason,
    }

    conflicting = structured_usage is None and _conflicting_usage_records(texts, task_id)
    if conflicting:
        usage.update({"input_tokens": None, "cached_input_tokens": None,
                      "output_tokens": None, "total_tokens": None,
                      "source": "unavailable", "reason": "multiple_usage_records_uncertain",
                      "main_translator": None, "total_token_usage": None})
    invalid_log = structured_usage is None and not conflicting and usage.get("source") == "engine_log" and (
        _invalid_usage_records(texts, task_id) or
        _layer_conflicts(usage.get("main_translator"), usage.get("total_token_usage")) or
        usage.get("input_tokens") is None or usage.get("output_tokens") is None or
        usage.get("total_tokens") is None or
        usage["total_tokens"] != usage["input_tokens"] + usage["output_tokens"] or
        (usage.get("cached_input_tokens") is not None and usage["cached_input_tokens"] > usage["input_tokens"]))
    if invalid_log:
        usage.update({"input_tokens": None, "cached_input_tokens": None,
                      "output_tokens": None, "total_tokens": None,
                      "source": "unavailable", "reason": "invalid_or_incomplete_log_usage",
                      "main_translator": None, "total_token_usage": None})
    if structured_issue:
        usage.update({"input_tokens": None, "cached_input_tokens": None,
                      "output_tokens": None, "total_tokens": None,
                      "source": "unavailable", "reason": structured_issue,
                      "main_translator": None, "total_token_usage": None})

    cost = estimate_cost(
        model,
        {key: usage.get(key) for key in (
            "input_tokens", "cached_input_tokens", "output_tokens", "total_tokens"
        )},
        pricing=pricing,
        provider=provider or _safe_label(task_record.get("provider")),
    )
    if provider in ("provider_conflict", "provider_uncertain"):
        cost = {"estimated_usd": None, "pricing_source": None, "pricing_version": None,
                "is_estimate": False, "reason": "provider_identity_" + provider.removeprefix("provider_")}
    recorded_provider = _safe_label(task_record.get("provider"))
    if provider and recorded_provider and provider != recorded_provider:
        cost = {"estimated_usd": None, "pricing_source": None, "pricing_version": None,
                "is_estimate": False, "reason": "provider_identity_conflict"}
    if structured_issue:
        cost = {"estimated_usd": None, "pricing_source": None, "pricing_version": None,
                "is_estimate": False, "reason": structured_issue}
    elif conflicting:
        cost = {"estimated_usd": None, "pricing_source": None, "pricing_version": None,
                "is_estimate": False, "reason": "multiple_usage_records_uncertain"}
    elif invalid_log:
        cost = {"estimated_usd": None, "pricing_source": None, "pricing_version": None,
                "is_estimate": False, "reason": "invalid_or_incomplete_log_usage"}
    model_candidates = {value for value in (_safe_label(structured_root.get("model")) if structured_root else None,
                        structured_model, _safe_label(task_record.get("modelName")),
                        _safe_label(task_record.get("model"))) if value}
    model_candidates.update(_models_from_log(texts, task_id))
    if len(model_candidates) > 1:
        cost = {"estimated_usd": None, "pricing_source": None, "pricing_version": None,
                "is_estimate": False, "reason": "multiple_models_uncertain"}
    if not isinstance(cost.get("billing_note"), str):
        cost["billing_note"] = (
            "Estimated from token usage and pricing map; not actual provider billing."
        )
    available = usage.get("source") != "unavailable" and any(
        usage.get(key) is not None
        for key in ("input_tokens", "cached_input_tokens", "output_tokens", "total_tokens")
    )
    return {
        "usage": usage,
        "timing": timing,
        "cost": cost,
        "available": bool(available),
    }


def parse_usage_from_task_log(task_id: str, config_dir: Optional[str] = None,
                              task_record: Optional[Dict[str, Any]] = None,
                              server_seconds: Optional[float] = None,
                              provider: Optional[str] = None) -> Dict[str, Any]:
    """Convenience helper used by tests and task APIs to read one task log."""
    from utils.execute import get_task_log_lines
    from utils.log_tee import task_output

    texts = []
    for reader in (lambda: task_output(task_id),
                   lambda: "\n".join(get_task_log_lines(task_id, max_lines=400))):
        try:
            texts.append(reader())
        except Exception:
            pass
    return build_translation_stats(task_id=task_id, task_record=task_record, log_texts=texts,
                                   config_dir=config_dir, server_seconds=server_seconds, provider=provider)
