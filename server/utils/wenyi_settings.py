"""Validate native Wenyi options and the plugin's DeepSeek credential."""

from typing import Any

WENYI_MODEL = "deepseek-flash"

_FIELDS = {
    "pipeline": {
        "book_understanding",
        "translation_mode",
        "polish",
        "review",
        "annotation_alignment",
    },
    "output": {"bilingual_order"},
    "model": {"thinking", "reasoning_effort"},
}


def wenyi_api_key(value: Any) -> str:
    """Accept only a DeepSeek key; never inherit the Server's credentials."""
    if not isinstance(value, dict) or value.get("service") != "deepseek":
        raise ValueError("Configure and activate a DeepSeek API key in the plugin")
    key = value.get("apiKey")
    if (
        not isinstance(key, str)
        or not key.strip()
        or len(key) > 4096
        or any(character in key for character in ("\x00", "\r", "\n"))
    ):
        raise ValueError("Configure and activate a valid DeepSeek API key in the plugin")
    return key.strip()


def normalize_wenyi_options(value: Any) -> dict[str, Any]:
    """Reject unknown keys instead of silently accepting PDF2zh options or credentials."""
    if not isinstance(value, dict) or value.keys() - (_FIELDS.keys() | {"prompt_genre"}):
        raise ValueError(
            "Unsupported Wenyi settings; expected prompt_genre, pipeline, output or model"
        )
    genre = value.get("prompt_genre", "academic")
    if not isinstance(genre, str) or genre not in {"academic", "literary"}:
        raise ValueError("Wenyi prompt_genre must be academic or literary")
    result: dict[str, Any] = {
        "prompt_genre": genre,
        "pipeline": {
            "book_understanding": False,
            "translation_mode": "standard",
            "polish": False,
            "review": False,
            "annotation_alignment": False,
        },
        "output": {"bilingual_order": "target_first"},
    }
    for section, allowed in _FIELDS.items():
        fields = value.get(section, {})
        if not isinstance(fields, dict) or fields.keys() - allowed:
            raise ValueError(f"Unsupported Wenyi {section} settings")
        fields = dict(fields)
        for key, item in fields.items():
            if key == "reasoning_effort":
                if not isinstance(item, str) or item not in {"low", "high", "max"}:
                    raise ValueError("Wenyi reasoning_effort must be low/high/max")
            elif key == "translation_mode":
                if item == "best_of_three":
                    item = fields[key] = "three_draft_synthesis"
                if not isinstance(item, str) or item not in {"standard", "three_draft_synthesis"}:
                    raise ValueError("Wenyi translation_mode must be standard or three_draft_synthesis")
            elif key == "bilingual_order":
                if not isinstance(item, str) or item not in {"target_first", "source_first"}:
                    raise ValueError("Wenyi bilingual_order must be target_first or source_first")
            elif not isinstance(item, bool):
                raise ValueError(f"Wenyi {key} must be a boolean")
        if fields:
            result.setdefault(section, {}).update(fields)
    pipeline = result.get("pipeline", {})
    if pipeline.get("translation_mode") == "three_draft_synthesis" and pipeline.get("polish") is False:
        raise ValueError("Wenyi three_draft_synthesis requires polish to be enabled")
    return result


def llm_config(options: dict[str, Any]) -> dict[str, Any]:
    """Override only the fixed DeepSeek preset; never accept client connection details."""
    result: dict[str, Any] = {"preset": "deepseek"}
    if options.get("model"):
        # The preset registers this connection/model profile and routes every
        # operation to it; replacing its options keeps the routes unchanged.
        # Wenyi 1.7.1+ discards unknown profile shapes and falls back to preset defaults.
        result["models"] = {f"deepseek/{WENYI_MODEL}": {"options": dict(options["model"])}}
    return result
