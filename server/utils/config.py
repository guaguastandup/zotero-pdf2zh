## server.py v4.0.0
# guaguastandup
# zotero-pdf2zh
import json, toml
import os
import shutil
import tempfile
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import urlsplit
from utils.chat_providers import BASE, GO, INDEX, provider_config, provider_argument, generation_options
from utils.table_mode import (
    resolve_table_mode,
    runnable_table_mode,
    validate_table_runtime,
)

from utils.config_map import (
    pdf2zh_config_map,
    pdf2zh_next_config_map,
    pdf2zh_next_service_aliases,
)
from utils.openai_reasoning import apply_luna_temperature_policy, validate_openai_none
from utils.deepseek_thinking import (
    flash_concurrency,
    is_deepseek_thinking_model,
    normalize_deepseek_extra_data,
    remove_stale_thinking_fields,
    validate_winexe_runtime_if_selected,
)
from utils.wenyi_settings import WENYI_MODEL, normalize_wenyi_options, wenyi_api_key
from utils.logging_setup import get_logger, console_text
from utils.error_catalog import EngineSetupError

logger = get_logger("config")

pdf2zh = 'pdf2zh'
pdf2zh_next = 'pdf2zh_next'
wenyi = 'wenyi'

_OPENAI_SEND_TEMPERATURE_ALIAS = 'openai_send_temperature'
_OPENAI_SEND_TEMPERATURE_UPSTREAM = 'openai_send_temprature'


def _normalize_openai_send_temperature_key(values):
    """Map this project's old spelling to pdf2zh_next's compatibility key."""
    if not isinstance(values, dict):
        return
    if (
        _OPENAI_SEND_TEMPERATURE_ALIAS in values
        and _OPENAI_SEND_TEMPERATURE_UPSTREAM not in values
    ):
        values[_OPENAI_SEND_TEMPERATURE_UPSTREAM] = values[
            _OPENAI_SEND_TEMPERATURE_ALIAS
        ]
    values.pop(_OPENAI_SEND_TEMPERATURE_ALIAS, None)


def _safe_log_value(key, value):
    name = str(key or '').lower()
    if any(token in name for token in ('key', 'token', 'secret', 'password', 'auth')):
        raw = str(value or '')
        if not raw:
            return ''
        return ('*' * 8 + raw[-4:]) if len(raw) > 4 else ('*' * len(raw))
    if any(token in name for token in ('url', 'endpoint')) and isinstance(value, str):
        try:
            parsed = urlsplit(value)
            return parsed._replace(netloc=parsed.netloc.rsplit('@', 1)[-1], query='', fragment='').geturl()
        except ValueError:
            return '[invalid URL]'
    return value


def _hymt_limits(settings):
    # Each model slot owns an 8192-token context, independent of CPU threads.
    def positive(key, default):
        try:
            value = int(settings.get(key, default))
        except (TypeError, ValueError, OverflowError):
            return default
        return value if value > 0 else default

    return positive("qps", 10), 0 if str(settings.get("poolSize")) == "0" else min(1000, positive("poolSize", 1))


def hybrid_environment(pool, config, runtime, task_id, target, warnings):
    from utils.hymt_runtime import HyError
    child_env = dict(ZOTERO_POOL_GLM=config.pool_key, ZOTERO_POOL_HY="0")
    if config.pool_local:
        from utils.hymt_translator import LANGUAGES
        try:
            if target.lower().replace("_", "-") not in LANGUAGES:
                raise HyError("LANGUAGE")
            local_env = pool.enter_context(runtime.session(task_id, optional=True, workers=config.hy_workers,
                                                     qps=config.hy_qps, automatic=config.hy_auto))
        except (HyError, OSError) as exc:
            logger.warning("Hybrid Free: Hy-MT3 unavailable: %s", exc)
            warnings.append("Hybrid Free · Hy-MT3 unavailable")
        else:
            child_env.update(local_env, ZOTERO_POOL_HY="1",
                             ZOTERO_POOL_HY_QPS=str(config.hy_qps),
                             ZOTERO_POOL_HY_WORKERS=local_env.get("ZOTERO_HY_WORKERS", str(config.hy_workers)))
    return child_env


def chat_limits(service, qps, workers):
    if service == INDEX:
        if max(qps, workers) > 5:
            qps = workers = min(5, qps, workers or qps)
        return qps, workers
    return 1, 1


