"""Safe temporary compatibility hooks for DeepSeek on verified engines.

Two narrow wraps, both restored afterwards:

1. transform(): upstream only applies thinking controls to deepseek-v4-*
   models. The official deepseek-flash alias uses the same API and defaults
   to thinking enabled, so silently dropping the field can be costly.
   Upstream 2.10.2 still gates on the deepseek-v4- prefix only (verified
   2026-11-26), so this remains required until upstream ships native
   deepseek-flash handling.

2. validate_settings(): upstream 2.10.2 hard-rejects reasoning efforts other
   than high/max at startup, although the DeepSeek API itself accepts the full
   tier set (low/high/max; the plugin UI offers low). Upstream knows but ships
   slowly, so the bypass relaxes only that one check and only for documented
   DeepSeek tiers (canonical low/high/max plus the alias names the official
   docs map onto them); every other validation error still raises. On 2.9.0
   the wrap is a no-op (there is no effort check to relax).

Never modify installed package files or HTTP clients. Unknown engine
versions fail closed; a version joins SUPPORTED_PDF2ZH_NEXT only after
re-verifying both mechanics.
"""

from __future__ import annotations

import logging
from importlib.metadata import PackageNotFoundError, version

from utils.deepseek_echo import install_source_echo_policy
from utils.deepseek_thinking import DEEPSEEK_EFFORT_VALUES
from utils.deepseek_thinking import resolved_thinking_mode

logger = logging.getLogger(__name__)
# 已逐版本验证补丁机械结构的引擎版本(上游至今只认 deepseek-v4- 前缀)。
# 2.10.2 与 2.9.0 的 transform 门槛一致; 区别是 2.10.2 的 validate_settings
# 把 reasoning_effort 硬校验为 high/max, 低档位会被引擎拒绝——由
# deepseek_thinking 的运行时档位预检在发请求前用中文明确报错。
SUPPORTED_PDF2ZH_NEXT = {"2.9.0", "2.10.2"}


def install_deepseek_flash_patch():
    try:
        installed = version("pdf2zh-next")
    except PackageNotFoundError as exc:
        raise RuntimeError(
            "找不到 pdf2zh-next Python 环境，无法为 deepseek-flash 安全设置思考模式；"
            "翻译已在 API 调用前停止。"
        ) from exc
    if installed not in SUPPORTED_PDF2ZH_NEXT:
        raise RuntimeError(
            f"deepseek-flash 思考控制补丁尚未验证 pdf2zh-next {installed}，"
            f"目前仅验证 {'、'.join(sorted(SUPPORTED_PDF2ZH_NEXT))}；"
            "翻译已在 API 调用前停止。"
        )

    from pdf2zh_next.config.translate_engine_model import DeepSeekSettings

    original = DeepSeekSettings.transform
    original_validate = DeepSeekSettings.validate_settings
    if getattr(original, "_zotero_flash_patch", False):
        raise RuntimeError("deepseek-flash 补丁重复安装，已停止以避免参数错误。")

    def patched_validate_settings(self):
        # 上游 2.10.2 在启动校验里硬拒 low 等档位(其界面下拉只做了 high/max);
        # DeepSeek API 官方三档 low/high/max 全收。这里只放宽这一条: 命中
        # effort 档位报错且档位在 API 支持集合内时, 摘掉 effort 校验其余字段,
        # 校验完再放回。其它任何校验错误照常抛出。
        try:
            return original_validate(self)
        except ValueError as exc:
            effort = self.deepseek_reasoning_effort
            message = str(exc)
            if (
                "reasoning effort" not in message.lower()
                or effort is None
                or str(effort).strip().lower() not in DEEPSEEK_EFFORT_VALUES
            ):
                raise
            self.deepseek_reasoning_effort = None
            try:
                original_validate(self)
            finally:
                self.deepseek_reasoning_effort = effort

    def patched_transform(self):
        settings = original(self)
        if self.deepseek_model != "deepseek-flash":
            return settings

        mode = resolved_thinking_mode(self.deepseek_thinking_mode)
        body = getattr(settings, "_openai_extra_body", None)
        if body is not None and not isinstance(body, dict):
            raise RuntimeError("DeepSeek 内部参数格式已改变，拒绝发送未经验证的请求。")
        settings._openai_extra_body = {**(body or {}), "thinking": {"type": mode}}
        if mode == "enabled":
            effort = str(self.deepseek_reasoning_effort or "high").strip().lower()
            if effort not in DEEPSEEK_EFFORT_VALUES:
                raise ValueError(
                    "DeepSeek 思考强度仅支持: " + "/".join(DEEPSEEK_EFFORT_VALUES) + "。"
                )
            settings.openai_reasoning_effort = effort
            settings.openai_send_reasoning_effort = True
        else:
            settings.openai_send_reasoning_effort = False
        if settings.openai_model != "deepseek-flash":
            raise RuntimeError("DeepSeek 模型名意外变化，拒绝发送请求。")
        return settings

    patched_transform._zotero_flash_patch = True
    DeepSeekSettings.transform = patched_transform
    DeepSeekSettings.validate_settings = patched_validate_settings

    def restore():
        DeepSeekSettings.transform = original
        DeepSeekSettings.validate_settings = original_validate

    try:
        # Check real Pydantic fields in this interpreter with no API requests.
        for mode in ("disabled", "enabled"):
            candidate = DeepSeekSettings(
                deepseek_model="deepseek-flash",
                deepseek_api_key="test-no-network",
                deepseek_thinking_mode=mode,
                deepseek_reasoning_effort="high" if mode == "enabled" else None,
            )
            result = candidate.transform()
            if result._openai_extra_body != {"thinking": {"type": mode}}:
                raise RuntimeError("DeepSeek thinking extra_body 预检未通过。")
            if mode == "enabled" and not result.openai_send_reasoning_effort:
                raise RuntimeError("DeepSeek reasoning_effort 预检未通过。")
        # low 档位必须能通过启动校验(2.10.2 靠上面的 validate 包裹放行);
        # 未知版本若改动了校验结构, 这里当场失败而不是让用户撞英文报错。
        DeepSeekSettings(
            deepseek_model="deepseek-flash",
            deepseek_api_key="test-no-network",
            deepseek_thinking_mode="enabled",
            deepseek_reasoning_effort="low",
        ).validate_settings()
        echo_restore = install_source_echo_policy()
    except Exception:
        restore()
        raise

    def restore_all():
        echo_restore()
        restore()

    logger.info(
        "DeepSeek compatibility enabled (flash thinking + effort tiers, pdf2zh-next %s)",
        installed,
    )
    return restore_all
