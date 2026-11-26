from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import toml

THINKING_MODE_FIELD = "deepseek_thinking_mode"
REASONING_EFFORT_FIELD = "deepseek_reasoning_effort"
THINKING_MODE_FLAG = "--deepseek-thinking-mode"
REASONING_EFFORT_FLAG = "--deepseek-reasoning-effort"
FLASH_PATCH_FLAG = "--zotero-deepseek-flash-patch"

# DeepSeek 官方 reasoning effort 全集(https://api-docs.deepseek.com thinking_mode)。
# 实测 pdf2zh-next 2.9.0: DeepSeekSettings.transform 对全部档位原样透传
# openai_reasoning_effort(引擎字段里的 choices 只是 GUI 元数据, 不构成校验),
# 因此 V4 与 deepseek-flash 统一放开七档。
DEEPSEEK_EFFORT_VALUES = ("minimal", "low", "medium", "high", "xhigh", "max", "ultra")

_RUNTIME_CAPABILITY_CACHE: dict[tuple[str, ...], bool] = {}


def is_deepseek_v4_model(model: Any) -> bool:
    return str(model or "").strip().startswith("deepseek-v4-")


def is_deepseek_flash_model(model: Any) -> bool:
    """Only the officially documented new model, never a wildcard prefix."""
    return str(model or "").strip() == "deepseek-flash"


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
        changed = False
        for key in (THINKING_MODE_FIELD, REASONING_EFFORT_FIELD):
            if key in detail:
                detail.pop(key, None)
                changed = True
        if changed:
            with open(config_path, "w", encoding="utf-8") as handle:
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
        if value == "-m" and index + 1 < len(final_cmd) and final_cmd[index + 1] == "pdf2zh_next":
            return final_cmd[: index + 2]
    return final_cmd[:1]


def _python_for_invocation_prefix(invocation_prefix: list[str]) -> Path | None:
    """Resolve the Python interpreter behind a normal pdf2zh_next launcher."""
    if (
        len(invocation_prefix) >= 3
        and invocation_prefix[1] == "-m"
        and invocation_prefix[2] == "pdf2zh_next"
    ):
        candidate = Path(invocation_prefix[0])
        return candidate if candidate.exists() else None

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

    _RUNTIME_CAPABILITY_CACHE[cache_key] = supported
    return supported


# 2.10.0 起, 引擎的 validate_settings 把 reasoning_effort 硬限制为 high/max;
# 低档位(如编辑器的 low)在 2.9.0 可用, 在 2.10+ 会被引擎启动校验直接拒绝,
# 用户只会看到上游英文报错。这里在发起翻译前用真实构造探测一次当前
# 运行时是否接受该档位(版本无关, 2.11+ 自动适配), 不接受则用中文明确停止。
# 探测失败/无法定位解释器时放行, 由引擎自身校验兜底(fail-closed 不烧钱)。
_EFFORT_PROBE_CODE = """
import sys
try:
    from pdf2zh_next.config.translate_engine_model import DeepSeekSettings
    settings = DeepSeekSettings(
        deepseek_api_key="probe-no-network",
        deepseek_model="deepseek-flash",
        deepseek_thinking_mode="enabled",
        deepseek_reasoning_effort=sys.argv[1],
    )
    settings.validate_settings()
except Exception as exc:
    print(f"REJECTED: {exc}")
    sys.exit(1)
"""


def _runtime_accepts_effort(
    invocation_prefix: list[str],
    effort: str,
    env: dict[str, str] | None = None,
) -> bool:
    """当前 pdf2zh_next 运行时是否接受该思考强度(行为探测, 非版本硬编码)。"""
    python_path = _python_for_invocation_prefix(invocation_prefix)
    if python_path is None:
        # 独立 exe 等不可探测路径: 放行, 引擎校验兜底。
        return True
    isolated = bool(env and env.get("PYTHONNOUSERSITE") == "1")
    cache_key = ("effort", str(python_path), effort, f"isolated={int(isolated)}")
    if cache_key in _RUNTIME_CAPABILITY_CACHE:
        return _RUNTIME_CAPABILITY_CACHE[cache_key]
    try:
        result = subprocess.run(
            [str(python_path), "-c", _EFFORT_PROBE_CODE, effort],
            capture_output=True,
            text=True,
            timeout=30,
            env=env,
        )
        accepted = result.returncode == 0
    except Exception:
        accepted = True
    _RUNTIME_CAPABILITY_CACHE[cache_key] = accepted
    return accepted


def _unsupported_runtime_message(*, winexe: bool = False) -> str:
    if winexe:
        return (
            "当前实际使用的 Windows pdf2zh_next.exe 不支持 DeepSeek V4 思考控制。"
            "无法保证开启或关闭思考的设置生效，本次翻译已在 API 调用前停止。"
            "请更新到支持 --deepseek-thinking-mode 的新版 exe，或关闭 --enable_winexe "
            "后在 server 目录运行 `python update_packages.py`。"
        )
    return (
        "当前实际使用的 pdf2zh_next 不支持 DeepSeek V4 思考控制。"
        "无法保证开启或关闭思考的设置生效，本次翻译已在 API 调用前停止。"
        "请在 server 目录运行 `python update_packages.py`，完成后重启 Server。"
        "若使用 --enable_venv=False，请更新实际执行 pdf2zh_next 的 Python 环境，"
        "或重新启用虚拟环境。"
    )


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
    if mode == "enabled" and effort not in ("high", "max"):
        if not _runtime_accepts_effort(invocation_prefix, str(effort), env=final_env):
            raise ValueError(
                f"当前 pdf2zh_next 运行时不支持「{effort}」思考强度"
                "(新版引擎仅接受 high/max)。"
                "请在 LLM API 配置中将思考强度改为 high 或 max，或关闭思考模式。"
            )
    supported = _runtime_supports_thinking(invocation_prefix, env=final_env)
    # deepseek-flash defaults to thinking ON; never strip flags and proceed.
    if is_deepseek_flash_model(model) and not supported:
        raise ValueError(
            "当前 pdf2zh_next 无法验证 deepseek-flash 思考控制。"
            "为避免默认思考导致额外费用，本次在调用 API 前停止。"
            "请使用支持 Python 运行时补丁的 PDF2ZH Next 2.9.0 环境。"
        )
    policy = thinking_runtime_policy(mode, supported)
    if policy == "block":
        strip_thinking_fields_from_config(config_path)
        raise ValueError(_unsupported_runtime_message())

    updated = _remove_option(list(final_cmd), THINKING_MODE_FLAG)
    updated = _remove_option(updated, REASONING_EFFORT_FLAG)
    updated.extend([THINKING_MODE_FLAG, mode])
    if mode == "enabled":
        updated.extend([REASONING_EFFORT_FLAG, str(effort)])
    if is_deepseek_flash_model(model):
        updated.append(FLASH_PATCH_FLAG)

    print(
        "🧠 [DeepSeek] 已验证当前 pdf2zh_next 支持思考控制；"
        f"thinking={mode}"
        + (f", reasoning_effort={effort}" if mode == "enabled" else "")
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
        raise ValueError(_unsupported_runtime_message(winexe=True))
    return policy == "pass-flags"