def hybrid_limits(pool, qps, workers):
    from types import SimpleNamespace
    limits = SimpleNamespace(qps=qps, pool_size=workers)
    pool_key = ""
    if not isinstance(pool, dict):
        raise ValueError("Invalid Hybrid Free settings")
    limits.pool_local = pool.get("hymt") is True
    if pool.get("glmFlash") is True:
        key = pool.get("apiKey")
        if not isinstance(key, str) or not key.strip() or not key.strip().isprintable() or not key.isascii():
            raise ValueError("GLM-4.7-Flash requires a Zhipu API Key")
        pool_key = key.strip()
    limits.qps = min(3, limits.qps)
    limits.pool_size = min(limits.pool_size or limits.qps, limits.qps)
    if limits.pool_local:
        limits.hy_auto = str(pool.get("poolSize")) == "0"
        local_qps, local_workers = _hymt_limits(pool)
        limits.hy_qps = min(local_qps, limits.qps)
        limits.hy_workers = limits.pool_size = min(local_workers or limits.pool_size, limits.pool_size)
    elif pool_key:
        limits.pool_size = 1
    limits.pool_key = pool_key
    return limits


def stringToBoolean(value):
    if value == 'true' or value == 'True' or value == True or value == 1:
        return True
    return False


_TRUE_VALUES = {'true', '1', 'yes', 'on'}
_FALSE_VALUES = {'false', '0', 'no', 'off'}


def resolve_pdf2zh_next_service(service, api_type=None):
    if api_type == "openai-compatible":
        return "openaicompatible"
    return pdf2zh_next_service_aliases.get(service, service)


def resolve_pdf2zh_service(service, api_type=None):
    return "openailiked" if api_type == "openai-compatible" else service


_CLEARED_PLACEHOLDERS = {'', 'null', 'none'}


def _is_cleared_value(value):
    if not isinstance(value, str):
        return True
    text = value.strip()
    return not text or text.lower() in _CLEARED_PLACEHOLDERS


def clear_saved_credential(config_file, engine, service):
    """清除配置文件里某个服务保存的 API Key。

    请求里不带 llm_api 时 server 会复用配置文件上次保存的 Key；插件删除某条
    LLM API 配置后调用这里，把该服务残留在 config.json / config.toml 里的 Key
    改回占位值，避免用户以为已删除却仍在扣费。
    返回 True 表示确实清掉了一个非空 Key。
    """
    if not config_file or not os.path.exists(config_file):
        return False
    if engine == pdf2zh:
        config_map = pdf2zh_config_map.get(service) or {}
    elif engine == pdf2zh_next:
        service = resolve_pdf2zh_next_service(service)
        config_map = pdf2zh_next_config_map.get(service) or {}
    else:
        return False
    mapped_key = config_map.get('apiKey')
    if not mapped_key:
        return False

    if engine == pdf2zh:
        with open(config_file, 'r', encoding='utf-8') as f:
            config = json.load(f)
        container = None
        for translator in config.get('translators') or []:
            if isinstance(translator, dict) and translator.get('name') == service:
                envs = translator.get('envs')
                if not isinstance(envs, dict):
                    envs = translator['envs'] = {}
                container = envs
                break
        placeholder = ''
    else:
        with open(config_file, 'r', encoding='utf-8') as f:
            config = toml.load(f)
        container = config.get(f'{service}_detail')
        placeholder = 'null'

    if not isinstance(container, dict) or _is_cleared_value(container.get(mapped_key)):
        return False

    container[mapped_key] = placeholder
    temporary = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=Path(config_file).parent, delete=False) as f:
            temporary = f.name
            if engine == pdf2zh:
                json.dump(config, f, indent=4, ensure_ascii=False)
            else:
                toml.dump(config, f)
        os.replace(temporary, config_file)
    finally:
        if temporary and os.path.exists(temporary):
            os.unlink(temporary)
    logger.info("🧹 已清除 %s 配置中 %s 保存的密钥 (%s)", engine, service, mapped_key)
    return True


def _is_pdf2zh_next_bool_extra_key(key):
    name = str(key or '')
    return (
        name.endswith('_enable_json_mode')
        or name.endswith('_send_temprature')
        or name.endswith('_send_temperature')
        or name.endswith('_send_reasoning_effort')
        or name.endswith('_enable_thinking')
        or name.endswith('_send_enable_thinking_param')
    )


def coerce_pdf2zh_next_extra_value(key, value):
    """Keep extraData types compatible with pdf2zh_next pydantic fields.

    The plugin always sends extraData values as strings. toml needs native
    bool/int so fields like openai_enable_json_mode=false actually work.
    Empty values are skipped by the caller; False and 0 must still be written.
    """
    if isinstance(value, bool):
        return value
    if _is_pdf2zh_next_bool_extra_key(key):
        if isinstance(value, (int, float)) and value in (0, 1):
            return bool(value)
        text = str(value).strip().lower()
        if text in _TRUE_VALUES:
            return True
        if text in _FALSE_VALUES:
            return False
        return value
    if str(key) == 'num_predict':
        if isinstance(value, int) and not isinstance(value, bool):
            return value
        try:
            return int(str(value).strip())
        except (TypeError, ValueError):
            return value
    return value


