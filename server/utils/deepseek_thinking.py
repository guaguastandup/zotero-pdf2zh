from __future__ import annotations

import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import toml

from utils.error_catalog import EngineSetupError
from utils.next_runtime import NEXT_MODULES

THINKING_MODE_FIELD = "deepseek_thinking_mode"
REASONING_EFFORT_FIELD = "deepseek_reasoning_effort"
JSON_MODE_FIELD = "deepseek_enable_json_mode"
THINKING_MODE_FLAG = "--deepseek-thinking-mode"
REASONING_EFFORT_FLAG = "--deepseek-reasoning-effort"
FLASH_PATCH_FLAG = "--zotero-deepseek-flash-patch"
# low 等档位在 2.10.x 会被上游启动校验硬拒(API 本身三档全收); 该 flag 让
# table_runner 子进程安装校验绕过补丁。flag 机制同 FLASH_PATCH_FLAG。
EFFORT_PATCH_FLAG = "--zotero-deepseek-effort-patch"

# Keep DeepSeek choices aligned with the plugin and Wenyi.
DEEPSEEK_EFFORT_VALUES = ("low", "high", "max")

_RUNTIME_CAPABILITY_CACHE: dict[tuple[str, ...], bool] = {}

_DEEPSEEK_DETAIL_SECTION_RE = re.compile(
    r'^[ \t]*\[[ \t]*(?:deepseek_detail|"deepseek_detail"|\'deepseek_detail\')[ \t]*\]'
)
_TABLE_HEADER_RE = re.compile(r'^[ \t]*\[')
_THINKING_FIELD_LINE_RE = re.compile(
    r'^[ \t]*(?:'
    r'deepseek_thinking_mode|deepseek_reasoning_effort|'
    r'"deepseek_thinking_mode"|"deepseek_reasoning_effort"|'
    r"'deepseek_thinking_mode'|'deepseek_reasoning_effort'"
    r')[ \t]*=[ \t]*(?:'
    r'"(?:[^"\\\r\n]|\\.)*"|'
    r"'[^'\r\n]*'"
    r')[ \t]*(?:#.*)?(?:\r?\n)?$'
)


def is_deepseek_v4_model(model: Any) -> bool:
    return str(model or "").strip().startswith("deepseek-v4-")


def is_deepseek_flash_model(model: Any) -> bool:
    """Only the officially documented new model, never a wildcard prefix."""
    return str(model or "").strip() == "deepseek-flash"


# Plugin prefs default to 10. The server fallback, used when that field is
# missing, is 4. Either value means the user has not chosen a rate.
FLASH_STOCK_QPS = frozenset({4, 10})
# Official account concurrency for deepseek-flash is 2500 in-flight requests.
# 16 is the largest concurrency already measured here with zero HTTP 429s.
FLASH_CONCURRENCY = 16


def flash_concurrency(qps: int, pool_size: int, model: Any) -> tuple[int, int]:
    """Use more parallel requests for untouched deepseek-flash defaults.

    A non-zero pool size or any QPS other than the stock 4/10 is an explicit
    choice and is left alone. deepseek-v4-flash and deepseek-v4-pro are not
    this model: the former is a legacy alias, and Pro's documented ceiling is
    500 rather than 2500.
    """
    if not is_deepseek_flash_model(model) or pool_size != 0 or qps not in FLASH_STOCK_QPS:
        return qps, pool_size
    return FLASH_CONCURRENCY, pool_size


def is_deepseek_thinking_model(model: Any) -> bool:
    return is_deepseek_v4_model(model) or is_deepseek_flash_model(model)


def resolved_thinking_mode(value: Any) -> str:
    """Treat missing/legacy empty values as disabled (no thinking)."""
    mode = str(value or "disabled").strip().lower()
    if mode in {"", "null", "none"}:
        return "disabled"
    if mode not in {"enabled", "disabled"}:
        raise ValueError("DeepSeek V4 思考模式只能是 enabled 或 disabled。")
    return mode


def thinking_runtime_policy(mode: Any, supported: bool) -> str:
    """Decide how to handle a V4 request against the actual runtime.

    - ``pass-flags``: runtime understands thinking controls; send them explicitly
    - ``block``: runtime cannot honor the selected mode, including disabled

    Omitting the controls is not equivalent to disabling thinking: DeepSeek
    enables it by default. An old runtime must not silently change the choice.
    """
    resolved_thinking_mode(mode)
    if supported:
        return "pass-flags"
    return "block"