def _apply_siliconflow_thinking(detail, extra, prefix=''):
    """Send an explicit false unless the user selected another mode."""
    enable = prefix + 'siliconflow_enable_thinking'
    send = prefix + 'siliconflow_send_enable_thinking_param'
    # Older templates set both fields to false. That omitted enable_thinking
    # entirely, leaving the model free to use (potentially paid) reasoning.
    # Only a per-request opt-out should select the provider's own default.
    requested_send = coerce_pdf2zh_next_extra_value(send, extra.get(send))
    requested_enable = coerce_pdf2zh_next_extra_value(enable, extra.get(enable))
    if requested_enable is None and requested_send is None:
        # Preserve explicit opt-in for installations configured via TOML only.
        requested_enable = (
            coerce_pdf2zh_next_extra_value(enable, detail.get(enable)) is True
            and coerce_pdf2zh_next_extra_value(send, detail.get(send)) is True
        )
    detail[send] = requested_send is not False
    detail[enable] = requested_enable is True and detail[send]


class Config:
    def __init__(self, request_data):
        self.engine = request_data.get('engine', 'pdf2zh')
        if self.engine not in [pdf2zh, pdf2zh_next, wenyi]:
            raise ValueError("Unsupported translation engine")

        if self.engine == wenyi:
            self.service = 'deepseek'
            self.wenyi_options = normalize_wenyi_options(request_data.get('wenyi', {}))
        elif self.engine == pdf2zh:
            self.service = request_data.get('service', 'bing')
            if self.service in [None, ''] or len(self.service) < 3:
                self.service = 'bing'
        else:
            if not request_data.get('next_service') or request_data.get('next_service') in [None, '']:
                self.service = request_data.get('service', 'siliconflowfree')
            else:
                self.service = request_data.get('next_service', 'siliconflowfree')
            if self.service in [None, ''] or len(self.service) < 3:
                self.service = 'siliconflowfree'

        self.sourceLang = request_data.get('sourceLang', 'en')
        if self.sourceLang in [None, ''] or len(self.sourceLang) < 2:
            self.sourceLang = 'en'
        self.targetLang = request_data.get('targetLang', 'zh-CN')
        if self.targetLang in [None, ''] or len(self.targetLang) < 2:
            self.targetLang = 'zh-CN'

        self.skip_last_pages = request_data.get('skipLastPages', 0)
        try:
            self.skip_last_pages = int(self.skip_last_pages)
        except (ValueError, TypeError):
            self.skip_last_pages = 0
        if self.skip_last_pages < 0:
            self.skip_last_pages = 0

        self.thread_num = request_data.get('threadNum', 8)
        try: 
            self.thread_num = int(self.thread_num)
            if self.thread_num < 1:
                self.thread_num = 8
        except (ValueError, TypeError):
            self.thread_num = 8
        
        self.qps = request_data.get('qps', 4)
        try:
            self.qps = int(self.qps)
        except (ValueError, TypeError):
            self.qps = 4
        if self.qps < 1:
            self.qps = 4
        
        self.pool_size = request_data.get('poolSize', 0)
        try:
            self.pool_size = int(self.pool_size)
        except (ValueError, TypeError):
            self.pool_size = 0

        # pdf2zh_next uses qps as the worker count when pool_max_workers is unset.
        # Keep 0 as "unset/follow qps" instead of the legacy qps * 10 expansion.
        if self.pool_size < 0:
            self.pool_size = 0
        if self.pool_size > 1000:
            self.pool_size = 1000

        # 如果左右留白部分裁剪太多了, 可以调整pdf_w_offset和pdf_offset_ratio, 宽边裁剪值pdf_w_offset, 窄边裁剪值pdf_w_offset/pdf_offset_ratio
        # TODO: 将裁剪的逻辑添加到zotero配置页面
        self.pdf_w_offset = int(request_data.get('pdf_w_offset', 40))
        self.pdf_h_offset = int(request_data.get('pdf_h_offset', 20))
        self.pdf_offset_ratio = float(request_data.get('pdf_offset_ratio', 5))
        self.pdf_white_margin = int(request_data.get('pdf_white_margin', 0))

        self.mono = stringToBoolean(request_data.get('mono', True))
        self.dual = stringToBoolean(request_data.get('dual', self.engine != wenyi))
        self.mono_cut = stringToBoolean(request_data.get('mono_cut', False))
        self.dual_cut = stringToBoolean(request_data.get('dual_cut', False))
        self.crop_compare = stringToBoolean(request_data.get('crop_compare', False))
        self.compare = stringToBoolean(request_data.get('compare', False))
        # pdf2zh 1.x
        self.babeldoc = stringToBoolean(request_data.get('babeldoc', False))
        self.skip_font_subsets = stringToBoolean(request_data.get('skipSubsetFonts', False))
        self.font_file = request_data.get('fontFile', '') # pdf2zh 对应的字体路径
        # pdf2zh 2.x
        self.font_family = request_data.get('fontFamily', 'auto') # pdf2zh_next对应的字体选择
        self.dual_mode = request_data.get('dualMode', 'LR')
        self.trans_first = stringToBoolean(request_data.get('transFirst', False))
        self.ocr = stringToBoolean(request_data.get('ocr', False))
        # Next resolves conflicting flags in favor of auto. In BabelDOC 0.8.2
        # omitting *all* flags also means auto, even after an explicit opt-out.
        self.auto_ocr = not self.ocr and stringToBoolean(request_data.get('autoOcr', False))
        self.skip_scanned_detection = not self.ocr and str(
            request_data.get('autoOcr', '')
        ).lower() in ('false', '0')
        self.no_watermark = stringToBoolean(request_data.get('noWatermark', True))
        # Only an explicit opt-in should trigger extra term extraction requests.
        self.disable_glossary = (
            self.engine == pdf2zh_next
            and str(request_data.get('disableGlossary')).strip().lower() not in _FALSE_VALUES
        )
        self.save_auto_extracted_glossary = (
            not self.disable_glossary and stringToBoolean(request_data.get('saveGlossary', False))
        )
        self.no_dual = stringToBoolean(request_data.get('noDual', False))
        self.no_mono = stringToBoolean(request_data.get('noMono', False))
        self.skip_clean = stringToBoolean(request_data.get('skipClean', False))
        self.enhance_compatibility = stringToBoolean(request_data.get('enhanceCompatibility', False))
        self.disable_rich_text_translate = stringToBoolean(request_data.get('disableRichTextTranslate', False))
        self.translate_table_text = stringToBoolean(request_data.get('translateTableText', False))
        self.skip_references = stringToBoolean(request_data.get('skipReferences', False)) and self.engine == pdf2zh_next
        local = self.engine == pdf2zh_next and self.service == "hymt-local"
        extra = {} if local else (request_data.get('llm_api') or {}).get('extraData') or {}
        requested_math = request_data.get('mathCompatibility', extra.get('mathCompatibility', False) if isinstance(extra, dict) else False)
        self.math_compatibility = stringToBoolean(requested_math) and self.engine == pdf2zh_next
        self.table_mode, self.table_mode_inferred = resolve_table_mode(
            request_data.get('tableMode'),
            translate_table_text=self.translate_table_text,
            engine=self.engine,
        )
        validate_table_runtime(self.table_mode, engine=self.engine)
        # Older clients can request both. Keep native table text translation
        # and never pass incompatible geometry hooks to a forced OCR run.
        self.ocr_fallbacks = []
        if self.ocr and self.table_mode == "fixed":
            self.ocr_fallbacks.append("tables")
            self.table_mode = None
            self.translate_table_text = True
        elif self.ocr and self.table_mode == "preserve":
            self.ocr_fallbacks.append("tables")
            self.table_mode, self.translate_table_text = runnable_table_mode(
                self.table_mode,
                translate_table_text=self.translate_table_text,
                adapter_available=False,
            )
        if self.ocr and self.math_compatibility:
            self.ocr_fallbacks.append("math")
            self.math_compatibility = False
        if self.table_mode is not None:
            self.translate_table_text = False
        self.ignore_cache = stringToBoolean(request_data.get('ignoreCache', False))
        self.only_include_translated_page = stringToBoolean(request_data.get('onlyIncludeTranslatedPage', False))

        raw_api = {} if local else (request_data.get('llm_api') or {})
        if not isinstance(raw_api, dict):
            raise ValueError("LLM API 配置必须是对象。")
        raw_api = dict(raw_api)
        if self.engine == pdf2zh and self.service == "bing-edge" and raw_api.get("apiType") != "openai-compatible":
            self.service = "bing"
        for field in (() if self.engine == wenyi else ('apiKey', 'apiUrl', 'model')):
            if raw_api.get(field) is None:
                raw_api[field] = ''
            if not isinstance(raw_api[field], str):
                raise ValueError(f"LLM API 的 {field} 必须是文本。")
        pool_key = ""
        self.pool_local = False
        if self.engine == pdf2zh_next and self.service == "hybrid-free" and not raw_api.get("apiType"):
            limits = hybrid_limits(request_data.get("hybridPool", {}), self.qps, self.pool_size)
            self.pool_local, pool_key = limits.pool_local, limits.pool_key
            self.qps, self.pool_size = limits.qps, limits.pool_size
            if self.pool_local:
                self.hy_auto, self.hy_qps, self.hy_workers = limits.hy_auto, limits.hy_qps, limits.hy_workers
            names = ["Bilibili"]
            if pool_key:
                names.append("GLM-4.7-Flash")
            if self.pool_local:
                names.append("Hy-MT3")
            raw_api = dict(configMode="replace", model=" → ".join([*names, "Bing"]))
            self.disable_glossary = True
            self.save_auto_extracted_glossary = False
        if self.engine == pdf2zh_next and self.service in BASE and not raw_api.get("apiType"):
            if self.service == GO:
                self.go_generation = generation_options(raw_api.get('extraData') or {})
            self.chat_provider = provider_argument(self.service, raw_api)
            raw_api = provider_config(self.service, raw_api)
            self.qps, self.pool_size = chat_limits(self.service, self.qps, self.pool_size)
            self.thread_num = self.pool_size or self.qps
        if local:
            raw_api = dict(configMode="replace", model="Hy-MT3-1.8B-Q8_0")
            self.hy_auto = str(request_data.get("poolSize")) == "0"
            self.qps, self.hy_workers = _hymt_limits(request_data)
            self.pool_size = self.thread_num = self.hy_workers
            self.disable_glossary = True
            self.save_auto_extracted_glossary = False
        self.api_type = raw_api.get('apiType')
        if self.api_type not in (None, '', 'openai-compatible'):
            raise ValueError("不支持的 LLM API 接口类型。")
        self.replace_api_config = raw_api.get('configMode') == 'replace'
        self.engine_service = (
            resolve_pdf2zh_service(self.service, self.api_type)
            if self.engine == pdf2zh else
            'openai' if local else resolve_pdf2zh_next_service(self.service, self.api_type)
        )
        if self.api_type == 'openai-compatible':
            if self.engine == wenyi:
                raise ValueError("Wenyi 使用 DeepSeek 配置。")
            if not self.replace_api_config:
                raise ValueError("自定义服务需要完整配置，请更新插件并重新保存服务。")
            url = urlsplit(str(raw_api.get('apiUrl') or '').strip())
            if url.scheme not in ('http', 'https') or not url.hostname or url.username or url.password:
                raise ValueError("请为自定义服务填写有效的 HTTP(S) API URL。")
        # Replacement configurations may not borrow a model from a saved
        # profile. Legacy partial requests still merge the on-disk defaults.
        if (self.replace_api_config and self.engine_service in ("openailiked", "openaicompatible")
                and _is_cleared_value(raw_api.get("model"))):
            raise EngineSetupError("API_MODEL_REQUIRED")
        known = pdf2zh_config_map if self.engine == pdf2zh else pdf2zh_next_config_map
        if self.engine != wenyi and self.engine_service not in {*known, 'bing', 'google', 'argos'}:
            raise ValueError("未知的翻译服务，请在插件中将自定义服务保存为 OpenAI-compatible 接口。")
        logger.info("🔍 Config without llm_api: %s", self.__dict__)
        self.pool_key = pool_key

        if self.engine == wenyi:
            # Keep the key in request memory only; ignore all provider overrides.
            self.llm_api = {
                'model': WENYI_MODEL,
                'apiKey': wenyi_api_key(request_data.get('llm_api')),
            }
        else:
            self.llm_api = {
                'apiKey': raw_api.get('apiKey', ''),
                'apiUrl': raw_api.get('apiUrl', ''),
                'model': raw_api.get('model', ''),
                'threadnum': raw_api.get('threadNum', self.thread_num), # TODO, 为每个服务单独配置线程数, 暂时不实现
                'extraData': raw_api.get('extraData', {})
            }
        # 面向用户的提示（会随任务信息返回给插件展示）
        self.warnings = []
        if self.engine == pdf2zh_next and self.service == "deepseek":
            tuned_qps, tuned_pool = flash_concurrency(
                self.qps, self.pool_size, self.llm_api.get("model")
            )
            if (tuned_qps, tuned_pool) != (self.qps, self.pool_size):
                logger.info(
                    "⚡ DeepSeek Flash 专用并发：QPS %s -> %s（未改动自定义 QPS 或 Pool Size）",
                    self.qps,
                    tuned_qps,
                )
                self.qps, self.pool_size = tuned_qps, tuned_pool
        # Advisory only: providers have different quotas. Use effective QPS
        # after provider-specific limits and exclude the local runtime.
        if self.engine == pdf2zh_next and not local and self.qps >= 100:
            warning = console_text(
                f"QPS={self.qps}（每秒请求上限）较高，可能触发限流。请核对服务商配额，不确定时先试 1–3。",
                f"High QPS ({self.qps} requests/s) may trigger rate limits. Check your quota or start at 1–3.",
            )
            logger.warning("%s", warning)
            self.warnings.append(warning)

    def detect_saved_credential_reuse(self, config_file):
        """插件没有下发 API Key、但磁盘上仍保存着该服务的 Key 时给出警告。

        旧客户端的局部请求会保留缺省的字段，新客户端的 replace 请求不会复用。
        对于旧客户端，用户在插件里删掉 Key 之后，
        服务器仍会静默用磁盘上的旧 Key 去请求付费 API。这里把"实际复用了哪份
        凭据"明确告知用户，而不是让它看起来像免费服务。
        """
        if self.replace_api_config or self.llm_api.get('apiKey'):
            return None
        if not config_file or not os.path.exists(config_file):
            return None

        service = self.engine_service
        if self.engine == pdf2zh:
            config_map = pdf2zh_config_map.get(service, {})
            mapped_key = config_map.get('apiKey')
            if not mapped_key:
                return None
            try:
                with open(config_file, 'r', encoding='utf-8') as f:
                    saved_config = json.load(f)
            except (OSError, ValueError):
                return None
            saved_key = ''
            for translator in saved_config.get('translators') or []:
                if isinstance(translator, dict) and translator.get('name') == service:
                    envs = translator.get('envs')
                    if isinstance(envs, dict):
                        saved_key = envs.get(mapped_key) or ''
                    break
        else:
            service = resolve_pdf2zh_next_service(service)
            config_map = pdf2zh_next_config_map.get(service, {})
            mapped_key = config_map.get('apiKey')
            if not mapped_key:
                return None
            try:
                with open(config_file, 'r', encoding='utf-8') as f:
                    saved_config = toml.load(f)
            except (OSError, ValueError):
                return None
            detail = saved_config.get(f'{service}_detail')
            saved_key = detail.get(mapped_key) if isinstance(detail, dict) else ''
            saved_key = saved_key or ''

        if not isinstance(saved_key, str):
            return None
        saved_key = saved_key.strip()
        # 手动清空时用户可能写成占位符
        if not saved_key or saved_key.lower() in ('null', 'none'):
            return None

        warning = (
            f'未收到插件下发的 {service} API Key，本次翻译将复用配置文件中已保存的密钥 '
            f'({_safe_log_value("apiKey", saved_key)})，会产生费用。'
            f'如需停用，请在插件「LLM API 配置管理」中配置该服务，或修改 {config_file}。'
        )
        self.warnings.append(warning)
        logger.warning("⚠️ %s", warning)
        return warning

    def _configure_next_glossary(self, settings):
        # A missing CLI flag alone cannot override an older TOML in either direction.
        translation = settings.setdefault('translation', {})
        translation['no_auto_extract_glossary'] = self.disable_glossary
        translation['save_auto_extracted_glossary'] = self.save_auto_extracted_glossary
        if settings.get('term_siliconflow') is True:
            _apply_siliconflow_thinking(
                settings.setdefault('term_siliconflow_detail', {}), {}, 'term_'
            )
        if self.disable_glossary:
            # Next initializes and probes a separate term translator before
            # checking this flag. Reuse the main translator for this job.
            for key, value in settings.items():
                if key.startswith('term_') and value is True:
                    settings[key] = False
            translation['term_qps'] = self.qps

    @contextmanager
    def runtime_config_file(self, source_file):
        # Each subprocess reads its own immutable settings until it exits.
        # The private temporary directory also confines API credentials.
        with tempfile.TemporaryDirectory(prefix="pdf2zh-config-") as directory:
            path = Path(directory) / Path(source_file).name
            if self.engine == pdf2zh_next:
                # Send the legacy watermark preference in the child environment.
                # A runtime which dropped that field must not see it in its TOML.
                if self.service == "hymt-local":
                    # Never copy credentials or term providers into a local task.
                    # Next needs a CLI adapter. Leave it unusable outside our
                    # worker factory and keep dummy fields out of logs and UI.
                    settings = {
                        "translation": {"glossaries": "null", "qps": self.qps, "pool_max_workers": self.hy_workers or 1},
                        "pdf": {"only_include_translated_page": self.only_include_translated_page,
                                "translate_table_text": self.translate_table_text},
                        "openai_detail": {"openai_model": self.llm_api["model"],
                                          "openai_base_url": "http://127.0.0.1:1/v1",
                                          "openai_api_key": "local-only"},
                    }
                else:
                    settings = toml.load(str(source_file))
                # This also covers keyless services without an API config map.
                self._configure_next_glossary(settings)
                if self.service == "hybrid-free" and self.engine_service == "bing":
                    settings["translation"].update(glossaries="null", qps=self.qps)
                if getattr(self, 'chat_provider', None) == INDEX:
                    # Keep the temporary file consistent with --qps, even with
                    # an old config that specifies separate glossary workers.
                    translation = settings['translation']
                    translation['qps'] = self.qps
                    for field, bound in (('term_qps', self.qps),
                                         ('term_pool_max_workers', self.pool_size or self.qps)):
                        value = translation.get(field)
                        if str(value).isdigit() and int(value) > bound:
                            translation[field] = bound
                pdf_settings = settings.setdefault('pdf', {})
                pdf_settings.pop('watermark_output_mode', None)
                if self.ocr or self.auto_ocr or self.skip_scanned_detection:
                    # Next merges lower-priority global defaults into omitted fields.
                    pdf_settings.update(ocr_workaround=self.ocr,
                                        auto_enable_ocr_workaround=self.auto_ocr,
                                        skip_scanned_detection=self.skip_scanned_detection)
                with path.open('w', encoding='utf-8') as stream:
                    toml.dump(settings, stream)
            else:
                shutil.copyfile(source_file, path)
            if self.engine == pdf2zh_next and self.service == "hymt-local":
                self.pool_size = 0  # Already set in the TOML, skip legacy CLI flag.
                logger.info("Hy-MT3 local · %s · QPS=%d, workers=%s", self.llm_api["model"], self.qps, self.hy_workers or "auto")
            else:
                self.update_config_file(str(path), runtime=True)
            if getattr(self, 'go_generation', None):
                path.with_suffix('.go.json').write_text(json.dumps(self.go_generation), encoding='utf-8')
            yield str(path)

    def update_config_file(self, config_file, *, runtime=False):
        service = self.engine_service
        engine = self.engine
        if engine == pdf2zh:
            # 更新llm api config
            config_map = pdf2zh_config_map.get(service, {})
            with open(config_file, 'r', encoding='utf-8') as f:
                old_config = json.load(f)

            new_config = old_config.copy()
            if self.replace_api_config:
                for entry in new_config.get('translators', []):
                    if entry.get('name') == service:
                        entry['envs'] = {}

            # 更新字体
            if os.path.exists(self.font_file):
                new_config['NOTO_FONT_PATH'] = self.font_file
                logger.info("✏️ 更新字体路径: %s", self.font_file)

            if not config_map:
                # Font configuration is independent of translator credentials.
                with open(config_file, 'w', encoding='utf-8') as f:
                    json.dump(new_config, f, indent=4, ensure_ascii=False)
                return

            # 我们假设config.json文件的格式没有问题
            translator = None
            for t in new_config['translators']:
                if t.get('name') == service:
                    translator = t
                    break
            
            if translator is None:
                logger.info("✏️ 服务 '%s' 在先前配置中不存在, 创建新配置", service)
                translator = {'name': service, 'envs': {}}
                new_config['translators'].append(translator)
            else:
                if not isinstance(translator.get('envs'), dict): 
                    translator['envs'] = {}

            translator_keys = []
            if 'extraData' in config_map:
                for key in config_map['extraData']:
                    translator_keys.append(key)

            # 先对三个基本的参数进行映射, 如果存在映射关系, 则更新
            keys = ['apiKey', 'apiUrl', 'model'] 
            for key in keys:
                if key in self.llm_api and key in config_map:
                    value = self.llm_api[key]
                    mapped_key = config_map[key]
                    if self.replace_api_config or value not in (None, "", [], {}):
                        translator['envs'][mapped_key] = value
                        translator_keys.append(mapped_key)
                        logger.info("✏️ 更新 %s: %s = %s", key, mapped_key, _safe_log_value(mapped_key, value))
                    else:
                        translator_keys.append(mapped_key)
                        logger.info("✏️ 跳过 %s: %s = %s (empty or null)", key, mapped_key, value)

            # 将用户设置的extraData也进行映射, 如果存在映射关系, 则更新
            if 'extraData' in self.llm_api and isinstance(self.llm_api['extraData'], dict):
                for key, value in self.llm_api['extraData'].items():
                    if key == "mathCompatibility":
                        continue  # Server-only flag, never a translator setting.
                    if value not in (None, "", [], {}):
                        translator['envs'][key] = value
                        translator_keys.append(key)
                        logger.info("✏️ 更新 extraData: %s = %s", key, _safe_log_value(key, value))
                    else:
                        logger.info("✏️ 跳过 extraData: %s = %s (empty or null)", key, value)

            # 将所有不在translator_keys中的key删除
            for key in list(translator['envs']):
                if key not in translator_keys:
                    del translator['envs'][key]
                    logger.info("✏️ 删除旧 %s", key)

            with open(config_file, 'w', encoding='utf-8') as f:
                json.dump(new_config, f, indent=4, ensure_ascii=False)
                logger.info("✏️ 更新 config file: %s", config_file)
            
        elif engine == pdf2zh_next: # toml文件, 格式参考server/config/config.toml.example
            service = resolve_pdf2zh_next_service(service)
            config_map = pdf2zh_next_config_map.get(service, {})
            if not config_map and service not in ("bing", "google"):
                logger.warning("✏️ No config_map found for service: %s, 如果是新的服务, 请联系开发者更新config_map", service)
                return

            with open(config_file, 'r', encoding='utf-8') as f:
                old_config = toml.load(f)

            if self.replace_api_config:
                old_config[f'{service}_detail'] = {}

            if service == 'openai':
                validate_openai_none(self.llm_api, old_config)

            # A previous DeepSeek V4 attempt may have written 2.9-only fields.
            # For every non-DeepSeek request, scrub those fields before an older
            # runtime gets a chance to parse the shared config.toml.
            if service != 'deepseek':
                old_deepseek_detail = old_config.get('deepseek_detail')
                if isinstance(old_deepseek_detail, dict):
                    remove_stale_thinking_fields(old_deepseek_detail, '')

            # extraData is the generic plugin transport. DeepSeek V4 uses it to
            # carry the user's intent, but the server normalizes the values here
            # and execute.py later maps them to the exact upstream CLI flags.
            effective_deepseek_model = ''
            if service == 'deepseek':
                effective_deepseek_model = normalize_deepseek_extra_data(
                    self.llm_api,
                    old_config,
                )
                if is_deepseek_thinking_model(effective_deepseek_model):
                    extra_data = self.llm_api.get("extraData") or {}
                    thinking_mode = extra_data.get(
                        "deepseek_thinking_mode", "disabled"
                    )
                    # winexe bypasses execute_with_progress(), so protect that
                    # execution path here. uv/conda/system runtimes are checked
                    # against the exact executable immediately before launch.
                    write_thinking_fields = validate_winexe_runtime_if_selected(
                        config_file,
                        effective_deepseek_model,
                        thinking_mode=thinking_mode,
                    )
                    if not write_thinking_fields:
                        extra_data.pop("deepseek_thinking_mode", None)
                        extra_data.pop("deepseek_reasoning_effort", None)
                        self.llm_api["extraData"] = extra_data

            new_config = old_config.copy() # 我们假设config.toml文件的格式没有问题

            # Keep request-scoped pdf2zh_next options in config.toml so they work
            # even when there is no dedicated CLI wiring in server.py.
            translation_config = new_config.setdefault('translation', {})
            translation_config['pool_max_workers'] = self.pool_size if self.pool_size > 0 else 'null'
            pdf_config = new_config.setdefault('pdf', {})
            pdf_config['only_include_translated_page'] = self.only_include_translated_page
            pdf_config['translate_table_text'] = self.translate_table_text

            translator = None 
            if f'{service}_detail' in new_config:
                translator = new_config[f'{service}_detail']
            else:
                logger.info("✏️ 服务 '%s' 在先前配置中不存在, 创建新配置", service)
                translator = {}
                new_config[f'{service}_detail'] = translator

            if service == 'deepseek':
                remove_stale_thinking_fields(translator, effective_deepseek_model)
                if self.llm_api['extraData'].get('deepseek_thinking_mode') != 'enabled':
                    # An effort saved by the previous request must not survive
                    # disabling thinking (or switching to a non-V4 model).
                    translator.pop('deepseek_reasoning_effort', None)
            elif service == 'openai':
                # Older zotero-pdf2zh releases exposed the correctly spelled
                # key, while pdf2zh_next intentionally retains the historical
                # "temprature" typo. Migrate both saved TOML and persisted
                # plugin extraData without affecting OpenAI-compatible services.
                _normalize_openai_send_temperature_key(translator)
                _normalize_openai_send_temperature_key(
                    self.llm_api.get('extraData')
                )
            
            translator_keys = ['translate_engine_type', 'support_llm']
            if 'extraData' in config_map:
                for key in config_map['extraData']:
                    translator_keys.append(key)

            keys = ['apiKey', 'apiUrl', 'model']
            for key in keys:
                if key in self.llm_api and key in config_map:
                    value = self.llm_api[key]
                    mapped_key = config_map[key]
                    if self.replace_api_config or value not in (None, "", [], {}):
                        translator[mapped_key] = value
                        translator_keys.append(mapped_key)
                        logger.info("✏️ 更新 %s: %s = %s", key, mapped_key, _safe_log_value(mapped_key, value))
                    else:
                        translator_keys.append(mapped_key)
                        logger.info("✏️ 跳过 %s: %s = %s (empty or null)", key, mapped_key, value)
            
            # 将用户设置的extraData也进行映射, 如果存在映射关系, 则更新
            if 'extraData' in self.llm_api and isinstance(self.llm_api['extraData'], dict):
                for key, value in self.llm_api['extraData'].items():
                    if key == "mathCompatibility":
                        continue  # Server-only flag, never a translator setting.
                    coerced = coerce_pdf2zh_next_extra_value(key, value)
                    if coerced not in (None, "", [], {}):
                        translator[key] = coerced
                        translator_keys.append(key)
                        logger.info("✏️ 更新 extraData: %s = %s", key, _safe_log_value(key, coerced))
                    else:
                        logger.info("✏️ 跳过 extraData: %s = %s (empty or null)", key, value)

            if service == 'siliconflow':
                extra = self.llm_api.get('extraData')
                _apply_siliconflow_thinking(translator, extra if isinstance(extra, dict) else {})

            # 将translator中, 所有不在translator_keys中的key删除
            for key in list(translator.keys()):
                if key not in translator_keys: 
                    del translator[key]
                    logger.info("✏️ 删除旧 %s", key)

            if runtime:
                apply_luna_temperature_policy(new_config)

            with open(config_file, 'w', encoding='utf-8') as f:
                toml.dump(new_config, f)
                logger.info("✏️ 更新 config file: %s", config_file)

            # server.py in older releases uses a legacy singular pool flag.
            # The worker count is already persisted above, so suppress that CLI path.
            self.pool_size = 0
        else:
            logger.warning("✏️ 不支持的引擎类型: %s", engine)