def normalize_deepseek_extra_data(llm_api: dict, old_config: dict) -> str:
    """Normalize request-scoped DeepSeek controls and return the effective model.

    The plugin uses extraData as its generic transport. For V4 we always make
    thinking explicit so an older saved configuration cannot accidentally fall
    back to the provider's thinking default. For non-V4 models the V4-only
    fields are removed before writing the pdf2zh_next configuration.
    """
    extra_data = llm_api.get("extraData")
    if not isinstance(extra_data, dict):
        extra_data = {}
    else:
        extra_data = dict(extra_data)

    # Older editors persisted a private consent marker. The saved mode now
    # carries the user's choice; this marker is not an upstream setting.
    extra_data.pop("deepseek_thinking_explicit_opt_in", None)

    configured_model = (
        old_config.get("deepseek_detail", {}).get("deepseek_model", "")
        if isinstance(old_config.get("deepseek_detail", {}), dict)
        else ""
    )
    effective_model = str(llm_api.get("model") or configured_model or "").strip()
    if effective_model.casefold() == "deepseek-flash" and not is_deepseek_flash_model(
        effective_model
    ):
        raise ValueError(
            "DeepSeek 模型名区分大小写，请使用精确名称 deepseek-flash；"
            "为避免思考参数被忽略，本次没有发起 API 请求。"
        )

    if not is_deepseek_thinking_model(effective_model):
        extra_data.pop(THINKING_MODE_FIELD, None)
        extra_data.pop(REASONING_EFFORT_FIELD, None)
        llm_api["extraData"] = extra_data
        return effective_model

    mode = resolved_thinking_mode(extra_data.get(THINKING_MODE_FIELD))
    extra_data[THINKING_MODE_FIELD] = mode
    # BabelDOC asks for JSON on batched paragraphs. Without this flag the
    # provider call omits response_format, a parse failure keeps the English
    # source, and the HTTP job still returns success. Official DeepSeek accepts
    # json_object; an explicit false still opts out. OpenAI-compatible proxies
    # are a different service and are not changed here.
    raw_json_mode = extra_data.get(JSON_MODE_FIELD)
    if raw_json_mode is None or str(raw_json_mode).strip() == "":
        extra_data[JSON_MODE_FIELD] = True

    if mode == "enabled":
        effort = str(extra_data.get(REASONING_EFFORT_FIELD) or "high").strip().lower()
        if effort not in DEEPSEEK_EFFORT_VALUES:
            raise ValueError("DeepSeek reasoning effort 不在支持的档位中。")
        extra_data[REASONING_EFFORT_FIELD] = effort
    else:
        extra_data.pop(REASONING_EFFORT_FIELD, None)

    llm_api["extraData"] = extra_data
    return effective_model


def remove_stale_thinking_fields(translator: dict, effective_model: str) -> None:
    if is_deepseek_thinking_model(effective_model):
        return
    translator.pop(THINKING_MODE_FIELD, None)
    translator.pop(REASONING_EFFORT_FIELD, None)


def strip_thinking_fields_from_config(config_path: str) -> None:
    """Best-effort rollback for runtimes that do not understand V4 fields."""
    try:
        config_data = toml.load(config_path)
        detail = config_data.get("deepseek_detail")
        if not isinstance(detail, dict):
            return
        fields = [
            key
            for key in (THINKING_MODE_FIELD, REASONING_EFFORT_FIELD)
            if key in detail
        ]
        if not fields:
            return

        with open(config_path, "r", encoding="utf-8", newline="") as handle:
            original_text = handle.read()
        kept_lines = []
        in_detail = False
        for line in original_text.splitlines(keepends=True):
            if _DEEPSEEK_DETAIL_SECTION_RE.match(line):
                in_detail = True
            elif _TABLE_HEADER_RE.match(line):
                in_detail = False
            if in_detail and _THINKING_FIELD_LINE_RE.match(line):
                continue
            kept_lines.append(line)
        cleaned_text = "".join(kept_lines)
        try:
            cleaned_detail = toml.loads(cleaned_text).get("deepseek_detail")
        except Exception:
            cleaned_detail = None
        fields_removed = isinstance(cleaned_detail, dict) and not any(
            key in cleaned_detail for key in fields
        )

        with open(config_path, "w", encoding="utf-8", newline="") as handle:
            if fields_removed:
                # Keep comments, ordering and formatting in the user's config.
                handle.write(cleaned_text)
            else:
                # Multiline or inline-table values cannot be removed line by line.
                for key in fields:
                    detail.pop(key, None)
                toml.dump(config_data, handle)
        print(
            "🧹 [DeepSeek V4] 当前运行时不支持思考控制；"
            "已从 config.toml 移除仅新版本支持的字段。"
        )
    except Exception as exc:
        print(f"⚠️ [DeepSeek V4] 清理不兼容配置字段失败: {exc}")


def _option_value(cmd: list[str], flag: str) -> str | None:
    for index, value in enumerate(cmd):
        if value == flag and index + 1 < len(cmd):
            return str(cmd[index + 1])
        prefix = flag + "="
        if value.startswith(prefix):
            return value[len(prefix):]
    return None


def _remove_option(cmd: list[str], flag: str) -> list[str]:
    result: list[str] = []
    index = 0
    prefix = flag + "="
    while index < len(cmd):
        value = cmd[index]
        if value == flag:
            index += 2 if index + 1 < len(cmd) else 1
            continue
        if value.startswith(prefix):
            index += 1
            continue
        result.append(value)
        index += 1
    return result


def _invocation_prefix(final_cmd: list[str]) -> list[str]:
    """Return the exact executable prefix used for this pdf2zh_next process."""
    for index, value in enumerate(final_cmd):
        if value == "-m" and index + 1 < len(final_cmd) and final_cmd[index + 1] in NEXT_MODULES:
            return final_cmd[: index + 2]
    return final_cmd[:1]


def _python_for_invocation_prefix(invocation_prefix: list[str]) -> Path | None:
    """Resolve the Python interpreter behind a normal pdf2zh_next launcher."""
    if len(invocation_prefix) >= 3 and invocation_prefix[-2] == "-m" and invocation_prefix[-1] in NEXT_MODULES:
        return Path(invocation_prefix[0])

    raw = invocation_prefix[0] if invocation_prefix else ""
    resolved = shutil.which(raw) or raw
    if not resolved:
        return None
    executable = Path(resolved)
    if not executable.exists():
        return None

    names = ["python.exe"] if os.name == "nt" else ["python", "python3"]
    for name in names:
        candidate = executable.parent / name
        if candidate.exists():
            return candidate
    return None


def _runtime_supports_thinking(
    invocation_prefix: list[str],
    env: dict[str, str] | None = None,
    cwd: str | None = None,
) -> bool:
    isolated = bool(env and env.get("PYTHONNOUSERSITE") == "1")
    cache_key = tuple(
        invocation_prefix
        + ([f"cwd={cwd}"] if cwd else [])
        + [f"isolated={int(isolated)}"]
    )
    if cache_key in _RUNTIME_CAPABILITY_CACHE:
        return _RUNTIME_CAPABILITY_CACHE[cache_key]

    python_path = _python_for_invocation_prefix(invocation_prefix)
    if python_path is not None:
        # Normal uv/conda/system-Python installations can be inspected through
        # their distribution metadata without starting the heavyweight CLI.
        from utils.environment_lifecycle import runtime_supports_deepseek_thinking

        supported = runtime_supports_deepseek_thinking(
            python_path,
            env=env,
            isolated=isolated,
            strict=True,
        )
    else:
        # Opaque standalone executables (notably the optional Windows bundle)
        # have no inspectable Python environment, so --help remains the only
        # capability signal.  Keep this fallback isolated to that path.
        try:
            result = subprocess.run(
                [*invocation_prefix, "--help"],
                capture_output=True,
                text=True,
                timeout=30,
                env=env,
                cwd=cwd,
            )
            output = (result.stdout or "") + "\n" + (result.stderr or "")
            supported = (
                result.returncode == 0
                and THINKING_MODE_FLAG in output
                and REASONING_EFFORT_FLAG in output
            )
        except Exception:
            supported = False

    if supported and isolated:
        _RUNTIME_CAPABILITY_CACHE[cache_key] = True
    return supported


def prepare_deepseek_runtime_command(
    final_cmd: list[str],
    final_env: dict[str, str] | None = None,
) -> list[str]:
    """Validate the actual runtime and map config fields to upstream CLI flags.

    pdf2zh_next generates --deepseek-thinking-mode and
    --deepseek-reasoning-effort from the same DeepSeekSettings fields that are
    accepted in config.toml. Passing them explicitly on the CLI makes the
    runtime behavior match the upstream developer-provided command examples and
    prevents an older runtime from silently ignoring config-only fields.
    """
    if "--deepseek" not in final_cmd:
        return final_cmd

    config_path = _option_value(final_cmd, "--config-file")
    if not config_path:
        return final_cmd

    try:
        config_data = toml.load(config_path)
    except Exception as exc:
        raise ValueError(f"无法读取 pdf2zh_next 配置文件: {exc}") from exc

    detail = config_data.get("deepseek_detail", {})
    if not isinstance(detail, dict):
        detail = {}

    model = _option_value(final_cmd, "--deepseek-model") or detail.get("deepseek_model", "")
    if not is_deepseek_thinking_model(model):
        return final_cmd

    mode = resolved_thinking_mode(
        _option_value(final_cmd, THINKING_MODE_FLAG) or detail.get(THINKING_MODE_FIELD)
    )

    effort = _option_value(final_cmd, REASONING_EFFORT_FLAG) or detail.get(REASONING_EFFORT_FIELD)
    if mode == "enabled":
        effort = str(effort or "high").strip().lower()
        if effort not in DEEPSEEK_EFFORT_VALUES:
            raise ValueError(
                "DeepSeek reasoning effort 仅支持: "
                + "/".join(DEEPSEEK_EFFORT_VALUES)
                + "。"
            )

    invocation_prefix = _invocation_prefix(final_cmd)
    supported = _runtime_supports_thinking(invocation_prefix, env=final_env)
    # Do not continue without the requested mode, even when disabling thinking.
    if thinking_runtime_policy(mode, supported) == "block":
        raise EngineSetupError("DEEPSEEK_THINKING_UNSUPPORTED")

    updated = _remove_option(list(final_cmd), THINKING_MODE_FLAG)
    updated = _remove_option(updated, REASONING_EFFORT_FLAG)
    updated.extend([THINKING_MODE_FLAG, mode])
    if mode == "enabled":
        updated.extend([REASONING_EFFORT_FLAG, str(effort)])
    if is_deepseek_flash_model(model):
        updated.append(FLASH_PATCH_FLAG)
    if mode == "enabled" and effort not in ("high", "max"):
        # 2.10.x 的引擎启动校验硬拒 low 等档位(2.9.0 无此校验)。不再探测拦
        # 截, 而是让子进程安装校验绕过补丁——low 在两代引擎上都能真正生效;
        # 未知引擎版本由补丁自身的白名单 fail-closed, 用户看到中文提示。
        updated.append(EFFORT_PATCH_FLAG)

    print(
        "🧠 [DeepSeek] 已验证当前 pdf2zh_next 支持思考控制；"
        f"thinking={mode}"
        + (f", reasoning_effort={effort}" if mode == "enabled" else "")
        + ("，低档位经兼容补丁放行" if EFFORT_PATCH_FLAG in updated else "")
    )
    return updated


def _server_cli_option(name: str, default: str | None = None) -> str | None:
    flag = "--" + name
    for index, value in enumerate(sys.argv[1:], start=1):
        if value == flag and index + 1 < len(sys.argv):
            return sys.argv[index + 1]
        prefix = flag + "="
        if value.startswith(prefix):
            return value[len(prefix):]
    return default


def _as_bool(value: str | None, default: bool = False) -> bool:
    if value is None:
        return default
    return str(value).strip().lower() in {"1", "true", "yes", "y", "on"}


def validate_winexe_runtime_if_selected(
    config_file: str,
    effective_model: str,
    thinking_mode: Any = "disabled",
) -> bool:
    """Protect the winexe path, which bypasses execute_with_progress().

    Returns True when thinking fields may be written into config.toml.
    Both enabled and disabled thinking require a capable executable.
    """
    if not is_deepseek_thinking_model(effective_model):
        return False
    if not _as_bool(_server_cli_option("enable_winexe", "false")):
        return True

    configured_path = _server_cli_option(
        "winexe_path",
        "./pdf2zh-v2.6.3-BabelDOC-v0.5.7-win64/pdf2zh/pdf2zh.exe",
    )
    exe_path = Path(str(configured_path))
    # Match server.py exactly: os.path.exists(args.winexe_path) is evaluated
    # relative to the Server process working directory. If it is absent,
    # server.py falls back to the normal venv/system execution path.
    actual_path = exe_path if exe_path.is_absolute() else Path.cwd() / exe_path
    if not actual_path.exists():
        return True
    actual_path = actual_path.resolve()

    if is_deepseek_flash_model(effective_model):
        raise ValueError(
            "Windows 独立 EXE 无法加载 deepseek-flash 的 Python 思考控制补丁。"
            "为避免意外产生思考费用，本次翻译已在 API 调用前停止。"
            "请关闭 --enable_winexe，改用 Server 管理的 Python 环境。"
        )

    supported = _runtime_supports_thinking(
        [str(actual_path)],
        env=os.environ.copy(),
        cwd=str(actual_path.parent),
    )
    policy = thinking_runtime_policy(thinking_mode, supported)
    if policy == "block":
        strip_thinking_fields_from_config(config_file)
        raise ValueError(
            "当前实际使用的 Windows pdf2zh_next.exe 不支持 DeepSeek V4 思考控制。"
            "无法保证开启或关闭思考的设置生效，本次翻译已在 API 调用前停止。"
            "请更新到支持 --deepseek-thinking-mode 的新版 exe，或关闭 --enable_winexe "
            "后在 server 目录运行 `python update_packages.py`。"
        )
    return policy == "pass-flags"
