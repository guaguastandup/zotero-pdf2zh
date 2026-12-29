## Zotero PDF2zh Server
# guaguastandup
# zotero-pdf2zh
import os
import sys

if __package__:
    # When copied into site-packages/zotero_pdf2zh, the bundled ``utils``
    # directory must be importable under the absolute name used below.
    try:
        from . import utils as _bundled_utils
        sys.modules.setdefault('utils', _bundled_utils)
    except Exception:
        pass

# A previous update may have been interrupted between module replacements.
# Restore before importing the engine, config or Flask application.
_trial_start = False
if __name__ == "__main__":
    from update_server import PENDING, recover_on_start
    _here = os.path.dirname(os.path.abspath(__file__))
    if os.path.lexists(os.path.join(_here, PENDING)):
        try:
            _trial_start = recover_on_start(_here)
        except Exception as error:
            raise SystemExit(f"恢复未完成，已保留备份 / Recovery incomplete, backup retained: {error}")

from flask import Flask, request, jsonify, send_file, Response, g
from werkzeug.serving import WSGIRequestHandler
import base64
import hashlib
import subprocess
import json, toml
import shutil
import tempfile
import unicodedata
import weakref
from pathlib import Path
from pypdf import PdfReader
from utils.asset_warmup import AssetWarmup, AssetWarmupError, LayoutProbeError, retryable_warmup
from utils.hymt_runtime import HyError, LocalRuntime, SERVICE as HYMT, runner_asset
from utils.error_catalog import access_violation, EngineSetupError, FREE_SERVICES, failure_diagnosis
from utils.next_runtime import external_next_python
from utils.hook_report import job_report
from contextlib import ExitStack
from utils.venv import VirtualEnvManager
from utils.environment_lifecycle import (
    ENGINE_ENV_NAMES,
    _installation_lock,
    managed_runtime_health,
    find_existing_environment,
    format_versions,
    pdf2zh_next_meets_minimum,
    read_versions,
    resolve_environment_python,
)
from utils.config import Config, clear_saved_credential
from utils.glossary_upload import temporary_glossary, validate_glossary_csv
from utils.config_migration import prepare_config_files
from utils.cropper import Cropper
import traceback
import argparse
import asyncio
import sys  # 用于退出脚本
import re   # 用于解析版本号和提取错误信息
import io
import http.client
import socket  # 用于端口检查
import time    # 用于 SSE 推送间隔
import threading
import uuid    # 用于生成任务唯一标识
from datetime import datetime  # 用于记录任务开始/结束时间
# 导入自动更新模块
from utils.auto_update import check_for_updates, download_and_start, fetch_and_show_notices
from utils.update_interaction import source_update_requested, update_mode
# 导入任务管理器（用于 index.html 前端进度显示）
from utils.task_manager import task_manager
from utils.error_catalog import classify_error_blob, classify_error_message, record_unknown_error, sanitize_diagnostic_sample
from utils.doctor_service import run_server_doctor, task_diagnostic_report
from utils.port_discovery import clear_port_discovery, resolve_server_port, write_port_discovery
from utils.server_prefs import clamp_max_concurrent_jobs, load_server_prefs, save_server_prefs
from utils.execute import (
    TaskCancelledError,
    execute_with_pipes,
    last_child_output,
    append_task_log,
    clear_engine_tail,
    execute_with_progress,
    get_task_log_lines,
    recent_engine_output,
)
from utils.log_tee import active_log_file, install_log_tee, sanitize_log_text, task_output, log_raw_text
from utils.table_mode import TABLE_MODES, runnable_table_mode, validate_table_runtime
from utils.pdf2zh_font_retry import execute_legacy_pdf_with_font_fallback
from utils.wenyi import WenyiAdapter
from utils.wenyi_runtime import ManagedWenyiRuntime
from utils.wenyi_paths import WenyiPaths
from utils.logging_setup import (
    console_text,
    get_logger,
    redact_command,
    reset_request_id,
    set_request_id,
    setup_logging,
    task_log_context,
)

logger = get_logger("server")

# =====================================================# 终端进度行: 同一消息原位刷新; 旧 cmd.exe 降级为空格填充
# ============================================================
_ansi_support = None

def _terminal_ansi_ok():
    """Lazy: macOS/Linux 恒 True; Windows 尝试启用 VT 处理。"""
    global _ansi_support
    if _ansi_support is not None:
        return _ansi_support
    import platform
    if platform.system() != 'Windows':
        _ansi_support = True
    else:
        try:
            import ctypes
            kernel32 = ctypes.windll.kernel32
            handle = kernel32.GetStdHandle(-11)  # STD_OUTPUT_HANDLE
            mode = ctypes.c_uint32()
            if kernel32.GetConsoleMode(handle, ctypes.byref(mode)):
                kernel32.SetConsoleMode(handle, mode.value | 0x0004)
                _ansi_support = True
            else:
                _ansi_support = False
        except Exception:
            _ansi_support = False
    return _ansi_support

class _ProgressLine:
    """One-line progress that refreshes in place (or space-pads on old cmd.exe)."""

    def __init__(self):
        self._prev_len = 0
        self._prev_msg = ''
        self._active = False

    def write(self, text, message):
        if message != self._prev_msg and self._active:
            sys.stdout.write('\n')
            sys.stdout.flush()
        if _terminal_ansi_ok():
            sys.stdout.write(f"\r\033[K{text}")
        else:
            # 旧 cmd.exe: 用空格覆盖前一行可能更长的残留字符
            padding = ' ' * max(0, self._prev_len - len(text))
            sys.stdout.write(f"\r{text}{padding}")
        sys.stdout.flush()
        self._prev_len = len(text)
        self._prev_msg = message
        self._active = True

    def finish(self):
        if self._active:
            sys.stdout.write('\n')
            sys.stdout.flush()
            self._active = False


_VALUE_ERROR_RE = re.compile(r'(?m)^ValueError:\s*(?P<msg>.+)$')

__version__ = "4.4.2"
update_log = "远程/Docker 优先 HTTP 挂附件；新旧插件协议兼容；进度条显示翻译百分比；加固附件文件名；补齐额外字段白名单，可从下拉添加 *_enable_json_mode（默认关闭）。请同时更新插件和 Server。"

############# config file #########
pdf2zh      = 'pdf2zh'
pdf2zh_next = 'pdf2zh_next'
venv        = 'venv'

# TODO: 强制设置标准输出和标准错误的编码为 UTF-8
# sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8', errors='replace')
# sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding='utf-8', errors='replace')

# Windows 下防止子进程弹出控制台窗口
if sys.platform == 'win32':
    CREATE_NO_WINDOW = subprocess.CREATE_NO_WINDOW
else:
    CREATE_NO_WINDOW = 0

# 所有系统: 获取当前脚本server.py所在的路径
root_path     = os.environ.get('ZOTERO_PDF2ZH_DATA_DIR') or os.path.dirname(os.path.abspath(__file__))
config_folder = os.path.join(root_path, 'config')
output_folder = os.path.join(root_path, 'translated')
config_path = { # 配置文件路径
    pdf2zh:      os.path.join(config_folder, 'config.json'),
    pdf2zh_next: os.path.join(config_folder, 'config.toml'),
    venv:        os.path.join(config_folder, 'venv.json'),
}

######### venv config #########
venv_name = ENGINE_ENV_NAMES.copy()

default_env_tool = 'auto' # 自动沿用已有 uv/conda；新环境优先 uv
enable_venv = True

PORT = 8890     # 默认端口号


def local_server_version(port, observed=None):
    """Identify an already-running PDF2zh by its loopback health response."""
    connection = http.client.HTTPConnection('127.0.0.1', port, timeout=2)
    try:
        connection.request('GET', '/health')
        response = connection.getresponse()
        if response.status == 200:
            health = json.loads(response.read(16384))
            if (isinstance(health, dict) and health.get('status') == 'ok'
                    and health.get('message') == 'PDF2zh Server is running'
                    and isinstance(health.get('version'), str)):
                if observed is not None and isinstance(health.get('outputDir'), str):
                    observed[port] = health['outputDir']
                return health['version']
    except (OSError, http.client.HTTPException, ValueError):
        pass
    finally:
        connection.close()
    return None


class _QuietAccessHandler(WSGIRequestHandler):
    # 进度查询很勤，默认访问日志会插进 tqdm/rich 进度条中间。
    _SILENT_PREFIXES = (
        '/api/tasks',
        '/api/task',
        '/api/history',
        '/events',
        '/health',
        '/favicon',
        '/favicon.svg',
        '/bo.mp3',
        '/api/doctor',
        '/api/config',
        '/',
    )

    def log_request(self, code='-', size='-'):
        path = (getattr(self, 'path', None) or '').split('?', 1)[0]
        if str(code).startswith(("2", "3")) and any(path == prefix or path.startswith(prefix + '/') for prefix in self._SILENT_PREFIXES):
            return
        super().log_request(code, size)


class _JobFiles:
    """Keep one translation's working files private, then publish stable names."""
    _publish_lock = threading.Lock()
    _active = weakref.WeakSet()

    def __init__(self, output_root, input_name):
        self.input_name = input_name
        self.output_root = Path(output_root).resolve()
        self.output_root.mkdir(parents=True, exist_ok=True)
        self.directory = Path(tempfile.mkdtemp(prefix='.job-', dir=self.output_root))
        self._published = {}
        self.results_published = False
        self._prefix = f'job-{uuid.uuid4().hex}.'
        self._overlap = False
        self._claimed = set()
        self._input_key = self._name_key(input_name)
        with self._publish_lock:
            # A plugin can fetch either result long after both workers finish.
            # Give both overlapping jobs independent filenames from the start.
            for other in self._active:
                if other.output_root != self.output_root:
                    continue
                if other._input_key == self._input_key:
                    other._overlap = self._overlap = True
                else:
                    self._claimed.update(self._name_key(Path(p).name) for p in other._published.values())
            self._active.add(self)

    @staticmethod
    def _name_key(name):
        return unicodedata.normalize('NFC', name).casefold()

    def publish(self, paths, *, recovery=False):
        # A failed job must never replace a successful result, even when two
        # jobs with the same title reach this point at the same time.
        with self._publish_lock:
            return self._publish_locked(paths, recovery)

    def _publish_locked(self, paths, recovery):
        published = []
        pending = {}
        root = self.output_root.resolve()
        uploaded = self.directory / self.input_name
        for raw in paths:
            if Path(raw).is_symlink():
                raise ValueError('任务结果不能是符号链接。')
            source = Path(raw).resolve()
            if source.parent != self.directory.resolve():
                raise ValueError('任务结果文件不在本次任务目录中。')
            if source in self._published:
                published.append(self._published[source])
                continue
            if not source.is_file() or not source.stat().st_size:
                raise RuntimeError(f'任务结果文件为空或缺失：{source.name}')
            if uploaded.exists() and source.samefile(uploaded):
                raise ValueError('不能将原始上传文件作为任务结果。')
            # Serial jobs retain the historical stable product name.
            leaf = source.name
            if len(leaf.encode('utf-8')) > 255:
                leaf = leaf.encode('utf-8')[-255:].decode('utf-8', errors='ignore')
            if not leaf or leaf in {'.', '..'}:
                raise ValueError('任务结果文件名无效。')
            destination = root / leaf
            if destination.parent != root:
                raise ValueError('任务结果文件名无效。')
            key = self._name_key(leaf)
            reserved = re.match(r'^job-[0-9a-f]{32}\.', key)
            if (self._overlap or key in self._claimed
                    or ((recovery or reserved) and os.path.lexists(destination))):
                tail = leaf.encode('utf-8')[-(255 - len(self._prefix)):].decode('utf-8', errors='ignore')
                destination = root / (self._prefix + tail)
            pending[source] = destination
            published.append(str(destination))
        # Validate the entire batch before replacing any previous result.
        for source, destination in pending.items():
            os.replace(source, destination)
            self._published[source] = str(destination)
            # Different inputs (e.g. LR and TB duals) can produce one compare
            # name. Prevent overlapping workers from reusing this exact path.
            key = self._name_key(destination.name)
            for other in self._active:
                if other is not self and not other._overlap and other.output_root == root:
                    other._claimed.add(key)
        return published

    def preserve_outputs(self, save_glossary=False):
        # Keep generated PDFs for recovery even when later post-processing
        # fails. Never publish the uploaded source as a translated result.
        uploaded = self.directory / self.input_name
        paths = [path for path in self.directory.iterdir()
                 if not path.is_symlink() and path.is_file() and path.stat().st_size
                 and path.name != self.input_name and not (uploaded.exists() and path.samefile(uploaded))
                 and (path.suffix.lower() == '.pdf'
                      or (save_glossary and path.name.endswith('.glossary.csv')))]
        self.publish(paths, recovery=True)

    def cleanup(self):
        with self._publish_lock:
            self._active.discard(self)
        try:
            shutil.rmtree(self.directory)
        except FileNotFoundError:
            pass


class OutputIncompleteError(RuntimeError):
    """Snapshot the private job before cleanup moves any partial outputs."""

    def __init__(self, missing, expected, observed):
        super().__init__("翻译结果不完整。未找到可用的译文文件：" + ("、".join(missing) or "PDF"))
        self.check = {"missing": missing, "expected": expected, "observed": observed}


def _usable_output(path, source=None):
    try:
        return (not path.is_symlink() and path.is_file() and path.stat().st_size > 0
                and not (source and source.exists() and path.samefile(source)))
    except OSError:
        return False


def _next_output_path(folder, source, markers, lang, kind, private):
    """Only allow variations of the same stem, locale, watermark and product."""
    expected = [folder / f"{source.stem}{marker}.{lang}.{kind}.pdf" for marker in markers]
    for path in expected:
        if _usable_output(path, source):
            return path
    # Never look for alternatives in a shared directory or guess between files.
    if private:
        key = _JobFiles._name_key
        names = {key(f"{source.stem}{marker}.{locale}.{kind}.pdf")
                 for marker in markers for locale in (lang, lang.replace("-", "_"), lang.replace("_", "-"))}
        try:
            matches = [path for path in folder.iterdir()
                       if key(path.name) in names and _usable_output(path, source)]
            if len(matches) == 1:
                return matches[0]
        except OSError:
            pass
    return expected[0]


class PDFTranslator:

    def __init__(self, args):
        self._args = args
        self.next_runtime = {"state": "checking" if args.enable_venv and not self._uses_winexe() else "external"}
        self._runtime_probe_lock = threading.Lock()
        self._checked_python = None
        self.asset_warmup = AssetWarmup()
        self.hymt = LocalRuntime(root_path)
        self.app = Flask(__name__)
        max_jobs = getattr(args, 'max_concurrent_jobs', None)
        if max_jobs is None:
            saved = load_server_prefs(config_folder).get('max_concurrent_jobs')
            if saved is not None:
                max_jobs = saved
        if max_jobs is not None:
            task_manager.configure_concurrency(clamp_max_concurrent_jobs(max_jobs))
        if args.enable_venv:
            self.env_manager = VirtualEnvManager(config_path[venv], venv_name, args.env_tool, args.enable_mirror, args.skip_install, args.mirror_source,
                                                  prompt_update=not getattr(args, "source_update_offered", False))
        self.cropper = Cropper()
        python = getattr(args, 'wenyi_python', None)
        bridge_url = getattr(args, 'wenyi_bridge_url', None)
        wenyi_paths = WenyiPaths.resolve(
            getattr(args, 'wenyi_data_dir', None), getattr(args, 'wenyi_cache_dir', None),
        )
        runtime = (
            ManagedWenyiRuntime(
                self.env_manager, wenyi_paths.runtime,
                session_root=wenyi_paths.sessions, cache_root=wenyi_paths.cache,
                bridge_url=bridge_url,
            )
            if args.enable_venv and not python else None
        )
        self.wenyi = WenyiAdapter(
            wenyi_paths.tasks, output_folder,
            state_root=wenyi_paths.translations, cache_root=wenyi_paths.cache, python=python,
            bridge_url=bridge_url or 'http://127.0.0.1:8765',
            timeout=getattr(args, 'wenyi_timeout', 10800),
            runtime=runtime,
        )
        self.setup_routes()
        self._setup_request_logging()

    def _setup_request_logging(self):
        @self.app.before_request
        def _before_request_log():
            req_id = uuid.uuid4().hex[:8]
            g._req_id_token = set_request_id(req_id)
            g._req_started_at = time.monotonic()

        @self.app.after_request
        def _after_request_log(response):
            path = request.path or ''
            if response.status_code >= 400 or not any(
                path == prefix or path.startswith(prefix + '/')
                for prefix in _QuietAccessHandler._SILENT_PREFIXES
            ):
                elapsed_ms = (time.monotonic() - getattr(g, '_req_started_at', time.monotonic())) * 1000.0
                logger.info("HTTP %s %s -> %s (%.0f ms)", request.method, path, response.status_code, elapsed_ms)
            return response

        @self.app.teardown_request
        def _teardown_request_log(_exc):
            token = getattr(g, '_req_id_token', None)
            if token is not None:
                reset_request_id(token)
                g._req_id_token = None

    def setup_routes(self):
        # 新增：首页路由 - 提供 index.html 前端进度监控页面
        self.app.add_url_rule('/', 'index', self.index)

        self.app.add_url_rule('/translate', 'translate', self.translate, methods=['POST'])
        self.app.add_url_rule('/crop', 'crop', self.crop, methods=['POST'])
        self.app.add_url_rule('/crop-compare', 'crop-compare', self.crop_compare, methods=['POST'])
        self.app.add_url_rule('/compare', 'compare', self.compare, methods=['POST'])
        self.app.add_url_rule(
            '/translatedFile/<path:filename>',
            'download',
            self.download_file,
            methods=['GET', 'HEAD'],
        )
        self.app.add_url_rule(
            '/translatedInfo',
            'translated_info',
            self.translated_info,
            methods=['GET'],
        )

        # 新增：健康检查端点 - 用于检查服务器状态
        self.app.add_url_rule('/health', 'health', self.health_check)
        # 新增：SSE 端点 - 实时推送翻译进度给 index.html 前端
        self.app.add_url_rule('/events', 'events', self.events)
        # 新增：历史记录 API - 供 index.html 前端获取翻译历史
        self.app.add_url_rule('/api/history', 'history', self.get_history)
        self.app.add_url_rule('/api/tasks', 'tasks', self.get_tasks)
        self.app.add_url_rule('/api/task/<task_id>/log', 'task_log', self.get_task_log, methods=['GET'])
        # Wenyi registers a separate stop event for each task.
        self.app.add_url_rule('/api/task/cancel', 'task_cancel', self.task_cancel, methods=['POST'])
        # 新增：配置信息 API - 供 index.html 前端显示当前服务配置
        self.app.add_url_rule('/api/config', 'config', self.get_config)
        # 新增：运行时调整最大并行任务数并持久化
        self.app.add_url_rule('/api/hymt/unload', 'unload_idle_hymt', self.unload_idle_hymt, methods=['POST'])
        self.app.add_url_rule('/api/config/concurrency', 'set_concurrency', self.set_concurrency, methods=['POST'])
        # 新增：一键环境自检与脱敏排障报告 API
        self.app.add_url_rule('/api/doctor', 'doctor', self.get_doctor, methods=['GET'])
        # 新增：清除某个服务保存在配置文件里的 API Key（插件删除 LLM API 配置时调用）
        self.app.add_url_rule('/api/llm-api/clear', 'llm_api_clear', self.llm_api_clear, methods=['POST'])
        # 新增：favicon 路由
        self.app.add_url_rule('/favicon.svg', 'favicon', self.favicon)
        # 新增：提示音音频路由
        self.app.add_url_rule('/bo.mp3', 'notification_sound', self.notification_sound)

    ##################################################################
    # 健康检查端点 /health - 检查服务器状态
    # 返回JSON格式的服务器状态信息，包括状态码、版本号和消息
    ##################################################################
    def health_check(self):
        return jsonify({
            'status': 'ok',
            'version': __version__,
            'message': 'PDF2zh Server is running',
            'hyMtRuntime': self.hymt.status(),
            'nextRuntime': self._next_status() if hasattr(self, 'next_runtime') else {'state': 'external'},
            'outputDir': os.path.abspath(output_folder),
            'tableModes': list(TABLE_MODES),
            'referenceSkip': True,  # Protocol support; engine version checked per job.
            'deepseekFlashThinkingPatch': True,  # Runtime validated per job.
            'engines': ['pdf2zh', 'pdf2zh_next', 'wenyi', *(['omni_paper'] if self.app.extensions.get('omni_engine') else [])],  # Runtime validated per job.
            'omniPaper': bool(self.app.extensions.get('omni_engine')),
            'omniPaperStatus': self.app.config.get('OMNI_STATUS', 'unavailable'),
            'supportsGlossaryUpload': True,
            'customServices': True,
            'bingEdge': self._supports_bing_edge(),
            'bingEdgeLegacy': True,
            'hybridPool': (['glmFlash'] + (['hymt'] if runner_asset() else [])) if self._supports_bing_edge() else [],
            'chatProviders': (['index-translate', 'opencode-go', 'hybrid-free']
                              + ([HYMT] if runner_asset() else [])) if self._supports_bing_edge() else [],
            'requestScopedConfig': True,
        }), 200

    ##################################################################
    # 首页路由 / - 提供 index.html 前端进度监控页面
    ##################################################################
    def index(self):
        try:
            index_path = os.path.join(root_path, 'index.html')
            if os.path.exists(index_path):
                return send_file(index_path)
            else:
                return jsonify({'status': 'error', 'message': 'index.html not found'}), 404
        except Exception as e:
            return jsonify({'status': 'error', 'message': str(e)}), 500

    ##################################################################
    # SSE (Server-Sent Events) 端点 /events - 实时推送翻译进度给前端
    # index.html 通过 EventSource('/events') 接收数据
    ##################################################################
    def _active_tasks_with_omni(self):
        items = list(task_manager.get_active_tasks_list())
        monitor = self.app.extensions.get('omni_monitor')
        if monitor is not None:
            try:
                items.extend(monitor.tasks(history=False))
            except Exception:
                pass
        return items

    def _history_with_omni(self):
        items = list(task_manager.get_history())
        monitor = self.app.extensions.get('omni_monitor')
        if monitor is not None:
            try:
                items.extend(monitor.tasks(history=True))
                items.sort(key=lambda x: str(x.get('endTime') or x.get('startTime') or ''), reverse=True)
            except Exception:
                pass
        return items

    def events(self):
        def generate():
            while True:
                try:
                    tasks_data = {
                        'type': 'tasks',
                        'data': self._active_tasks_with_omni(),
                        'hyMtRuntime': self.hymt.status(),
                        'nextRuntime': self._next_status() if hasattr(self, 'next_runtime') else {},
                    }
                    yield f"data: {json.dumps(tasks_data)}\n\n"
                    time.sleep(1)  # 每秒推送一次
                except GeneratorExit:
                    break
        return Response(
            generate(),
            mimetype='text/event-stream',
            headers={
                'Cache-Control': 'no-cache, no-store',
                'X-Accel-Buffering': 'no',
            },
        )

    ##################################################################
    # 历史记录 API /api/history - 供 index.html 前端获取翻译历史
    ##################################################################
    def get_history(self):
        return jsonify({'status': 'success', 'history': self._history_with_omni()})


    def task_cancel(self):
        data = request.get_json(silent=True)
        task_id = data.get('taskId') if isinstance(data, dict) else None
        if not isinstance(task_id, str) or not task_id.strip():
            return jsonify({'status': 'error', 'message': '缺少有效的任务编号。'}), 400
        task_id = task_id.strip()
        monitor = self.app.extensions.get('omni_monitor')
        if monitor is not None:
            omni_cancelled = monitor.cancel(task_id)
            if omni_cancelled is not None:
                return jsonify({'status': 'success' if omni_cancelled else 'error',
                                'message': '已取消' if omni_cancelled else '任务正在保存结果或已结束，无法取消。'}), 200 if omni_cancelled else 409
        task = task_manager.get_task(task_id)
        if not task:
            return jsonify({'status': 'error', 'message': '找不到该任务，请查看翻译历史。'}), 404
        cancelled = task_manager.cancel_task(task_id, message='用户已取消此任务。')
        return jsonify({'status': 'success' if cancelled else 'error',
                        'message': '已取消' if cancelled else '任务正在保存结果或已结束，无法取消。'}), 200 if cancelled else 409

    def get_tasks(self):
        return jsonify({'status': 'success', 'tasks': self._active_tasks_with_omni()})

    def get_task_log(self, task_id):
        task_id = str(task_id or '').strip()
        if not task_id:
            return jsonify({'status': 'error', 'message': '缺少有效的任务编号。'}), 400
        monitor = self.app.extensions.get('omni_monitor')
        if monitor is not None:
            omni_log = monitor.log(task_id)
            if omni_log is not None:
                return jsonify(omni_log)
        lines = get_task_log_lines(task_id, max_lines=160)
        task = task_manager.get_task(task_id)
        history_match = next((item for item in task_manager.get_history()
                              if item.get('taskId') == task_id), None)
        if request.args.get("full") == "1":
            output = task_output(task_id)
            # This is the actual terminal stream. Do not synthesize a report
            # or silently advertise the compatibility tail as a complete log.
            complete_start = bool(output and "PDF2zh task start" in output.split("\n", 1)[0])
            if not complete_start:
                note = ("[日志不完整，任务开头已轮转或未写入 server.log。]"
                        if request.args.get("lang", "zh").startswith("zh")
                        else "[Partial log. Task start unavailable in server.log.]")
                output = note + "\n" + (output or "\n".join(lines))
            return jsonify(status="success", taskId=task_id, logText=output,
                           active=bool(task and task.get("active")))
        report = task_diagnostic_report(task or history_match or {'taskId': task_id}, lines,
                                       server_version=__version__,
                                       lang=request.args.get('lang', 'zh'),
                                       log_path=active_log_file() or os.path.join(root_path, 'logs', 'server.log'))
        return jsonify({
            'status': 'success',
            'taskId': task_id,
            'active': bool(task and task.get('active')),
            'lines': lines,
            'reportText': report,
        })

    ##################################################################
    # 配置信息 API /api/config - 供 index.html 前端显示当前服务配置
    ##################################################################
    def get_config(self):
        runtime_args = getattr(self, '_args', None) or globals().get('args')
        enable_mirror = bool(getattr(runtime_args, 'enable_mirror', True))
        config_info = {
            'version': __version__,
            'port': getattr(runtime_args, 'port', PORT),
            'enable_venv': bool(getattr(runtime_args, 'enable_venv', enable_venv)),
            'env_tool': getattr(runtime_args, 'env_tool', default_env_tool),
            'enable_mirror': enable_mirror,
            'mirror_source': getattr(runtime_args, 'mirror_source', '-') if enable_mirror else '-',
            'skip_install': bool(getattr(runtime_args, 'skip_install', False)),
            'enable_winexe': bool(getattr(runtime_args, 'enable_winexe', False)),
            'max_concurrent_jobs': task_manager.max_concurrent,
            'log_file': active_log_file() or os.path.join(root_path, 'logs', 'server.log'),
        }
        return jsonify({'status': 'success', 'config': config_info})

    def unload_idle_hymt(self):
        if not request.is_json or request.get_json(silent=True) != {"idle": True}:
            return jsonify(status="invalid"), 400
        if not self.hymt.unload_idle():
            return jsonify(status="busy"), 409
        return jsonify(status="ok")

    def set_concurrency(self):
        data = request.get_json(silent=True)
        if not isinstance(data, dict) or 'max_concurrent_jobs' not in data:
            return jsonify({'status': 'error', 'message': '缺少 max_concurrent_jobs 参数。'}), 400
        raw = data.get('max_concurrent_jobs')
        try:
            parsed = int(raw)
        except (TypeError, ValueError):
            return jsonify({'status': 'error', 'message': 'max_concurrent_jobs 必须为 1 到 8 的整数。'}), 400
        clamped = clamp_max_concurrent_jobs(parsed)
        task_manager.configure_concurrency(clamped)
        save_server_prefs(config_folder, {'max_concurrent_jobs': clamped})
        runtime_args = getattr(self, '_args', None)
        if runtime_args is not None:
            setattr(runtime_args, 'max_concurrent_jobs', clamped)
        print(f"⚙️ [Zotero PDF2zh Server] 最大并行任务数已更新为: {clamped}")
        return jsonify({'status': 'success', 'max_concurrent_jobs': task_manager.max_concurrent}), 200

    def get_doctor(self):
        runtime_args = getattr(self, '_args', None) or globals().get('args')
        recent_failures = [
            item for item in task_manager.get_history()
            if item.get('status') == 'failed'
        ][:5]
        report = run_server_doctor(
            root_path=root_path,
            args=runtime_args,
            server_version=__version__,
            output_folder=output_folder,
            config_folder=config_folder,
            recent_failures=recent_failures,
            task_log_reader=get_task_log_lines,
            lang=request.args.get('lang', 'zh'),
        )
        return jsonify(report), 200

    ##################################################################
    # 清除已保存的密钥 API /api/llm-api/clear
    # 插件删除 LLM API 配置后调用，避免 server 继续复用 config 文件里的旧 Key
    ##################################################################
    def llm_api_clear(self):
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            return jsonify({'status': 'error', 'message': 'Invalid JSON request'}), 400
        service = str(data.get('service') or '').strip()
        if not service:
            return jsonify({'status': 'error', 'message': 'service is required'}), 400
        cleared = []
        failed = []
        for engine in (pdf2zh, pdf2zh_next):
            try:
                if clear_saved_credential(config_path.get(engine), engine, service):
                    cleared.append(engine)
            except Exception as exc:
                failed.append(engine)
                print(f"⚠️ 清除 {engine} 中 {service} 保存的密钥失败: {exc}")
        print(f"🧹 /api/llm-api/clear service={service} cleared={cleared}")
        return jsonify({'status': 'error' if failed else 'success', 'service': service, 'cleared': cleared, 'failed': failed}), 500 if failed else 200

    ##################################################################
    # Favicon 路由
    ##################################################################
    def favicon(self):
        favicon_path = os.path.join(root_path, 'favicon.svg')
        if os.path.exists(favicon_path):
            return send_file(favicon_path, mimetype='image/svg+xml')
        return '', 404

    ##################################################################
    # 提示音音频路由
    ##################################################################
    def notification_sound(self):
        sound_path = os.path.join(root_path, 'bo.mp3')
        if os.path.exists(sound_path):
            return send_file(sound_path, mimetype='audio/mpeg')
        return '', 404

    ##################################################################
    @classmethod
    def _safe_upload_filename(cls, raw_name):
        if not isinstance(raw_name, str):
            raise ValueError("Invalid PDF filename")
        name = raw_name.strip()
        if (
            not name
            or name in {'.', '..'}
            or '/' in name
            or '\\' in name
            or os.path.basename(name) != name
        ):
            raise ValueError("Invalid PDF filename")
        lower_name = name.lower()
        if not lower_name.endswith('.pdf'):
            raise ValueError("Only PDF uploads are accepted")
        # Engines write derived files before publish(), so leave room here for
        # their language, layout, glossary and job-ID suffixes or prefixes.
        limit = 255 - 64
        if sys.platform == "win32":
            # Allow for the job UUID and a long product suffix. Byte limiting
            # is conservative for UTF-16 and preserves the existing hash scheme.
            used = len(str(Path(output_folder).resolve()).encode("utf-16-le")) // 2
            limit = min(limit, max(32, 259 - used - 80))
        encoded = name.encode('utf-8')
        if len(encoded) <= limit:
            return name
        # Preserve the product type when a translated PDF is uploaded for
        # cropping. Distinguish papers that share the same long title prefix.
        ending = next((s for s, _ in cls._PRODUCT_SUFFIXES if lower_name.endswith(s)), '.pdf')
        tail = '-' + hashlib.sha256(encoded).hexdigest()[:12] + name[-len(ending):]
        prefix = encoded[:max(0, limit - len(tail.encode('utf-8')))].decode('utf-8', errors='ignore')
        return prefix.rstrip() + tail

    def process_request(self, task_id=None):
        data = request.get_json(silent=True)
        if not isinstance(data, dict):
            raise ValueError("Invalid JSON request")
        config = Config(data)
        # 插件未下发 API Key 时会静默复用 config 文件里的旧 Key，这里提前提示。
        config.detect_saved_credential_reuse(config_path.get(config.engine))
        if 'glossaryCsv' in data:
            if config.engine != pdf2zh_next:
                raise ValueError("自定义术语表需要使用 pdf2zh_next 引擎。")
            config.glossary_csv = validate_glossary_csv(data['glossaryCsv'])

        if config.engine == 'wenyi' and not task_id:
            raise ValueError("Wenyi v1 supports translation only, not crop or compare operations")
        file_name = self._safe_upload_filename(data.get('fileName'))
        file_content = data.get('fileContent', '')
        if not isinstance(file_content, str):
            raise ValueError("Invalid PDF content")
        if file_content.startswith('data:application/pdf;base64,'):
            file_content = file_content[len('data:application/pdf;base64,'):]
        try:
            decoded = base64.b64decode(''.join(file_content.split()), validate=True)
        except Exception as exc:
            raise ValueError(f"Invalid PDF content: {exc}") from exc

        if config.engine == 'wenyi':
            base = str(self.wenyi.workspace(task_id))
        else:
            config.job_files = _JobFiles(output_folder, file_name)
            base = str(config.job_files.directory)
        config.output_dir = base
        input_path = os.path.abspath(os.path.join(base, file_name))
        try:
            if os.path.commonpath([base, input_path]) != base:
                raise ValueError("Invalid PDF filename")
        except ValueError:
            self._cleanup_job_files(config)
            raise ValueError("Invalid PDF filename")

        try:
            with open(input_path, 'wb') as f:
                f.write(decoded)
        except Exception:
            self._cleanup_job_files(config)
            raise

        return input_path, config

    @staticmethod
    def _cleanup_job_files(config, *, recover_outputs=False):
        workspace = getattr(config, 'job_files', None)
        if workspace is not None:
            try:
                if recover_outputs and not workspace.results_published:
                    workspace.preserve_outputs(getattr(config, 'save_auto_extracted_glossary', False))
                workspace.cleanup()
            except (OSError, RuntimeError, ValueError) as exc:
                print(f"⚠️ 保存或清理任务文件失败，目录保留在 {workspace.directory}: {exc}")

    def _success_files_payload(self, paths, config=None):
        existing = [os.path.abspath(path) for path in paths or []]
        workspace = getattr(config, 'job_files', None)
        if workspace is not None:
            # Saving the extracted glossary is a separate user choice. Keep
            # those CSVs on disk even though Zotero only imports PDF results.
            glossary = []
            if getattr(config, 'save_auto_extracted_glossary', False):
                glossary = [p for p in workspace.directory.glob('*.glossary.csv')
                            if p.is_file() and not p.is_symlink() and p.stat().st_size]
            existing = workspace.publish([*existing, *glossary])[:len(existing)]
            workspace.results_published = bool(existing)
        elif existing:
            self._require_output_files(existing)
        return {
            'status': 'success',
            'fileList': [os.path.basename(p) for p in existing],
            'outputDir': os.path.abspath(output_folder),
            'filePaths': existing,
        }

    def _success_files_response(self, paths, config=None):
        return jsonify(self._success_files_payload(paths, config)), 200

    def _build_task_info(self, task_id, input_path, config, engine, start_time, status='开始处理'):
        output_types = []
        if config.mono: output_types.append('mono')
        if config.dual: output_types.append('dual')
        if config.mono_cut: output_types.append('mono-cut')
        if config.dual_cut: output_types.append('dual-cut')
        if config.compare: output_types.append('compare')
        if config.crop_compare: output_types.append('crop-compare')
        config_summary = {
            'sourceLang': config.sourceLang,
            'targetLang': config.targetLang,
            'outputTypes': output_types,
        }
        if engine == pdf2zh:
            config_summary['threadNum'] = config.thread_num
            config_summary['babeldoc'] = config.babeldoc
        elif engine == pdf2zh_next:
            config_summary['qps'] = config.qps
            config_summary['dualMode'] = config.dual_mode
            config_summary['noWatermark'] = config.no_watermark
            config_summary['ocr'] = config.ocr or config.auto_ocr
            for key, attribute in {'noDual':'no_dual', 'noMono':'no_mono', 'tableMode':'table_mode', 'mathCompatibility':'math_compatibility', 'skipReferences':'skip_references', 'translateTableText':'translate_table_text'}.items():
                config_summary[key] = getattr(config, attribute, None)
            config_summary['poolSize'] = config.pool_size
        if config.skip_last_pages and config.skip_last_pages > 0:
            config_summary['skipLastPages'] = config.skip_last_pages

        model_name = config.llm_api.get('model', '')
        service = config.service
        if not model_name:
            if service == 'siliconflowfree':
                model_name = "SiliconFlow Free"
            elif service in ('bing', 'bing-edge'):
                model_name = 'Bing 翻译'
            elif service == 'google':
                model_name = 'Google 翻译'
            else:
                model_name = f'{service} (默认模型)'

        task_record = {
            'taskId': task_id,
            'active': True,
            'finished': False,
            'fileName': os.path.basename(input_path),
            'engine': engine,
            'service': config.service,
            'modelName': model_name,
            'startTime': start_time.astimezone().isoformat(),
            'progress': 0,
            'status': status,
            'message': '正在初始化...',
            'config': config_summary,
            'warnings': list(getattr(config, 'warnings', []) or []),
        }
        return task_record

    @staticmethod
    def _truthy_flag(value):
        if value is True:
            return True
        if value is False or value is None:
            return False
        return str(value).strip().lower() in {'1', 'true', 'yes', 'async', 'accepted'}

    def _client_wants_async_job(self):
        # 新插件会带 asyncJob=true 或 X-PDF2zh-Protocol: accepted。
        # 旧官方插件 / DCC 4.0.3 都没有这个标记，必须同步返回 success+fileList，
        # 否则它们会把 accepted 当成失败，条目下挂不上文件。
        header = (request.headers.get('X-PDF2zh-Protocol') or '').strip().lower()
        if header in {'accepted', 'async'}:
            return True
        data = request.get_json(silent=True) or {}
        if not isinstance(data, dict):
            return False
        if 'asyncJob' in data:
            return self._truthy_flag(data.get('asyncJob'))
        protocol = str(data.get('clientProtocol') or '').strip().lower()
        return protocol in {'accepted', 'async'}

    def _start_accepted_job(self, task_id, task_info, worker, context, config=None):
        plugin_version = request.headers.get("X-PDF2zh-Plugin-Version", "")
        if re.fullmatch(r"[0-9][0-9a-zA-Z.+-]{0,39}", plugin_version):
            task_info["pluginVersion"] = plugin_version
        task_info["endpoint"] = context

        def run_worker():
            started_at = time.monotonic()
            recover_outputs = False
            with task_log_context(task_id):
                log_raw_text(f"PDF2zh task start | Server {__version__} | Plugin {task_info.get('pluginVersion', '-')}\n")
                logger.info(
                    console_text("▶️ 任务开始", "▶️ Task started") + " | endpoint=%s engine=%s service=%s file=%s",
                    context,
                    task_info.get('engine'),
                    task_info.get('service'),
                    task_info.get('fileName'),
                )
                try:
                    with task_manager.execution_slot(task_id):
                        append_task_log(
                            task_id,
                            f"开始执行: {task_info.get('fileName') or task_id} "
                            f"(引擎={task_info.get('engine') or '-'}, 服务={task_info.get('service') or '-'})",
                        )
                        with task_manager.bind_current_task(task_id):
                            result = worker()
                    elapsed = time.monotonic() - started_at
                    status = (result or {}).get('status', 'done') if isinstance(result, dict) else 'done'
                    files = (result or {}).get('fileList', []) if isinstance(result, dict) else []
                    logger.info(
                        console_text("🏁 任务结束", "🏁 Task finished") + " | endpoint=%s status=%s files=%d elapsed=%.2fs",
                        context,
                        status,
                        len(files),
                        elapsed,
                    )
                    return result
                except TaskCancelledError:
                    raise
                except Exception:
                    # Reserve failure recovery before it moves any files.
                    # If cancellation won, skip recovery in the finally block.
                    task_manager.begin_finalization(task_id)
                    recover_outputs = True
                    elapsed = time.monotonic() - started_at
                    logger.warning(
                        console_text("❌ 任务异常", "❌ Task error") + " | endpoint=%s elapsed=%.2fs",
                        context,
                        elapsed,
                    )
                    raise
                finally:
                    self._cleanup_job_files(config, recover_outputs=recover_outputs)
        # 新插件：POST 立刻 accepted，翻完后按 taskId 取结果，避免 Windows 长连接被掐。
        # 旧插件：阻塞到完成，再返回 {status: success, fileList, ...}。
        if task_info.get('engine') == 'wenyi':
            config.cancel_event = threading.Event()
            task_manager.add_task(task_id, task_info, stopper=config.cancel_event.set)
        else:
            task_manager.add_task(task_id, task_info)
        if self._client_wants_async_job():
            def run():
                try:
                    run_worker()
                except TaskCancelledError:
                    logger.info("🛑 任务已取消: %s", task_id)
                    task_manager.complete_task(task_id, 'cancelled', message='用户已取消此任务。')
                except Exception as exc:
                    if task_manager.is_cancelled(task_id):
                        logger.info("🛑 任务已取消: %s", task_id)
                        return
                    failure = self._exception_payload(exc, context=context, task_id=task_id)
                    task_manager.complete_task(
                        task_id, 'failed', failure['message'], error=failure['message'],
                        result=failure,
                    )
                finally:
                    # 裁剪超限的历史日志缓冲，保留最近任务的日志供网页端随时查阅。
                    clear_engine_tail(task_id)

            try:
                threading.Thread(target=run, daemon=True).start()
            except Exception:
                self._cleanup_job_files(config)
                raise
            payload = {'status': 'accepted', 'taskId': task_id}
            warnings = task_info.get('warnings')
            if warnings:
                payload['warnings'] = warnings
            return jsonify(payload), 200

        logger.info("ℹ️ 旧插件协议：同步等待完成后返回 fileList (%s)", context)
        try:
            payload = run_worker() or {}
            if payload.get('status') == 'error':
                return jsonify(payload), 500
            if payload.get('status') != 'success':
                return jsonify({
                    'status': 'error',
                    'message': payload.get('message') or 'Server 未返回任务结果。请查看任务日志。',
                }), 500
            return jsonify(payload), 200
        except TaskCancelledError:
            logger.info("🛑 任务已取消: %s", task_id)
            task_manager.complete_task(task_id, 'cancelled', message='用户已取消此任务。')
            return jsonify({'status': 'cancelled', 'message': '用户已取消此任务。'}), 499
        except Exception as exc:
            if task_manager.is_cancelled(task_id):
                logger.info("🛑 任务已取消: %s", task_id)
                return jsonify({'status': 'cancelled', 'message': '用户已取消此任务。'}), 499
            failure = self._exception_payload(exc, context=context, task_id=task_id)
            task_manager.complete_task(
                task_id, 'failed', failure['message'], error=failure['message'], result=failure,
            )
            return jsonify(failure), 500
        finally:
            clear_engine_tail(task_id)

    def _complete_job_files(self, task_id, paths, message, config=None):
        task_manager.begin_finalization(task_id)
        payload = self._success_files_payload(paths, config)
        current = task_manager.get_task(task_id) or {}
        if current.get('effects'):
            payload['effects'] = current['effects']
        if current.get('hybridStats'):
            payload['hybridStats'] = dict(current['hybridStats'])
        warnings = current.get('warnings')
        if warnings:
            payload['warnings'] = list(warnings)
        if not payload['fileList']:
            message = 'Server 没有生成可返回的 PDF。请先查看任务日志和输出目录。'
            append_task_log(task_id, f"[失败] {message}")
            task_manager.complete_task(task_id, 'failed', message, error=message)
            return {'status': 'error', 'message': message}
        for path in payload["filePaths"]:
            saved = console_text("已保存文件", "Saved file") + " · " + redact_command([path])
            logger.info("%s", saved)
            append_task_log(task_id, saved)
        append_task_log(task_id, f"[完成] {message}")
        task_manager.complete_task(
            task_id,
            'success',
            message,
            file_list=payload['fileList'],
            file_paths=payload['filePaths'],
            output_dir=payload['outputDir'],
            result=payload,
        )
        return payload

    def translated_info(self):
        # 列出 translated 目录里的 PDF，供网页预览 / 排障使用
        try:
            stem = (request.args.get('stem') or '').strip()
            base = os.path.abspath(output_folder)
            files = []
            if os.path.isdir(base):
                for name in os.listdir(base):
                    if not name.lower().endswith('.pdf'):
                        continue
                    bare_name = re.sub(r'^job-[0-9a-f]{32}\.', '', name)
                    if stem and not any(
                        candidate.startswith(stem + separator)
                        for candidate in (name, bare_name) for separator in ('-', '.', '_')
                    ):
                        continue
                    full = os.path.abspath(os.path.join(base, name))
                    try:
                        if os.path.commonpath([base, full]) != base:
                            continue
                    except ValueError:
                        continue
                    if os.path.islink(full) or not os.path.isfile(full):
                        continue
                    files.append({
                        'fileName': name,
                        'filePath': full,
                        'size': os.path.getsize(full),
                        'mtime': os.path.getmtime(full),
                    })
            files.sort(key=lambda item: item['mtime'], reverse=True)
            return jsonify({
                'status': 'ok',
                'outputDir': base,
                'files': files,
            }), 200
        except Exception as e:
            traceback.print_exc()
            return jsonify({'status': 'error', 'message': str(e)}), 500

    # 下载文件 /translatedFile/<filename>
    # 支持 ?preview=true 参数用于 index.html 的在线预览功能
    def download_file(self, filename):
        try:
            # Flask/Werkzeug has already decoded the route parameter once.
            # Decoding again would reinterpret literal names such as "%2F.pdf"
            # and break cross-platform downloads.
            if (not filename or filename in {'.', '..'} or '/' in filename or '\\' in filename
                    or '\0' in filename or os.path.basename(filename) != filename):
                return jsonify({'status': 'error', 'message': 'Invalid path'}), 400
            base = os.path.abspath(output_folder)
            full = os.path.abspath(os.path.join(output_folder, filename))
            # 防止目录穿越
            if os.path.commonpath([base, full]) != base:
                return jsonify({'status': 'error', 'message': 'Invalid path'}), 400

            if not os.path.islink(full) and os.path.isfile(full):
                # 如果 preview=true，则以内联方式返回（用于浏览器内预览）
                is_preview = request.args.get('preview') == 'true'
                return send_file(full, as_attachment=not is_preview)
            # 新增：不存在时明确返回 404，而不是什么都不返回
            return jsonify({'status': 'error', 'message': f'File not found: {filename}'}), 404
        except Exception as e:
            traceback.print_exc()
            return jsonify({'status': 'error', 'message': str(e)}), 500

    ############################# 核心逻辑 #############################
    # 翻译 /translate
    def translate(self):
        # 生成任务ID并记录开始时间（用于 index.html 前端进度显示）
        task_id = str(uuid.uuid4())
        start_time = datetime.now()

        config = None
        handed_off = False
        try:
            input_path, config = self.process_request(task_id)
            infile_type = self.get_filetype(input_path)
            engine = config.engine
            if not any((config.mono, config.dual, config.mono_cut, config.dual_cut, config.crop_compare, config.compare)):
                raise ValueError('请在「默认生成文件」中至少选择一种 PDF，再开始翻译。')
            task_info = self._build_task_info(
                task_id, input_path, config, engine, start_time, status='开始翻译'
            )

            if infile_type != 'origin':
                return jsonify({'status': 'error', 'message': 'Input file must be an original PDF file.'}), 400

            handed_off = True
            return self._start_accepted_job(
                task_id,
                task_info,
                lambda: self._execute_translate_job(task_id, input_path, config, engine),
                '/translate', config=config,
            )
        except Exception as e:
            task_manager.complete_task(task_id, 'failed', str(e), error=str(e))
            return self._handle_exception(e, context='/translate')
        finally:
            if not handed_off:
                self._cleanup_job_files(config)

    def _execute_translate_job(self, task_id, input_path, config, engine):
        if engine == 'wenyi':
            _line = _ProgressLine()
            def wenyi_progress(updates):
                task_manager.update_task(task_id, updates)
                message = updates.get('message') if isinstance(updates, dict) else None
                if message:
                    _line.write(
                        f"📖 [wenyi {task_id[:8]}] {updates.get('progress', '?')}% {message}",
                        message,
                    )
            try:
                fileList = self.wenyi.translate(
                    input_path, config, task_id, wenyi_progress, cancel_event=config.cancel_event,
                    before_publish=lambda: task_manager.begin_finalization(task_id),
                )
            finally:
                _line.finish()
        elif engine == pdf2zh:
            logger.info("🔍 PDF2zh 开始翻译文件...")
            mono_path, dual_path = self.translate_pdf(input_path, config, task_id)
            fileList = []
            native = 'LR' if config.babeldoc else 'TB'
            wanted = self._requested_dual_layout(config)
            # Cuts need alternating pages. Side-by-side compare needs one wide page.
            # Build whichever form the engine did not emit.
            task_manager.report_stage('正在转换双语页面布局...', task_id=task_id, progress=95)
            tb_path = self._ensure_dual_layout(dual_path, config, 'TB', native)
            lr_path = self._ensure_dual_layout(dual_path, config, 'LR', native)
            if config.mono:
                fileList.append(mono_path)
            if config.dual:
                fileList.append(lr_path if wanted == 'LR' else tb_path)
            if config.mono_cut:
                task_manager.report_stage('正在裁剪译文页面 (mono-cut)...', task_id=task_id, progress=96)
                mono_cut_path = self.get_filename_after_process(mono_path, 'mono-cut', engine)
                self.cropper.crop_pdf(config, mono_path, 'mono', mono_cut_path, 'mono-cut')
                fileList.append(mono_cut_path)
            if config.dual_cut:
                task_manager.report_stage('正在裁剪双语页面 (dual-cut)...', task_id=task_id, progress=97)
                dual_cut_path = self.get_filename_after_process(tb_path, 'dual-cut', engine)
                self.cropper.crop_pdf(config, tb_path, 'dual', dual_cut_path, 'dual-cut')
                fileList.append(dual_cut_path)
            if config.crop_compare:
                task_manager.report_stage('正在生成裁剪双语对照 (crop-compare)...', task_id=task_id, progress=98)
                crop_compare_path = self.get_filename_after_process(tb_path, 'crop-compare', engine)
                self.cropper.crop_pdf(config, tb_path, 'dual', crop_compare_path, 'crop-compare')
                fileList.append(crop_compare_path)
            if config.compare:
                task_manager.report_stage('正在拼接左右双语对照 (compare)...', task_id=task_id, progress=99)
                fileList.append(self._write_side_by_side(lr_path, config, engine, 'LR'))

        elif engine == pdf2zh_next:
            logger.info("🔍 PDF2zh_next 开始翻译文件...")
            if config.mono_cut or config.mono:
                config.no_mono = False
            if config.dual or config.dual_cut or config.crop_compare or config.compare:
                config.no_dual = False

            if config.no_dual and config.no_mono:
                raise ValueError("⚠️ [Zotero PDF2zh Server] pdf2zh_next 引擎至少需要生成 mono 或 dual 文件, 请检查 no_dual 和 no_mono 配置项")

            fileList = []
            retList = self.translate_pdf_next(input_path, config, task_id)

            if config.no_mono:
                dual_path = retList[0]
            else:
                mono_path = retList[0]
                if config.mono:
                    fileList.append(mono_path)
                if not config.no_dual:
                    dual_path = retList[1]

            # Canonicalize every pdf2zh_next dual output so later operations
            # can recover its layout even after the file is attached to Zotero
            # and uploaded again in a separate request.
            primary_dual_path = None
            LR_dual_path = None
            TB_dual_path = None
            if not config.no_dual:
                primary_dual_path = self._canonicalize_pdf2zh_next_dual(dual_path, config.dual_mode)
                if config.dual_mode == 'LR':
                    LR_dual_path = primary_dual_path
                    if config.dual_cut or config.crop_compare:
                        task_manager.report_stage('正在转换双语页面布局...', task_id=task_id, progress=95)
                        _, TB_dual_path = self.cropper.pdf_dual_mode(primary_dual_path, 'LR', 'TB')
                else:
                    TB_dual_path = primary_dual_path

                if config.dual:
                    fileList.append(primary_dual_path)

            if config.mono_cut:
                task_manager.report_stage('正在裁剪译文页面 (mono-cut)...', task_id=task_id, progress=96)
                mono_cut_path = self.get_filename_after_process(mono_path, 'mono-cut', engine)
                self.cropper.crop_pdf(config, mono_path, 'mono', mono_cut_path, 'mono-cut')
                fileList.append(mono_cut_path)

            if config.dual_cut:
                if not TB_dual_path:
                    raise ValueError("dual-cut 需要 TB dual 输入，但未能准备该布局。")
                task_manager.report_stage('正在裁剪双语页面 (dual-cut)...', task_id=task_id, progress=97)
                dual_cut_path = self.get_filename_after_process(TB_dual_path, 'dual-cut', engine)
                self.cropper.crop_pdf(config, TB_dual_path, 'dual', dual_cut_path, 'dual-cut')
                fileList.append(dual_cut_path)

            if config.crop_compare:
                if not TB_dual_path:
                    raise ValueError("crop-compare 需要 TB dual 输入，但未能准备该布局。")
                task_manager.report_stage('正在生成裁剪双语对照 (crop-compare)...', task_id=task_id, progress=98)
                crop_compare_path = self.get_filename_after_process(TB_dual_path, 'crop-compare', engine)
                self.cropper.crop_pdf(config, TB_dual_path, 'dual', crop_compare_path, 'crop-compare')
                fileList.append(crop_compare_path)

            if config.compare:
                layout = 'LR' if str(config.dual_mode).upper() == 'LR' else 'TB'
                source = LR_dual_path if layout == 'LR' else TB_dual_path
                if not source:
                    raise ValueError(f"compare 需要 {layout} dual 输入，但未能准备该布局。")
                task_manager.report_stage('正在拼接左右双语对照 (compare)...', task_id=task_id, progress=99)
                fileList.append(self._write_side_by_side(source, config, engine, layout))
        else:
            raise ValueError(f"Unsupported translation engine: {engine}")

        existing = self._require_output_files(fileList, task_id)
        for f in existing:
            size = os.path.getsize(f)
            logger.info("🐲 翻译成功, 生成文件: %s (%.2f MB)", f, size / 1024.0 / 1024.0)

        return self._complete_job_files(
            task_id, existing, f'成功生成 {len(existing)} 个文件', config=config,
        )

    def _handle_exception(self, exc, status_code=None, context=None):
        if status_code is None:
            status_code = 400 if isinstance(exc, ValueError) else 500
        return jsonify(self._exception_payload(exc, context=context)), status_code

    @staticmethod
    def _raw_error_blob(exc, task_id=None):
        if isinstance(exc, OutputIncompleteError):
            # A filename, warmup message or previous attempt is not evidence
            # about what this translation child reported.
            return last_child_output(task_id)
        if isinstance(exc, subprocess.CalledProcessError):
            # Some launchers merge stderr into stdout. Never use the full command
            # (including local paths and arguments) as the user-facing error.
            streams = []
            for stream in (exc.output, exc.stderr):
                if isinstance(stream, bytes):
                    stream = stream.decode('utf-8', errors='replace')
                if stream and stream not in streams:
                    streams.append(stream)
            return '\n'.join(streams).strip() or last_child_output(task_id) or f'Engine exit code {exc.returncode}'
        blob = str(exc)
        if task_id:
            tail = recent_engine_output(30, task_id=task_id)
            if tail:
                blob = f"{blob}\n{tail}"
        return blob

    @classmethod
    def _classify_exc(cls, exc, task_id=None):
        """从异常（优先引擎 stderr）提取用户可读的错误解读。"""
        try:
            return classify_error_blob(cls._raw_error_blob(exc, task_id=task_id))
        except Exception:
            return {'errorCode': 'UNKNOWN_ERROR'}

    def _failure_versions(self, engine):
        """Only inspect the already selected managed runtime. Never install on failure."""
        if engine not in (pdf2zh_next, pdf2zh) or (engine == pdf2zh_next and self._uses_winexe()):
            return {}
        runtime = getattr(getattr(self, "env_manager", None), "ensured_env", {}).get(engine)
        if not runtime:
            return {}
        try:
            python = resolve_environment_python(Path(runtime[2]))
            return read_versions(python, engine, timeout=3)
        except Exception:
            return {}

    def _exception_payload(self, exc, context=None, task_id=None):
        # The worker has unwound by now. Bind the same task to the diagnosis.
        with task_log_context(task_id):
            return self._diagnose_failure(exc, context, task_id)

    def _diagnose_failure(self, exc, context, task_id):
        prefix = f"{context} Error" if context else "Error"
        task_meta = (task_manager.get_task(task_id) or {}) if task_id else {}
        classified = self._classify_exc(exc, task_id=task_id)
        service = str(task_meta.get("service") or "").lower()
        code = classified.get("errorCode")
        if isinstance(exc, EngineSetupError):
            classified = failure_diagnosis(exc.code)
        elif isinstance(exc, HyError):
            classified = exc.diagnosis()
        elif isinstance(exc, LayoutProbeError):
            classified = failure_diagnosis(exc.code)
        elif isinstance(exc, AssetWarmupError):
            classified = self._asset_diagnosis(exc)
        elif isinstance(exc, (OutputIncompleteError, subprocess.CalledProcessError)):
            # Only after a failed process/output check. A recovered retry
            # must never invalidate a delivered PDF or hide a final error.
            evidence = task_meta.get("engineEvidence")
            if access_violation(task_meta.get("workerExitCode")) or (
                isinstance(exc, subprocess.CalledProcessError) and access_violation(exc.returncode)
            ):
                classified = failure_diagnosis("ENGINE_ACCESS_VIOLATION")
            elif code in ("UNKNOWN_ERROR", "ENGINE_SUBPROCESS_CRASHED", "ENGINE_STOP_TIMEOUT") and evidence:
                classified = failure_diagnosis(evidence)
            if service in FREE_SERVICES and classified.get("errorCode") == "API_RATE_LIMIT":
                classified = failure_diagnosis("FREE_RATE_LIMIT")
        info = self._derive_error_info(exc)
        info["message"] = sanitize_log_text(info["message"])
        payload = {"status": "error", "ok": False, "message": info["message"]}
        error_type = info.get("errorType")
        if error_type:
            payload["errorType"] = error_type
        exit_code = exc.returncode if isinstance(exc, subprocess.CalledProcessError) else task_meta.get("engineExitCode")
        if exit_code is not None:
            payload["exitCode"] = exit_code
        if task_meta.get("workerExitCode") is not None:
            payload["workerExitCode"] = task_meta["workerExitCode"]
        if task_id:
            payload["taskId"] = task_id
            payload["lastStage"] = sanitize_diagnostic_sample(task_meta.get("message") or "")[:240]
            payload["progress"] = task_meta.get("progress")
            if exit_code is not None or isinstance(exc, OutputIncompleteError):
                versions = self._failure_versions(task_meta.get("engine"))
                if versions:
                    payload["engineVersions"] = versions
        if isinstance(exc, OutputIncompleteError):
            payload["outputCheck"] = {
                k: [sanitize_diagnostic_sample(name) for name in names] if names is not None else None
                for k, names in exc.check.items()
            }
            if classified.get("errorCode") == "UNKNOWN_ERROR":
                classified = classify_error_message(
                    "ENGINE_EXIT_WITHOUT_OUTPUT" if exit_code == 0 else "OUTPUT_INCOMPLETE"
                )
        # An expected output check or a failed command has no useful Server
        # traceback. Keep the real child output and never serialize argv here.
        if isinstance(exc, (OutputIncompleteError, subprocess.CalledProcessError, AssetWarmupError)):
            if classified.get("errorCode") == "UNKNOWN_ERROR":
                logger.error("%s: %s", prefix, info["message"])
        else:
            logger.error("⚠️ %s: %s", prefix, exc, exc_info=(type(exc), exc, exc.__traceback__))
            if task_id:
                append_task_log(task_id, "".join(traceback.format_exception(type(exc), exc, exc.__traceback__)))
        if classified.get('errorCode') not in (None, '', 'UNKNOWN_ERROR'):
            payload['errorCode'] = classified['errorCode']
            payload['userMessage'] = classified['userMessage']
            payload['hint'] = classified['hint']
            if isinstance(exc, LayoutProbeError) and exc.report:
                payload["windowsRuntime"] = exc.report
            if isinstance(exc, HyError) and exc.reason == "MEMORY" and exc.memory is not None:
                ram = getattr(exc.memory, "physical", int(exc.memory))
                commit = getattr(exc.memory, "commit", None)
                payload["memoryMiB"] = {"ram": ram, "commit": commit}
                payload["userMessage"] += f" 可用内存 {ram} MiB。"
                if commit is not None:
                    payload["userMessage"] += f" 系统提交余量 {commit} MiB。"
            if payload['errorCode'] in ('ENGINE_EXIT_WITHOUT_OUTPUT', 'OUTPUT_INCOMPLETE'):
                missing = payload.get('outputCheck', {}).get('missing', [])
                if len(missing) == 1 and missing[0].lower().endswith(('.dual.pdf', '-dual.pdf')):
                    payload['userMessage'] = '本次需要的双语译文 PDF（Dual）缺失或为空。'
                elif len(missing) == 1 and missing[0].lower().endswith(('.mono.pdf', '-mono.pdf')):
                    payload['userMessage'] = '本次需要的单语译文 PDF（Mono）缺失或为空。'
            if payload["errorCode"] == "FREE_POOL_UNAVAILABLE":
                reason = str(task_meta.get("hybridReason") or "")
                if re.fullmatch(r"Bilibili=(?:HTTP-\d{3}|timeout|network|invalid) Bing=(?:HTTP-\d{3}|timeout|network|invalid)", reason):
                    payload["hybridReason"] = reason
                    payload["userMessage"] += " " + reason
            if payload["errorCode"].startswith(("FREE_", "API_", "NETWORK_")):
                label = FREE_SERVICES.get(service) or {
                    "opencode-go": "OpenCode Go", "deepseek": "DeepSeek", "openai": "OpenAI", "silicon": "SiliconFlow",
                    "siliconflow": "SiliconFlow", "aliyundashscope": "AliyunDashScope",
                    "qwen-mt": "Qwen-MT", "qwenmt": "Qwen-MT",
                }.get(service)
                if label in ("AliyunDashScope", "Qwen-MT") and payload["errorCode"] == "API_MODEL_NOT_FOUND":
                    # Only use a short Qwen model ID, never arbitrary saved text or URLs.
                    model = task_meta.get("modelName")
                    if isinstance(model, str) and re.fullmatch(r"qwen[0-9.-][a-z0-9.-]{0,58}", model):
                        label += f" ({model})"
                if label:
                    payload["serviceLabel"] = label
                    payload["userMessage"] = f"{label} · {payload['userMessage']}"
            summary = f"[{payload['errorCode']}] {payload['userMessage']} {payload['hint']}"
            if isinstance(exc, (OutputIncompleteError, AssetWarmupError, HyError, EngineSetupError)) or payload["errorCode"].startswith(("FREE_", "API_", "ASSET_", "PDF_", "NETWORK_")):
                payload["message"] = payload["userMessage"]
            logger.error("%s", summary)
            append_task_log(task_id, summary)
        elif task_id is not None or not isinstance(exc, ValueError):
            append_task_log(task_id, f"[失败] {info['message']}")
            active_log = active_log_file()
            log_dir = os.path.dirname(active_log) if active_log else os.path.join(root_path, 'logs')
            fp = record_unknown_error(
                self._raw_error_blob(exc, task_id=task_id),
                engine=str(task_meta.get('engine') or ''),
                service=str(task_meta.get('service') or ''),
                error_type=str(error_type or ''),
                exit_code=exit_code,
                log_dir=log_dir,
            )
            if fp and fp != '00000000':
                payload['errorFingerprint'] = fp
        return payload

    def _derive_error_info(self, exc):
        if isinstance(exc, subprocess.CalledProcessError):
            blob = self._raw_error_blob(exc)
        else:
            blob = ''.join(traceback.format_exception(type(exc), exc, exc.__traceback__))

        ve_msg = self._extract_value_error(blob)
        if ve_msg:
            return {
                'errorType': 'ValueError',
                'message': ve_msg,
            }

        if not isinstance(exc, subprocess.CalledProcessError) and str(exc).strip():
            return {
                'errorType': exc.__class__.__name__,
                'message': str(exc).strip(),
            }

        def _tail_readable(text):
            lines = [ln.rstrip() for ln in text.splitlines()]
            for ln in reversed(lines):
                if not ln:
                    continue
                if ln.lstrip().startswith(('Traceback', 'File ', 'subprocess.CalledProcessError:')):
                    continue
                return ln
            if isinstance(exc, subprocess.CalledProcessError):
                return f'Engine exit code {exc.returncode}'
            return str(exc).strip() or exc.__class__.__name__

        fallback_message = _tail_readable(blob) if blob else (str(exc).strip() or exc.__class__.__name__)
        return {
            'errorType': exc.__class__.__name__,
            'message': fallback_message,
        }

    @staticmethod
    def _extract_value_error(blob):
        if not blob:
            return None
        if not isinstance(blob, str):
            blob = str(blob)

        matches = list(_VALUE_ERROR_RE.finditer(blob))
        if not matches:
            return None

        match = matches[-1]
        msg = match.group('msg').strip()

        tail_lines = []
        for line in blob[match.end():].splitlines():
            if not line:
                break
            if line.startswith('Traceback') or _VALUE_ERROR_RE.match(line):
                break
            if line[:1] in (' ', '\t') or line.startswith('^'):
                tail_lines.append(line.strip())
            else:
                break

        if tail_lines:
            msg += ' ' + ' '.join(tail_lines)

        return msg or None

    # 裁剪 /crop
    def crop(self):
        task_id = str(uuid.uuid4())
        start_time = datetime.now()
        config = None
        handed_off = False
        try:
            input_path, config = self.process_request()
            infile_type = self.get_filetype(input_path)
            new_type = self.get_filetype_after_crop(input_path)
            if new_type == 'unknown':
                return jsonify({
                    'status': 'error',
                    'errorType': 'InvalidPDFOperation',
                    'message': f'当前 PDF 类型 {infile_type} 不能再次执行裁剪。请选择原文、mono 或 dual 文件。'
                }), 400

            task_info = self._build_task_info(
                task_id, input_path, config, config.engine, start_time, status='开始裁剪'
            )
            task_info['config']['outputTypes'] = [new_type]
            handed_off = True
            logger.info("🔍 开始裁剪文件: %s (%s -> %s)", input_path, infile_type, new_type)
            return self._start_accepted_job(
                task_id,
                task_info,
                lambda: self._execute_crop_job(
                    task_id, input_path, config, infile_type, new_type
                ),
                '/crop', config=config,
            )
        except Exception as e:
            task_manager.complete_task(task_id, 'failed', str(e), error=str(e))
            return self._handle_exception(e, context='/crop')
        finally:
            if not handed_off:
                self._cleanup_job_files(config)

    def _execute_crop_job(self, task_id, input_path, config, infile_type, new_type):
        source_path = input_path
        if infile_type == 'dual' and self.get_dual_mode(input_path, self._default_dual_mode(config)) == 'LR':
            # Crop means a crop result, not merely a layout conversion.
            # Normalize LR -> alternating-page TB internally, then continue
            # through the normal dual -> dual-cut operation.
            task_manager.report_stage('正在转换双语页面布局...', task_id=task_id, progress=20)
            _, source_path = self.cropper.pdf_dual_mode(input_path, 'LR', 'TB')

        task_manager.report_stage(f'正在裁剪页面 ({new_type})...', task_id=task_id, progress=55)
        new_path = self.get_filename_after_process(input_path, new_type, config.engine)
        self.cropper.crop_pdf(config, source_path, infile_type, new_path, new_type)
        print(f"🔍 [Zotero PDF2zh Server] 开始裁剪文件: {source_path}, {infile_type}, 裁剪类型: {new_type}, {new_path}")

        if not os.path.exists(new_path):
            raise RuntimeError(f'Crop failed: {new_path} not found')
        fileName = os.path.basename(new_path)
        return self._complete_job_files(
            task_id, [new_path], f'成功生成 {fileName}', config=config
        )

    def crop_compare(self):
        task_id = str(uuid.uuid4())
        start_time = datetime.now()
        config = None
        handed_off = False
        try:
            input_path, config = self.process_request()
            infile_type = self.get_filetype(input_path)
            engine = config.engine

            if infile_type == 'crop-compare':
                return jsonify({
                    'status': 'error',
                    'errorType': 'InvalidPDFOperation',
                    'message': '该 PDF 已经是“裁剪后双语对照”结果，无需再次执行 crop-compare。请选择原文或 dual 附件。'
                }), 409
            if infile_type not in {'origin', 'dual', 'dual-cut'}:
                return jsonify({
                    'status': 'error',
                    'errorType': 'InvalidPDFOperation',
                    'message': f'当前 PDF 类型 {infile_type} 不能执行 crop-compare。请选择原文、dual 或 dual-cut 文件。'
                }), 400

            task_info = self._build_task_info(
                task_id, input_path, config, engine, start_time, status='开始处理'
            )
            handed_off = True
            return self._start_accepted_job(
                task_id,
                task_info,
                lambda: self._execute_crop_compare_job(
                    task_id, input_path, config, engine, infile_type
                ),
                '/crop-compare', config=config,
            )
        except Exception as e:
            task_manager.complete_task(task_id, 'failed', str(e), error=str(e))
            return self._handle_exception(e, context='/crop-compare')
        finally:
            if not handed_off:
                self._cleanup_job_files(config)

    def _execute_crop_compare_job(self, task_id, input_path, config, engine, infile_type):
        if infile_type == 'origin':
            if engine == pdf2zh or engine != pdf2zh_next:
                config.engine = 'pdf2zh'
                fileList = self.translate_pdf(input_path, config, task_id)
                input_path = fileList[1]
                if not os.path.exists(input_path):
                    raise FileNotFoundError(f'Dual file not found: {input_path}')
            else:
                # crop-compare internally requires alternating-page TB dual.
                config.dual_mode = 'TB'
                config.no_dual = False
                config.no_mono = True
                fileList = self.translate_pdf_next(input_path, config, task_id)
                input_path = fileList[0]
                if not os.path.exists(input_path):
                    raise FileNotFoundError(f'Dual file not found: {input_path}')

        infile_type = self.get_filetype(input_path)
        if infile_type == 'dual-cut':
            task_manager.report_stage('正在拼接裁剪后的双语页面...', task_id=task_id, progress=85)
            new_path = self.get_filename_after_process(input_path, 'crop-compare', engine)
            self.cropper.merge_pdf(input_path, new_path)
        elif infile_type == 'dual':
            source_path = input_path
            if self.get_dual_mode(input_path, self._default_dual_mode(config)) == 'LR':
                task_manager.report_stage('正在转换双语页面布局...', task_id=task_id, progress=65)
                _, source_path = self.cropper.pdf_dual_mode(input_path, 'LR', 'TB')
            task_manager.report_stage('正在裁剪并拼接双语对照...', task_id=task_id, progress=85)
            new_path = self.get_filename_after_process(input_path, 'crop-compare', engine)
            self.cropper.crop_pdf(config, source_path, 'dual', new_path, 'crop-compare')
        else:
            raise ValueError(f'当前 PDF 类型 {infile_type} 不能执行 crop-compare。请选择原文、dual 或 dual-cut 文件。')

        if not os.path.exists(new_path):
            raise RuntimeError(f'Crop-compare failed: {new_path} not found')
        fileName = os.path.basename(new_path)
        size = os.path.getsize(new_path)
        logger.info("🐲 双语对照成功(裁剪后拼接), 生成文件: %s (%.2f MB)", fileName, size / 1024.0 / 1024.0)
        return self._complete_job_files(
            task_id, [new_path], f'成功生成 {fileName}', config=config
        )

    # /compare
    def compare(self):
        task_id = str(uuid.uuid4())
        start_time = datetime.now()
        config = None
        handed_off = False
        try:
            input_path, config = self.process_request()
            infile_type = self.get_filetype(input_path)
            engine = config.engine

            if infile_type == 'compare':
                return jsonify({
                    'status': 'error',
                    'errorType': 'InvalidPDFOperation',
                    'message': '该 PDF 已经是双语对照结果，无需再次执行 compare。请选择原文或 dual 附件。'
                }), 409
            if infile_type not in {'origin', 'dual'}:
                return jsonify({
                    'status': 'error',
                    'errorType': 'InvalidPDFOperation',
                    'message': f'当前 PDF 类型 {infile_type} 不能执行 compare。请选择原文或 dual 文件。'
                }), 400

            task_info = self._build_task_info(
                task_id, input_path, config, engine, start_time, status='开始处理'
            )
            handed_off = True
            return self._start_accepted_job(
                task_id,
                task_info,
                lambda: self._execute_compare_job(
                    task_id, input_path, config, engine, infile_type
                ),
                '/compare', config=config,
            )
        except Exception as e:
            task_manager.complete_task(task_id, 'failed', str(e), error=str(e))
            return self._handle_exception(e, context='/compare')
        finally:
            if not handed_off:
                self._cleanup_job_files(config)

    def _execute_compare_job(self, task_id, input_path, config, engine, infile_type):
        if infile_type == 'origin':
            if engine == pdf2zh or engine != pdf2zh_next:
                config.engine = 'pdf2zh'
                fileList = self.translate_pdf(input_path, config, task_id)
                input_path = fileList[1]
                if not os.path.exists(input_path):
                    raise FileNotFoundError(f'Dual file not found: {input_path}')
            else:
                config.dual_mode = 'LR'
                config.no_dual = False
                config.no_mono = True
                fileList = self.translate_pdf_next(input_path, config, task_id)
                dual_path = fileList[0]
                if not os.path.exists(dual_path):
                    raise FileNotFoundError(f'Dual file not found: {dual_path}')
                new_path = self.get_filename_after_process(input_path, 'compare', engine)
                if os.path.exists(new_path):
                    os.remove(new_path)
                os.rename(dual_path, new_path)
                fileName = os.path.basename(new_path)
                logger.info("🐲 双语对照成功, 生成文件: %s (%.2f MB)", fileName, os.path.getsize(new_path) / 1024.0 / 1024.0)
                return self._complete_job_files(
                    task_id, [new_path], f'成功生成 {fileName}', config=config
                )

        infile_type = self.get_filetype(input_path)
        if infile_type != 'dual':
            raise ValueError(f'当前 PDF 类型 {infile_type} 不能执行 compare。请选择原文或 dual 文件。')

        task_manager.report_stage('正在拼接左右双语对照...', task_id=task_id, progress=85)
        new_path = self._write_side_by_side(input_path, config, engine)

        if not os.path.exists(new_path):
            raise RuntimeError(f'Compare failed: {new_path} not found')
        fileName = os.path.basename(new_path)
        logger.info("🐲 双语对照成功, 生成文件: %s (%.2f MB)", fileName, os.path.getsize(new_path) / 1024.0 / 1024.0)
        return self._complete_job_files(
            task_id, [new_path], f'成功生成 {fileName}', config=config
        )

    # 产物后缀必须以完整分隔符(连字符/点)结尾才算; 长后缀在前防串扰。
    # 与插件端 classifyPDFFileName 规则保持一致。
    _PRODUCT_SUFFIXES = (
        ('-mono-cut.pdf', 'mono-cut'), ('.mono-cut.pdf', 'mono-cut'),
        ('-dual-cut.pdf', 'dual-cut'), ('.dual-cut.pdf', 'dual-cut'),
        ('-crop-compare.pdf', 'crop-compare'), ('.crop-compare.pdf', 'crop-compare'),
        ('-compare.pdf', 'compare'), ('.compare.pdf', 'compare'),
        ('-cut.pdf', 'origin-cut'), ('.cut.pdf', 'origin-cut'),
        ('-mono.pdf', 'mono'), ('.mono.pdf', 'mono'),
        ('-dual.pdf', 'dual'), ('.dual.pdf', 'dual'),
        ('.lr_dual.pdf', 'dual'), ('.tb_dual.pdf', 'dual'),
    )

    def get_filetype(self, path):
        name = os.path.basename(str(path)).lower()
        for suffix, filetype in self._PRODUCT_SUFFIXES:
            if name.endswith(suffix):
                return filetype
        return 'origin'

    @staticmethod
    def _default_dual_mode(config):
        # Native pdf2zh 1.x emits alternating pages. Its BabelDOC path emits the
        # side-by-side dual used by pdf2zh_next's LR mode. The next-engine
        # preference must not relabel either of those files.
        if config.engine == pdf2zh:
            return 'LR' if config.babeldoc else 'TB'
        return config.dual_mode

    @staticmethod
    def _requested_dual_layout(config):
        mode = str(getattr(config, 'dual_mode', 'LR') or 'LR').upper()
        return 'TB' if mode == 'TB' else 'LR'

    def _merge_trans_first(self, config):
        """Put the translated page on the left only when that is the saved order."""
        source_order = getattr(config, 'dual_source_trans_first', None)
        if source_order is None and getattr(config, 'engine', None) == pdf2zh and not getattr(config, 'babeldoc', False):
            source_order = False
        return source_order is None or bool(getattr(config, 'trans_first', False)) == source_order

    def _ensure_dual_layout(self, dual_path, config, target, native=None):
        """Return the dual PDF in ``target`` layout, stitching when necessary.

        pdf2zh 1.x emits alternating pages, so a left-right request is stitched
        from those pages. BabelDOC and pdf2zh_next can emit a side-by-side page;
        an alternating request is split from that page. Matching layouts are reused.
        """
        target = 'TB' if str(target).upper() == 'TB' else 'LR'
        source = self.get_dual_mode(dual_path, native or self._default_dual_mode(config))
        if source == target:
            return dual_path
        lr_path, tb_path = self.cropper.pdf_dual_mode(
            dual_path, source, target, trans_first=self._merge_trans_first(config),
        )
        return tb_path if target == 'TB' else lr_path

    def _write_side_by_side(self, dual_path, config, engine, layout=None):
        """Publish the left-right form under the compare filename."""
        layout = str(layout or self.get_dual_mode(
            dual_path, self._default_dual_mode(config),
        )).upper()
        source = dual_path if layout == 'LR' else self._ensure_dual_layout(
            dual_path, config, 'LR', layout,
        )
        compare_path = self.get_filename_after_process(dual_path, 'compare', engine)
        if os.path.abspath(source) != os.path.abspath(compare_path):
            if os.path.exists(compare_path):
                os.remove(compare_path)
            shutil.copyfile(source, compare_path)
        return compare_path

    def get_dual_mode(self, path, fallback='TB'):
        name = os.path.basename(str(path)).lower()
        if name.endswith('.lr_dual.pdf'):
            return 'LR'
        if name.endswith(('.tb_dual.pdf', '-dual.pdf')):
            return 'TB'
        mode = str(fallback or 'TB').upper()
        return mode if mode in {'LR', 'TB'} else 'TB'

    def _canonicalize_pdf2zh_next_dual(self, dual_path, mode):
        if not dual_path or not os.path.exists(dual_path):
            raise FileNotFoundError(f"Dual file not found: {dual_path}")
        mode = 'LR' if str(mode).upper() == 'LR' else 'TB'
        path = str(dual_path)
        if path.endswith('.LR_dual.pdf') or path.endswith('.TB_dual.pdf'):
            current = self.get_dual_mode(path)
            if current == mode:
                return path
            lr_path, tb_path = self.cropper.pdf_dual_mode(path, current, mode)
            return lr_path if mode == 'LR' else tb_path
        if path.endswith('.dual.pdf'):
            target = path[:-len('.dual.pdf')] + f'.{mode}_dual.pdf'
        else:
            target = path[:-4] + f'.{mode}_dual.pdf' if path.endswith('.pdf') else path + f'.{mode}_dual.pdf'
        if os.path.exists(target):
            os.remove(target)
        os.replace(path, target)
        return target

    def get_filetype_after_crop(self, path):
        filetype = self.get_filetype(path)
        logger.info("🔍 获取文件类型: %s from %s", filetype, path)
        if filetype == 'origin':
            return 'origin-cut'
        if filetype == 'mono':
            return 'mono-cut'
        if filetype == 'dual':
            return 'dual-cut'
        return 'unknown'

    def get_filetype_after_cropCompare(self, path):
        filetype = self.get_filetype(path)
        if filetype in {'origin', 'dual', 'dual-cut'}:
            return 'crop-compare'
        return 'unknown'

    def get_filetype_after_compare(self, path):
        filetype = self.get_filetype(path)
        if filetype in {'origin', 'dual'}:
            return 'compare'
        return 'unknown'

    def get_filename_after_process(self, inpath, outtype, engine):
        inpath = str(inpath)
        leaf = os.path.basename(inpath).lower()
        divider = '.' if engine == pdf2zh_next else '-'
        suffix = 'cut' if outtype == 'origin-cut' else outtype
        for ending, _ in self._PRODUCT_SUFFIXES:
            if leaf.endswith(ending):
                if ending not in ('.lr_dual.pdf', '.tb_dual.pdf'):
                    divider = ending[0]
                return inpath[:-len(ending)] + divider + suffix + '.pdf'
        return os.path.splitext(inpath)[0] + divider + suffix + '.pdf'

    @staticmethod
    def _require_output_files(paths, task_id=None, *, source=None, workspace=None):
        expected = [Path(p).name for p in paths]
        source = Path(source) if source else None
        missing = [Path(p).name for p in paths if not _usable_output(Path(p), source)]
        if not missing and paths:
            append_task_log(task_id, f"[输出检查] OK {expected!r}")
            return list(paths)

        # Never list unrelated PDFs from a shared output directory. None means
        # unknown, [] means the private directory was checked and was empty.
        observed = None
        if workspace is not None:
            try:
                observed = []
                for path in sorted(workspace.directory.iterdir()):
                    if path.suffix.lower() != ".pdf" or path.is_symlink() or not path.is_file():
                        continue
                    if source and source.exists() and path.samefile(source):
                        continue
                    observed.append(f"{path.name} ({path.stat().st_size} B)")
                    if len(observed) == 20:
                        break
            except OSError:
                observed = None
        failure = OutputIncompleteError(missing, expected, observed)
        if task_id:
            task = task_manager.get_task(task_id) or {}
            detail = sanitize_log_text(
                f"[输出检查] exitCode={task.get('engineExitCode')} stage={task.get('message')!r} "
                f"progress={task.get('progress')} expected={expected!r} observed={observed!r}"
            )
            append_task_log(task_id, detail)
            logger.warning("%s", detail)
        raise failure

    def translate_pdf(self, input_path, config, task_id=None):
        with config.runtime_config_file(config_path[pdf2zh]) as runtime_config:
            return self._translate_pdf(input_path, config, task_id, runtime_config)

    def _translate_pdf(self, input_path, config, task_id, runtime_config):
        job_output = getattr(config, 'output_dir', output_folder)
        # TODO: 如果翻译失败了, 自动执行跳过字体子集化, 并且显示生成的文件的大小
        if config.targetLang == 'zh-CN': # TOFIX, pdf2zh 1.x converter没有通过
            config.targetLang = 'zh'
        if config.sourceLang == 'zh-CN': # TOFIX, pdf2zh 1.x converter没有通过
            config.sourceLang = 'zh'
        cmd = [
            pdf2zh,
            input_path,
            '--t', str(config.thread_num),
            '--output', str(job_output),
            '--service', str(config.engine_service),
            '--lang-in', str(config.sourceLang),
            '--lang-out', str(config.targetLang),
            '--config', runtime_config,
        ]

        if config.engine_service == "bing":
            from utils.bing_edge import LEGACY_FLAG
            cmd.append(LEGACY_FLAG)
            if config.ignore_cache:
                cmd.append("--ignore-cache")
        if config.skip_last_pages and config.skip_last_pages > 0:
            end = len(PdfReader(input_path).pages) - config.skip_last_pages
            if end < 1:
                raise ValueError('跳过尾页后没有可翻译的页面，请减小 skip_last_pages。')
            cmd.extend(['-p', f'1-{end}'])
        if config.skip_font_subsets:
            cmd.append('--skip-subset-fonts')
        if config.babeldoc:
            print("🔍 [Zotero PDF2zh Server] 目前不推荐使用pdf2zh 1.x + babeldoc, 如有需要，请直接使用pdf2zh_next")
            cmd.append('--babeldoc')
        # A font-subset failure can be retried once; unrelated failures (API,
        # networking, environment) must NOT rerun paid translation requests.
        execute_legacy_pdf_with_font_fallback(
            cmd, execute_with_progress, task_id, self._args,
            self.env_manager if self._args.enable_venv else None,
        )
        fileName = os.path.splitext(os.path.basename(input_path))[0]
        if config.babeldoc:
            output_path_mono = os.path.join(job_output, f"{fileName}.{config.targetLang}.mono.pdf")
            output_path_dual = os.path.join(job_output, f"{fileName}.{config.targetLang}.dual.pdf")
        else:
            output_path_mono = os.path.join(job_output, f"{fileName}-mono.pdf")
            output_path_dual = os.path.join(job_output, f"{fileName}-dual.pdf")
        output_files = [output_path_mono, output_path_dual]
        for f in output_files: # 显示生成
            if not os.path.exists(f):
                print(f"⚠️ 未找到期望生成的文件: {f}")
                continue
            size = os.path.getsize(f)
            print(f"🐲 pdf2zh 翻译成功, 生成文件: {f}, 大小为: {size/1024.0/1024.0:.2f} MB")
        existing = self._require_output_files(
            output_files, task_id, source=input_path, workspace=getattr(config, "job_files", None),
        )
        if not config.babeldoc:
            # pdf2zh 1.9.x inserts each translated page after the original.
            config.dual_source_trans_first = False
        return existing

    def translate_pdf_next(self, input_path, config, task_id=None):
        # The standalone executable cannot load the cell-stable adapter.
        # An inferred mode falls back before the job config is written.
        if self._uses_winexe() and getattr(config, "table_mode_inferred", False):
            config.table_mode = None
            config.table_mode_inferred = False
            config.translate_table_text = True
        elif self._uses_winexe() and config.table_mode == "preserve":
            config.table_mode, config.translate_table_text = runnable_table_mode(
                config.table_mode,
                translate_table_text=config.translate_table_text,
                adapter_available=False,
            )
        with config.runtime_config_file(config_path[pdf2zh_next]) as runtime_config:
            with temporary_glossary(getattr(config, 'glossary_csv', None)) as glossary_path:
                return self._translate_pdf_next(input_path, config, task_id, glossary_path, runtime_config)

    def _uses_winexe(self):
        args = getattr(self, "_args", None)
        return getattr(args, 'enable_winexe', False) and os.path.exists(getattr(args, 'winexe_path', '') or '')

    def _supports_bing_edge(self):
        return not self._uses_winexe() and (
            getattr(getattr(self, "_args", None), "enable_venv", False)
            or os.environ.get("ZOTERO_PDF2ZH_DELEGATED_NEXT") != "1"
        )

    @staticmethod
    def _asset_diagnosis(exc):
        # Only use this warmup, not a previous task or translation attempt.
        reason = "ASSET_PREPARATION_FAILED"
        for line in str(exc).splitlines():
            if re.search(r"no space left on device|enospc|winerror 112", line, re.I):
                reason = "ASSET_DISK_FULL"
            elif re.search(r"PermissionError|Permission denied|WinError 5\b|Read-only file system", line, re.I):
                reason = "ASSET_PERMISSION_DENIED"
            elif "BabelDOC assets 资源准备超时" in line:
                reason = "ASSET_TIMEOUT"
            else:
                cause = classify_error_message(line)["errorCode"]
                if cause in ("PYMUPDF_IMPORT_FAILED", "BITSTRING_INCOMPATIBLE", "OPENAI_SDK_INCOMPLETE"):
                    reason = cause
                elif cause == "NETWORK_CONNECTION_FAILED" and reason == "ASSET_PREPARATION_FAILED":
                    reason = "ASSET_NETWORK_FAILED"
        if reason == "ASSET_PREPARATION_FAILED" and retryable_warmup(str(exc)):
            reason = "ASSET_NETWORK_FAILED"
        return failure_diagnosis(reason)

    def _next_status(self):
        snapshot = self.next_runtime.copy()
        phase = getattr(getattr(self, "asset_warmup", None), "phase", None)
        if phase in ("assets", "layout"):
            return {**self._next_versions(), "state": phase}
        return snapshot

    def _next_versions(self):
        return {key: self.next_runtime[key] for key in ("pdf2zhNext", "babeldoc", "pymupdf")
                if key in self.next_runtime}

    def _prepare_next_assets(self, task_id=None):
        if not self._args.enable_venv or self._uses_winexe():
            return
        self.asset_warmup.check_cancelled(task_id)
        try:
            python, env = self.env_manager.get_python_and_env(pdf2zh_next)
            self._check_next_runtime(python, env)
        except TaskCancelledError:
            raise
        except Exception as exc:
            diagnosis = failure_diagnosis(exc.code) if isinstance(exc, EngineSetupError) else {}
            self.next_runtime = {**self._next_versions(), "state": "environment-error", **diagnosis}
            raise
        try:
            self.asset_warmup.prepare(python, env, task_id=task_id)
        except LayoutProbeError as exc:
            self.next_runtime = {**self._next_versions(), "state": "layout-error", **failure_diagnosis(exc.code), "windowsRuntime": exc.report}
            raise
        except AssetWarmupError as exc:
            self.next_runtime = {**self._next_versions(), "state": "warmup-error", **self._asset_diagnosis(exc)}
            raise
        if self.next_runtime.get("state") != "ready":
            self.next_runtime = {**self._next_versions(), "state": "ready"}
            runtime = getattr(self.asset_warmup, "windows_runtime", None)
            if isinstance(runtime, dict) and runtime:
                self.next_runtime["windowsRuntime"] = runtime
            logger.info(console_text("翻译环境自检通过，BabelDOC 资源和版面模型已就绪。", "Engine checks passed. BabelDOC assets are ready."))

    def _check_next_runtime(self, python, env):
        # Keep /health cheap. Startup and the first request can race.
        with self._runtime_probe_lock:
            if self._checked_python == python and self.next_runtime.get("state") != "environment-error":
                return
            logger.info("pdf2zh_next | managed Python=%s", python)
            versions = read_versions(python, pdf2zh_next)
            # Normal managed installs have already run this check in VirtualEnvManager.
            if self._args.skip_install:
                ok, reason = managed_runtime_health(pdf2zh_next, python)
                if not ok:
                    raise RuntimeError(reason)
            self.next_runtime = {
                "state": "checking", "pdf2zhNext": versions.get("pdf2zh-next"),
                "babeldoc": versions.get("BabelDOC"), "pymupdf": versions.get("PyMuPDF"),
            }
            probe = subprocess.run(
                [str(python), "-I", "-B", "-X", "utf8", "-c", "import pdf2zh_next"],
                cwd=root_path, env=env, capture_output=True, timeout=90,
            )
            if probe.returncode:
                detail = probe.stderr.decode("utf-8", "replace").strip()
                raise RuntimeError("pdf2zh_next: " + sanitize_log_text(detail or str(probe.returncode)))
            self._checked_python = python
            logger.info(console_text("翻译环境自检 | %s | PyMuPDF、OpenAI SDK 导入正常",
                                     "Engine checks | %s | PyMuPDF and OpenAI SDK imported"), format_versions(versions))

    def _warmup_default_engine(self):
        managed = getattr(getattr(self, "_args", None), "enable_venv", True)
        logger.info("Server Python=%s | enable_venv=%s", sys.executable, managed)
        if self._uses_winexe():
            logger.info("Windows EXE=%s", self._args.winexe_path)
            return
        if not managed and os.environ.get("ZOTERO_PDF2ZH_DELEGATED_NEXT") == "1":
            logger.info("pdf2zh_next | Docker (delegated)")
            return
        try:
            if not managed:
                external_next_python()
                return
            self._prepare_next_assets()
        except EngineSetupError as exc:
            logger.warning("pdf2zh_next | %s", exc)
        except TaskCancelledError:
            pass
        except AssetWarmupError as exc:
            logger.warning("%s", str(exc).rstrip().rsplit("\n", 1)[-1])
        except Exception as exc:
            logger.warning(console_text(
                "翻译环境初始化失败，Server 仍可使用；下次翻译将重新检查: %s",
                "Engine setup failed. The Server will check again on the next translation. Details: %s",
            ), exc)

    def _run_winexe(self, cmd, cwd, env, task_id, attach_console):
        """Stream both console modes through the same cancellable child lifecycle."""
        task_manager.check_cancelled(task_id)
        logger.info("[winexe] mode=%s cwd=%s cmd=%s",
                    "attach-console" if attach_console else "silent", cwd, redact_command(cmd))
        execute_with_pipes(
            cmd, env, task_id, cwd=cwd, echo=attach_console,
            creationflags=0 if attach_console else CREATE_NO_WINDOW,
        )

    def _run_local_hymt(self, config, task_id, glossary_path, runtime_config, cmd, args, manager, child_env):
        """Retry layout at most once, only after releasing the old model and engine."""
        memory_sample = None
        for attempt in range(2):
            task_manager.check_cancelled(task_id)
            with self.hymt.session(task_id, glossary_path, workers=1 if attempt else config.hy_workers,
                                   qps=config.qps, automatic=config.hy_auto and not attempt) as local_env:
                actual = int(local_env.get("ZOTERO_HY_WORKERS", config.hy_workers))
                if actual != config.hy_workers:
                    import toml
                    settings = toml.load(str(runtime_config))
                    settings["translation"]["pool_max_workers"] = actual
                    with open(runtime_config, "w", encoding="utf-8") as stream:
                        toml.dump(settings, stream)
                    if task_id:
                        summary = (task_manager.get_task(task_id) or {}).get("config") or {}
                        task_manager.update_task(task_id, {"config": dict(summary, poolSize=actual, threadNum=actual)})
                pressure = Path(local_env.get("ZOTERO_HY_PRESSURE", local_env["ZOTERO_HY_FAILURE"] + ".memory"))
                failure = Path(local_env["ZOTERO_HY_FAILURE"])
                stopped = Path(local_env.get("ZOTERO_HY_STOPPED", failure.with_name("stopped")))
                try:
                    execute_with_progress(cmd, task_id, args, manager, {**child_env, **local_env})
                except subprocess.CalledProcessError as exc:
                    if pressure.exists():
                        memory_sample, retry = self.hymt.memory_stop()
                        # Retry only a stopped local engine before its first
                        # admission. Never replay an existing translation.
                        if not attempt and retry and not pressure.with_name("translated").exists():
                            task_manager.check_cancelled(task_id)
                            message = console_text("混元在首次推理前内存不足，释放模型后将单路重试一次",
                                                   "Low memory before first inference, retrying once with one slot")
                            logger.warning("Hy-MT3 · %s", message)
                            task_manager.report_stage(message, task_id=task_id)
                            continue
                        raise HyError("MEMORY", "during PDF processing", memory=memory_sample) from exc
                    if failure.exists() or stopped.exists():
                        raise HyError("INFERENCE") from exc
                    raise
                low_memory = pressure.exists()
                if low_memory:
                    memory_sample, _ = self.hymt.memory_stop()
                local_failed = failure.exists() or stopped.exists() or low_memory
                return local_failed, low_memory, memory_sample

    def _translate_pdf_next(self, input_path, config, task_id, glossary_path, runtime_config):
        if config.service == HYMT:
            from utils.hymt_translator import LANGUAGES
            if not self._supports_bing_edge() or not runner_asset():
                raise HyError("START", "Requires a supported local Python engine")
            if config.targetLang.lower().replace("_", "-") not in LANGUAGES:
                raise HyError("LANGUAGE", config.targetLang)
        self._prepare_next_assets(task_id)
        args = self._args
        uses_exe = self._uses_winexe()
        job_output = getattr(config, 'output_dir', output_folder)
        validate_table_runtime(
            config.table_mode, engine=pdf2zh_next,
            winexe=uses_exe,
        )

        cmd = [
            pdf2zh_next,
            input_path,
            '--' + config.engine_service,
            '--qps', str(config.qps),
            '--output', str(job_output),
            '--lang-in', str(config.sourceLang),
            '--lang-out', str(config.targetLang),
            '--config-file', runtime_config,
        ]
        from utils.chat_providers import BASE, FLAG as CHAT_FLAG
        if config.service in BASE and config.engine_service == "openai":
            if not self._supports_bing_edge():
                raise ValueError("Use a local pdf2zh_next Python engine for " + config.service)
            cmd.extend([CHAT_FLAG, config.chat_provider])
        if config.service in ("bing", "bing-edge") and config.engine_service == "bing":
            if not self._supports_bing_edge():
                raise ValueError("Bing (Edge) requires the local pdf2zh_next Python engine.")
            from utils.bing_edge import FLAG as EDGE_FLAG
            cmd.append(EDGE_FLAG)
        from utils.free_routes import ROUTES, HYBRID
        if ROUTES.get(config.service) == '--' + config.engine_service:
            if self._supports_bing_edge():
                cmd.extend([CHAT_FLAG, config.service])
            elif config.service == HYBRID:
                raise ValueError("Hybrid Free requires the local pdf2zh_next Python engine.")
            if config.service == HYBRID:
                glossary_path = None
        if glossary_path and config.service != HYMT:
            cmd.extend(['--glossaries', glossary_path])
        # pdf2zh-next reads known PDF2ZH_ variables and ignores unknown ones.
        # Keep the preference local to this job, including the standalone EXE.
        watermark_env = {
            'PDF2ZH_WATERMARK_OUTPUT_MODE': 'no_watermark' if config.no_watermark else 'watermarked',
        }
        if config.skip_last_pages and config.skip_last_pages > 0:
            end = len(PdfReader(input_path).pages) - config.skip_last_pages
            if end < 1:
                raise ValueError('跳过尾页后没有可翻译的页面，请减小 skip_last_pages。')
            cmd.extend(['--pages', f'{1}-{end}'])
        if config.no_dual:
            cmd.append('--no-dual')
        if config.no_mono:
            cmd.append('--no-mono')
        if config.trans_first:
            cmd.append('--dual-translate-first')
        if config.skip_clean:
            cmd.append('--skip-clean')
        if config.disable_rich_text_translate:
            cmd.append('--disable-rich-text-translate')
        if config.enhance_compatibility:
            cmd.append('--enhance-compatibility')
        if config.save_auto_extracted_glossary:
            cmd.append('--save-auto-extracted-glossary')
        if config.disable_glossary:
            cmd.append('--no-auto-extract-glossary')
        if config.dual_mode == 'TB': # TB or LR, LR是defualt的
            cmd.append('--use-alternating-pages-dual')
        if config.translate_table_text:
            cmd.append('--translate-table-text')
        if config.table_mode is not None:
            cmd.extend(['--zotero-table-mode', config.table_mode])
        if config.math_compatibility:
            if uses_exe:
                print('⚠️ 数学兼容模式需要 Python 引擎；Windows 独立 EXE 本次使用原生翻译。')
            else:
                cmd.append('--zotero-math-compat')
        if config.skip_references:
            if uses_exe:
                print('⚠️ 参考文献跳过需要 Python 引擎；Windows 独立 EXE 本次使用原生翻译。')
            else:
                cmd.append('--zotero-reference-skip')
        if config.ignore_cache:
            # 跳过翻译缓存: 每次都真实请求翻译服务(用户显式选择, 默认关闭)。
            cmd.append('--ignore-cache')
        if config.ocr:
            cmd.append('--ocr-workaround')
        elif config.auto_ocr:
            cmd.append('--auto-enable-ocr-workaround')
        elif config.skip_scanned_detection:
            cmd.append('--skip-scanned-detection')
        if config.font_family and config.font_family in ['serif', 'sans-serif', 'script']:
            cmd.extend(['--primary-font-family', config.font_family])
        if config.pool_size and config.pool_size > 1:
            cmd.extend(['--pool-max-worker', str(config.pool_size)])

        low_memory = local_failed = False
        effects = {key: {"status": "ocr"} for key in getattr(config, 'ocr_fallbacks', ())}
        if uses_exe:
            if config.skip_references:
                effects["references"] = {"status": "native"}
            if config.math_compatibility:
                effects["math"] = {"status": "native"}
            cmd = [f"{args.winexe_path}"] + cmd[1:]  # Windows可执行文件
            # 将所有是路径的字段, 改为os.path.normpath
            cmd = [os.path.normpath(arg) if os.path.isfile(arg) or os.path.isdir(arg) else arg for arg in cmd]
            # 设置工作目录为 exe 所在目录，确保相对路径解析正确
            exe_dir = os.path.dirname(args.winexe_path)

            self._run_winexe(
                cmd, exe_dir, {**os.environ, **watermark_env}, task_id, args.winexe_attach_console,
            )
        else:
            manager = self.env_manager if args.enable_venv else None
            with job_report(config, effects) as report_env:
                child_env = {**watermark_env, **report_env}
                if config.service == HYBRID and config.engine_service == "bing":
                    with ExitStack() as pool:
                        marker = Path(pool.enter_context(tempfile.TemporaryDirectory())) / "unresolved"
                        child_env.update(ZOTERO_POOL_GLM=config.pool_key, ZOTERO_POOL_HY="0",
                                         ZOTERO_POOL_MISS=str(marker))
                        if config.pool_local:
                            from utils.hymt_translator import LANGUAGES
                            try:
                                if config.targetLang.lower().replace("_", "-") not in LANGUAGES:
                                    raise HyError("LANGUAGE")
                                local_env = pool.enter_context(self.hymt.session(task_id, optional=True, workers=config.hy_workers,
                                                                         qps=config.hy_qps, automatic=config.hy_auto))
                            except (HyError, OSError) as exc:
                                logger.warning("Hybrid Free: Hy-MT3 unavailable: %s", exc)
                                config.warnings.append("Hybrid Free · Hy-MT3 unavailable")
                            else:
                                child_env.update(local_env, ZOTERO_POOL_HY="1",
                                                 ZOTERO_POOL_HY_QPS=str(config.hy_qps),
                                                 ZOTERO_POOL_HY_WORKERS=local_env.get("ZOTERO_HY_WORKERS", str(config.hy_workers)))
                        execute_with_progress(cmd, task_id, args, manager, child_env)
                        if marker.exists():
                            warning = "Hybrid Free 有部分请求未取得有效译文，请检查文件中是否有段落保留原文。"
                            logger.warning("%s", warning)
                            config.warnings.append(warning)
                        if task_id and config.warnings:
                            current = (task_manager.get_task(task_id) or {}).get("warnings") or []
                            task_manager.update_task(task_id, {"warnings": list(dict.fromkeys([*current, *config.warnings]))})
                elif config.service == HYMT:
                    local_failed, low_memory, memory_sample = self._run_local_hymt(
                        config, task_id, glossary_path, runtime_config, cmd, args, manager, child_env)
                else:
                    execute_with_progress(cmd, task_id, args, manager, child_env)
        if effects and task_id:
            task_manager.update_task(task_id, {"effects": effects})

        workspace = getattr(config, "job_files", None)
        folder = Path(job_output)
        private = workspace is not None and workspace.directory == folder
        markers = ('.no_watermark', '') if config.no_watermark else ('', '.no_watermark')
        output_paths = [
            str(_next_output_path(folder, Path(input_path), markers, config.targetLang, kind, private))
            for kind, disabled in [('mono', config.no_mono), ('dual', config.no_dual)] if not disabled
        ]
        try:
            existing = self._require_output_files(
                output_paths, task_id, source=input_path, workspace=workspace,
            )
        except OutputIncompleteError as exc:
            if low_memory:
                raise HyError("MEMORY", "during PDF processing", memory=memory_sample) from exc
            if local_failed:
                raise HyError("INFERENCE") from exc
            raise
        if local_failed:
            warning = "[HYMT_PARTIAL] " + console_text("混元本地翻译出现异常，已保留 PDF，请检查是否有未译段落。",
                                   "Hy-MT3 returned a PDF after inference errors. Check for untranslated passages.")
            if low_memory:
                warning = "[HYMT_MEMORY] " + console_text("可用内存不足，混元已停止。已保留 PDF，请检查是否有未译段落。",
                                                          "Low RAM stopped Hy-MT3. PDF kept, check for untranslated passages.")
            logger.warning("%s", warning)
            if task_id:
                task_manager.update_task(task_id, {"warnings": [*config.warnings, warning]})

        for f in existing:
            size = os.path.getsize(f)
            print(f"🐲 pdf2zh_next 翻译成功, 生成文件: {f}, 大小为: {size/1024.0/1024.0:.2f} MB")

        # BabelDOC has already arranged the dual pages. Enhance Compatibility
        # forces translated-first in the engine, independently of the UI flag.
        config.dual_source_trans_first = config.trans_first or config.enhance_compatibility
        return existing

    def run(self, host, port, debug=False):
        print(console_text(f"🌐 Server将启动在: http://{host}:{port}", f"🌐 Server address: http://{host}:{port}"))
        print(console_text(f"📊 翻译进度监控页面: http://localhost:{port}/", f"📊 Translation monitor: http://localhost:{port}/"))
        print(console_text(f"💡 健康检查端点: http://localhost:{port}/health", f"💡 Health check: http://localhost:{port}/health"))
        logger.info(console_text(
            "🚀 Zotero PDF2zh Server %s 监听 http://%s:%s",
            "🚀 Zotero PDF2zh Server %s listening on http://%s:%s",
        ), __version__, host, port)

        def announce_ready():
            deadline = time.time() + 15
            probe_host = "127.0.0.1" if host in {"0.0.0.0", "::"} else host
            while time.time() < deadline:
                try:
                    with socket.create_connection((probe_host, port), timeout=0.2):
                        # Flask 先打印 Running on，再进入服务循环。稍等一下，
                        # 让这行出现在它下面。
                        time.sleep(0.2)
                        if _trial_start and (Path(root_path) / PENDING).exists():
                            continue
                        print(console_text(
                            "\n✅ Server 已连接。翻译环境将单独检查，请保持此窗口打开。\n",
                            "\n✅ Server listening. Engine readiness is checked separately. Keep this window open.\n",
                        ))
                        self._warmup_default_engine()
                        return
                except OSError:
                    time.sleep(0.05)

        close_omni = None
        self.app.config["OMNI_STATUS"] = "local-only" if host != "127.0.0.1" else "disabled"
        if host == "127.0.0.1" and not debug:
            try:
                from update_server import prepare_legacy_omni
                prepare_legacy_omni(Path(__file__).resolve().parent)
                from omni_local import attach
                self.app.config["OMNI_UPGRADE_TRIAL"] = _trial_start
                self.app.config["OMNI_HYMT"] = self.hymt
                if self._args.enable_venv:
                    self.app.config["OMNI_NEXT_RUNTIME"] = lambda: self.env_manager.get_python_and_env(pdf2zh_next)
                close_omni = attach(self.app, port)
                self.app.config["OMNI_STATUS"] = "ready"
                logger.info("OmniPaper · http://127.0.0.1:%s/paper", port)
            except Exception:
                self.app.config["OMNI_STATUS"] = "failed"
                logger.exception("OmniPaper unavailable. Other translation engines remain available.")
        write_port_discovery(port, host=host, version=__version__)
        threading.Thread(target=announce_ready, daemon=True).start()
        try:
            self.app.run(
                host=host,
                port=port,
                debug=debug,
                threaded=True,
                request_handler=_QuietAccessHandler,
            )
        finally:
            logger.info(console_text(
                "🛑 Zotero PDF2zh Server 正在关闭，清理运行时资源...",
                "🛑 Shutting down Zotero PDF2zh Server and releasing resources…",
            ))
            if close_omni:
                close_omni()
            clear_port_discovery()
            self.hymt.close()
            self.asset_warmup.close()
            self.wenyi.close()

def prepare_path():
    os.makedirs(output_folder, exist_ok=True)
    # Never overwrite an existing user config with the .example template.
    # Migration only adds missing defaults; user/custom values always win.
    prepare_config_files(config_path)

# ================================================================================
# ######################### 主程序入口 ############################
# ================================================================================

def str2bool(v):
    if isinstance(v, bool):
        return v
    if v.lower() in ('yes', 'true', 't', '1', 'y'):
        return True
    elif v.lower() in ('no', 'false', 'f', '0', 'n'):
        return False
    else:
        raise argparse.ArgumentTypeError('Boolean value expected.')

def _find_bundled_engine():
    """Locate ``pdf2zh.exe`` next to (or above) the embedded server package."""
    candidates = [
        os.environ.get('ZOTERO_PDF2ZH_WINEXE_DIR'),
        os.path.dirname(os.path.abspath(sys.argv[0])) if sys.argv else None,
        os.getcwd(),
        root_path,
    ]
    seen = set()
    for candidate in candidates:
        if not candidate:
            continue
        path = Path(candidate).resolve()
        for parent in (path, *path.parents):
            if parent in seen:
                continue
            seen.add(parent)
            engine = parent / 'pdf2zh.exe'
            if engine.is_file():
                return str(engine)
    return None


def _apply_embedded_defaults(parser, args):
    """WinEXE bundles ship their own engine/dependencies, so never bootstrap again."""
    embedded = bool(
        getattr(args, 'embedded', False)
        or getattr(args, 'gui', False)
        or os.environ.get('ZOTERO_PDF2ZH_EMBEDDED') == '1'
    )
    args.embedded = embedded
    if not getattr(args, 'check_update', True):
        args.update_mode = 'off'
    if embedded:
        # The PyStand runtime already contains Flask, pdf2zh_next, BabelDOC and
        # assets.  Creating a uv/conda environment or replacing sources would
        # either duplicate hundreds of MB or overwrite the installed package.
        args.enable_venv = False
        args.update_mode = 'off'
        args.check_update = False
        if not os.path.exists(getattr(args, 'winexe_path', '')):
            engine = _find_bundled_engine()
            if engine:
                args.enable_winexe = True
                args.winexe_path = engine
    return args


def _run_server(argv=None):
    parser = argparse.ArgumentParser()
    parser.add_argument('--host', type=str, default='127.0.0.1', help='Server bind host; use 0.0.0.0 only when remote access is intentionally required')
    parser.add_argument('--reuse-running', action='store_true', help='本机启动器：相同端口已有 PDF2zh 时直接复用')
    parser.add_argument('--port', type=int, help='Port to run the server on')

    parser.add_argument('--enable_venv', type=str2bool, default=enable_venv, help='脚本自动开启虚拟环境')
    parser.add_argument('--env_tool', choices=['auto', 'uv', 'conda'], default=default_env_tool, help='环境管理工具；auto 会沿用已有 uv/conda，新环境优先 uv')
    parser.add_argument('--update-mode', choices=['notify', 'prompt', 'off'], default='prompt', help='更新策略：notify 仅通知；prompt 询问；off 不检查。无交互终端不询问')
    parser.add_argument('--check_update', type=str2bool, default=True, help='启动时检查更新')
    parser.add_argument('--update_source', type=str, default='gitee', help='优先更新源 gitee 或 github；失败时自动尝试另一个源')
    parser.add_argument('--debug', type=str2bool, default=False, help='Enable debug mode')
    parser.add_argument('--enable_winexe', type=str2bool, default=False, help='使用pdf2zh_next Windows可执行文件运行脚本, 仅限Windows系统')
    parser.add_argument('--enable_mirror', type=str2bool, default=True, help='启用下载镜像加速, 仅限中国大陆用户')
    parser.add_argument('--mirror_source', type=str, default='https://mirrors.ustc.edu.cn/pypi/simple', help='自定义您的PyPI镜像源, 仅限中国大陆用户')
    parser.add_argument('--winexe_path', type=str, default='./pdf2zh-v2.6.3-BabelDOC-v0.5.7-win64/pdf2zh/pdf2zh.exe', help='Windows可执行文件的路径')
    parser.add_argument('--winexe_attach_console', type=str2bool, default=True, help='Winexe模式是否尝试附着父控制台显示实时日志 (默认True)')
    parser.add_argument('--skip_install', type=str2bool, default=False, help='跳过虚拟环境中的安装')
    parser.add_argument('--wenyi-python', default=None, help='Python with wenyi-cli installed; bypass the dedicated environment and use an external bridge')
    parser.add_argument('--wenyi-data-dir', default=None, help='Persistent plugin Wenyi data root (or ZOTERO_WENYI_DATA_DIR)')
    parser.add_argument('--wenyi-cache-dir', default=None, help='Managed bridge asset cache (default: <Wenyi data root>/cache; or ZOTERO_WENYI_CACHE_DIR)')
    parser.add_argument('--wenyi-bridge-url', default=None, help='Use an external bridge instead of starting one in the Wenyi environment')
    parser.add_argument('--wenyi-timeout', type=float, default=10800, help='Wenyi process timeout in seconds')
    parser.add_argument('--max_concurrent_jobs', type=int, default=None, help='最大并发执行翻译任务数（默认读取 config/server_prefs.json 或 1，也可在网页端随时切换）')
    parser.add_argument('--log-level', type=str.upper, choices=['DEBUG', 'INFO', 'WARNING', 'ERROR'], default='INFO', help='日志级别 (默认 INFO；排查问题时可设为 DEBUG)')
    parser.add_argument('--log-file', default=None, help='额外的结构化日志路径。不填时，终端输出仍写入 logs/server.log')
    parser.add_argument('--gui', action='store_true', help='WinEXE/PyStand 无参数启动标记')
    parser.add_argument('--embedded', action='store_true', help='在 pdf2zh WinEXE/PyStand 内置环境中运行（不创建翻译环境、不更新源码）')
    parser.add_argument('--update-current', action='store_true', help='Check and update this Server installation')
    parser.add_argument('--upgrade-from-package', nargs='?', const='', metavar='OLD_SERVER')
    args = _apply_embedded_defaults(parser, parser.parse_args(argv))
    if args.upgrade_from_package == '':
        args.update_current = True  # Previous launcher invoked this flag without a path.
    elif args.upgrade_from_package is not None:
        from update_server import main as upgrade
        sys.exit(upgrade(args.upgrade_from_package))
    from update_server import offer_running_upgrade, restore_launcher_permissions, wait_for_server
    try:
        restore_launcher_permissions(root_path)
    except OSError as exc:
        logger.warning("Launcher permissions: %s", exc)
    if args.max_concurrent_jobs is None:
        saved_jobs = load_server_prefs(config_folder).get('max_concurrent_jobs')
        args.max_concurrent_jobs = clamp_max_concurrent_jobs(saved_jobs if saved_jobs is not None else 1)
    else:
        args.max_concurrent_jobs = clamp_max_concurrent_jobs(args.max_concurrent_jobs)
    task_manager.configure_concurrency(args.max_concurrent_jobs)
    explicit_port = args.port is not None
    # 结构化日志打到终端，由下面的 log tee 写入 server.log。
    # 只有用户显式传入 --log-file 时才另开一个文件，避免两个进程同时轮转同一个 server.log。
    structured_log_path = setup_logging(
        log_dir=os.path.join(root_path, 'logs'),
        level=args.log_level,
        log_file=args.log_file,
        enable_file=bool(args.log_file),
    )
    if args.port is None:
        args.port = PORT
        port_file = Path(root_path) / 'launcher-port.txt'
        if args.reuse_running and port_file.is_file():
            try:
                args.port = int(port_file.read_text(encoding='utf-8-sig').strip())
                if not 1 <= args.port <= 65535:
                    raise ValueError
                explicit_port = True
            except (OSError, ValueError):
                parser.error(console_text(
                    '请检查 launcher-port.txt 是否可读，并在其中填写一个 1 到 65535 的端口号。',
                    "Make sure launcher-port.txt is readable and contains a port number between 1 and 65535.",
                ))
    # 1.5 旁路镜像 stdout/stderr 写入按大小轮转的 logs/server.log（零改动保留终端原有观感）
    log_file_path = install_log_tee(os.path.join(root_path, 'logs'))

    # 2. 日志位置。项目入口、群号和提问方式由后面的「交流 / 项目通知」统一打印。
    if log_file_path:
        print(console_text(f"\n📝 运行日志自动保存至: {log_file_path}\n", f"\n📝 Server log: {log_file_path}\n"))

    # 3. 打印启动参数
    logger.info(console_text("🚀 启动参数: %s", "🚀 Server options: %s"), args)
    logger.info(console_text("🏠 当前版本: %s | 路径: %s", "🏠 Version: %s | Path: %s"), __version__, root_path)
    if log_file_path:
        logger.info(console_text("📝 日志文件: %s (level=%s)", "📝 Log file: %s (level=%s)"), log_file_path, args.log_level)
    if structured_log_path:
        logger.info(console_text("📝 结构化日志: %s", "📝 Structured log: %s"), structured_log_path)

    # 4. 环境检查（端口、目录权限、Python版本、虚拟环境）
    print(console_text("🔍 开始环境检查...", "🔍 Checking the environment…"))
    all_checks_passed = True

    # 4.1 端口检查（默认 8890 被其他程序占用时自动切换到空闲端口，并同步给 Zotero 插件）
    print(console_text("\n--- 网络端口检查 ---", "\n--- Network port ---"))
    port = args.port
    print(console_text(f"🔍 检查端口 {port} 是否可用...", f"🔍 Checking port {port}…"))
    observed_outputs = {}
    port_action, resolved_port, existing_version = resolve_server_port(
        port,
        explicit_port=explicit_port,
        reuse_running=bool(args.reuse_running),
        host=args.host,
        probe_fn=lambda port: local_server_version(port, observed_outputs),
    )
    if args.reuse_running and not explicit_port and port_action != 'reuse':
        from update_server import discovered_installation
        discovered = discovered_installation(lambda p: local_server_version(p, observed_outputs))
        if discovered:
            resolved_port, existing_version = discovered
            port_action = "reuse"

    # Both launchers in a newly extracted package can migrate a running older
    # installation. Only the explicit, verified local migration may cross folders.
    if port_action == 'reuse' and existing_version != __version__:
        try:
            upgraded = offer_running_upgrade(root_path, observed_outputs.get(resolved_port),
                                              existing_version, __version__, resolved_port)
        except (OSError, RuntimeError, ValueError) as exc:
            sys.exit(console_text(f"未完成原地更新：{exc}", f"In-place update did not finish: {exc}"))
        if upgraded is not None:
            sys.exit(wait_for_server(upgraded, __version__))
        print(console_text(
            f"本次没有更新。检测到运行中的 Server {existing_version}，当前文件夹版本为 {__version__}。",
            f"No update applied. Running Server: {existing_version}. This folder: {__version__}.",
        ))
        sys.exit(0)

    if args.update_current:
        if (port_action == 'reuse' and observed_outputs.get(resolved_port)
                and Path(observed_outputs[resolved_port]).resolve() != Path(output_folder).resolve()):
            sys.exit(console_text("另一份 PDF2zh 正在运行。请在平时启动的文件夹里点击更新。本次没有修改文件。",
                                  "Another PDF2zh installation is running. Click Update in the folder you normally use. No files changed."))
        from update_server import update_current
        if port_action == 'conflict':
            sys.exit(console_text(f"端口 {port} 被占用，未更新。请先释放该端口。", f"Port {port} is busy. No update was made."))
        try:
            sys.exit(update_current(root_path, __version__, args.update_source, resolved_port, port_action == 'reuse'))
        except (Exception, KeyboardInterrupt) as exc:
            sys.exit(console_text(f"更新未完成，请重新启动 Server。原因：{exc}", f"Update not completed. Restart the Server. Details: {exc}"))
    if port_action == 'reuse':
        print(console_text(
            f"✅ PDF2zh Server {existing_version} 已在 http://127.0.0.1:{resolved_port} 运行。",
            f"✅ PDF2zh Server {existing_version} is already running at http://127.0.0.1:{resolved_port}.",
        ))
        if (observed_outputs.get(resolved_port)
              and os.path.normcase(os.path.normpath(observed_outputs[resolved_port]))
              != os.path.normcase(os.path.normpath(output_folder))):
            print(console_text(
                "⚠️ 已运行服务的输出目录与当前目录不同。本次未启动新服务。如需切换，请先停止原服务，再双击当前启动器。",
                "⚠️ The running Server uses a different output folder. No new Server started. To switch, stop the original Server and launch this copy again.",
            ))
        else:
            print(console_text(
                "本次复用已运行的服务，未启动第二个进程。可以关闭此窗口，请保留原服务窗口。如需切换目录，请先停止原服务。",
                "Reusing the existing Server. Close this window and keep the original one open. To switch folders, stop the original Server first.",
            ))
        sys.exit(0)
    elif port_action == 'bind':
        print(console_text(f"✅ 端口 {resolved_port} 可用", f"✅ Port {resolved_port} is available."))
    elif port_action in ('fallback', 'ephemeral'):
        args.port = resolved_port
        print(console_text(
            f"⚠️ 默认端口 {port} 已被其他程序占用，已自动切换至空闲端口 {args.port}。",
            f"⚠️ Port {port} is busy. Switching to {args.port}.",
        ))
        print(console_text(
            "💡 Zotero 插件在连接本机 Server 时会自动探测并同步新端口，无需手动修改设置。",
            "💡 The local Zotero plugin will detect the new port automatically.",
        ))
    else:
        if args.reuse_running:
            print(console_text(
                f"❌ 端口 {port} 已被占用，未能确认是 PDF2zh。可在 server.py 旁的 launcher-port.txt 写入空闲端口，或在 Zotero 设置中同步新端口。",
                f"❌ Port {port} is busy. Could not identify a PDF2zh server there. Set a free port in launcher-port.txt next to server.py and check the address in Zotero.",
            ))
            sys.exit(1)
        print(console_text(f"❌ 端口 {port} 已被占用！", f"❌ Port {port} is busy."))
        print(console_text("\n💡 解决方案:", "\n💡 Try one of these options"))
        print(console_text("   1. 不指定 --port 启动即可自动切换空闲端口（推荐）", "   1. Start without --port for automatic port selection."))
        print(console_text(
            "   2. 或指定其他端口启动: python server.py --port XXXX",
            "   2. Start on another port with python server.py --port XXXX.",
        ))
        print(console_text(f"   3. 或停止占用端口 {port} 的其他程序", f"   3. If appropriate, close the program using port {port}."))
        all_checks_passed = False

    # 4.2 目录权限检查
    print(console_text("\n--- 目录权限检查 ---", "\n--- Folder permissions ---"))
    required_dirs = [
        ('translated', console_text('翻译输出目录', "Output folder")),
        ('config', console_text('配置文件目录', "Configuration folder"))
    ]

    for dir_name, description in required_dirs:
        dir_path = os.path.join(root_path, dir_name)
        if not os.path.exists(dir_path):
            print(console_text(
                f"⚠️  {description} ({dir_name}) 不存在，尝试创建...",
                f"⚠️ {description} ({dir_name}) is missing. Creating it…",
            ))
            try:
                os.makedirs(dir_path, exist_ok=True)
                print(console_text(f"✅ {description} 创建成功: {dir_path}", f"✅ {description} created at {dir_path}"))
            except Exception as e:
                print(console_text(f"❌ 无法创建 {description}: {e}", f"❌ Could not create {description}: {e}"))
                print(console_text(f"\n💡 解决方案:", "\n💡 Try these steps"))
                print(console_text(f"   1. 手动创建 {dir_name} 文件夹", f"   1. Create the {dir_name} folder."))
                print(console_text(f"   2. 检查当前用户是否有创建目录的权限", "   2. Check that you have permission to create folders."))
                print(console_text(
                    "   3. 将 Server 解压到当前用户可写的目录。",
                    "   3. Extract the server to a folder you can write to.",
                ))
                all_checks_passed = False
        else:
            # 检查写入权限
            if not os.access(dir_path, os.W_OK):
                print(console_text(f"❌ {description} ({dir_name}) 没有写入权限！", f"❌ {description} ({dir_name}) is not writable."))
                print(console_text(f"\n💡 解决方案:", "\n💡 Try these steps"))
                print(console_text(f"   1. 检查 {dir_name} 文件夹的权限设置", f"   1. Check permissions for {dir_name}."))
                print(console_text(
                    f"   2. 在Windows中: 右键文件夹 -> 属性 -> 安全 -> 编辑权限",
                    "   2. Windows: right-click the folder and check Properties → Security.",
                ))
                print(console_text(
                    f"   3. 在 Linux 或 macOS 中检查 {dir_path} 的写入权限。",
                    f"   3. On Linux or macOS, check write access for {dir_path}.",
                ))
                all_checks_passed = False
            else:
                print(console_text(f"✅ {description} ({dir_name}) 权限正常", f"✅ {description} ({dir_name}) is writable."))

    # 4.3 Python版本检查
    print(console_text("\n--- Python环境检查 ---", "\n--- Python ---"))
    print(console_text(f"🐍 Python版本: {sys.version}", f"🐍 Python version: {sys.version}"))
    major, minor = sys.version_info[:2]
    if major < 3 or (major == 3 and minor < 8):
        print(console_text(f"❌ Python版本过低！需要 Python 3.8 或更高版本", "❌ This Python version is too old."))
        print(console_text(f"💡 解决方案:", "💡 Try these steps"))
        print(console_text(f"   1. 安装 Python 3.8 或更高版本", "   1. Use the launcher to prepare Python 3.12."))
        print(console_text(f"   2. 从 python.org 下载最新版 Python", "   2. Alternatively, install Python 3.12 from python.org."))
        all_checks_passed = False
    else:
        print(console_text(f"✅ Python版本符合要求", "✅ Python version check passed."))

    # 4.4 虚拟环境检查
    if args.enable_venv:
        print(console_text("\n--- 虚拟环境检查 ---", "\n--- Virtual environments ---"))
        print(console_text(f"🔧 环境管理模式: {args.env_tool}", f"🔧 Environment manager: {args.env_tool}"))
        if args.env_tool == 'auto':
            print(console_text(
                "💡 auto: 优先沿用已有 uv/conda；没有已有环境时优先创建 uv。",
                "💡 Auto mode reuses an existing uv or conda environment and prefers uv for new installations.",
            ))

        found = []
        for engine_name in venv_name:
            existing = find_existing_environment(engine_name, args.env_tool)
            if existing:
                tool, env_dir, python_path = existing
                found.append(engine_name)
                print(f"✅ {engine_name}: {tool} -> {env_dir}")
                try:
                    versions = read_versions(python_path, engine_name)
                    printed = format_versions(versions)
                    if printed:
                        print(f"   📦 {printed}")
                    if engine_name == pdf2zh_next and not pdf2zh_next_meets_minimum(
                        versions.get("pdf2zh-next")
                    ):
                        print(
                            console_text(
                                "   ⚠️ pdf2zh_next 低于 2.9.0，DeepSeek V4 思考控制可能不可用。",
                                "   ⚠️ With pdf2zh_next below 2.9.0, DeepSeek V4 thinking controls may not work.",
                            )
                        )
                except Exception as exc:
                    print(console_text(f"   ⚠️ 无法读取包版本: {exc}", f"   ⚠️ Could not read package versions: {exc}"))
            else:
                print(console_text(f"ℹ️ {engine_name}: 暂未检测到托管环境。", f"ℹ️ {engine_name}: No managed environment detected yet."))
        if not found:
            print(console_text(
                "💡 尚未创建翻译环境；Server 本身可以先正常启动。",
                "💡 The server can start before translation environments are installed.",
            ))

    # 检查总结
    print("\n" + "="*60)
    if all_checks_passed:
        print(console_text("✅ 所有检查通过！Server准备启动...", "✅ Checks passed. Starting the server…"))
    else:
        print(console_text("❌ 部分检查未通过，可能影响Server正常运行", "❌ Some checks failed. The server may not work as expected."))
        print(console_text("\n⚠️  您可以选择:", "\n⚠️ Options"))
        print(console_text("   1. 根据上述提示修复问题后重新启动", "   1. Resolve the issues above and restart."))
        print(console_text("   2. 忽略警告继续运行（可能遇到错误）", "   2. Continue despite these warnings. Some operations may fail."))

        if not sys.stdin or not sys.stdin.isatty():
            print(console_text(
                "非交互启动自检失败，请修复上方问题后重试。",
                "Non-interactive startup failed. Resolve the issues above and try again.",
            ))
            sys.exit(1)
        try:
            user_input = input(console_text("\n是否继续启动？(y/n): ", "\nContinue startup? (y/n) ")).strip().lower()
        except (EOFError, KeyboardInterrupt):
            sys.exit(1)
        if user_input != 'y':
            print(console_text("👋 已取消启动，请修复问题后重试", "👋 Startup cancelled. Resolve the issues above and try again."))
            sys.exit(0)

    print("="*60 + "\n")
    print(console_text("💡 请保持此窗口开启，翻译期间请勿关闭\n", "💡 Keep this window open while translating.\n"))

    # 5. 拉取仓库通知（失败则跳过，不影响启动）
    if not _trial_start:
        try:
            fetch_and_show_notices(__version__, args.update_source)
        except Exception:
            pass

    # 6. 启动时自动检查 Server 源码更新
    if args.update_mode != 'off':
        print(console_text("🔍 开始检查 Server 更新...", "🔍 Checking for server updates…"))
        update_info = check_for_updates(__version__, args.update_source)
        if update_info:
            local_v, remote_v = update_info
            print(console_text(
                f"🎉 发现新版本！当前版本: {local_v}, 最新版本: {remote_v}",
                f"🎉 Server update available: {local_v} → {remote_v}",
            ))
            args.source_update_offered = True
            if source_update_requested():
                try:
                    updated_server = download_and_start(root_path, local_v, remote_v, args.update_source, args.port)
                except (Exception, KeyboardInterrupt) as exc:
                    if (Path(root_path) / PENDING).exists():
                        sys.exit(console_text(f"更新中断，已保留备份，请重新启动以恢复：{exc}",
                                              f"Update interrupted. Backup retained. Restart to recover: {exc}"))
                    from utils.auto_update import _server_version_from_file
                    if _server_version_from_file(__file__) != __version__:
                        sys.exit(console_text("安装目录已变化，请重新启动。", "Installation changed. Please restart."))
                    print(console_text(f"⚠️ 更新未完成，继续启动原版 {local_v}。原因：{exc}",
                                       f"⚠️ Update did not finish. Starting the original {local_v}. Reason: {exc}"))
                else:
                    sys.exit(wait_for_server(updated_server, remote_v))
            else:
                print(console_text("👌 继续使用当前 Server 版本。", "👌 Keeping the current server version."))

    # 7. 配置迁移 + 正常启动。VirtualEnvManager 会在这里对已有用户
    #    每个 Server 版本最多询问一次是否安全更新翻译环境。
    if not _trial_start:
        with _installation_lock(Path(config_folder)):
            if (Path(root_path) / PENDING).exists():
                sys.exit(console_text("更新尚未完成，请重新启动。", "An update is pending. Restart the Server."))
            prepare_path()
    else:
        # The parent owns the install lock and has already migrated the config.
        os.makedirs(output_folder, exist_ok=True)
        args.debug = False
    translator = PDFTranslator(args)
    if _trial_start:
        @translator.app.before_request
        def wait_for_update_commit():
            if request.path != "/health" and (Path(root_path) / PENDING).exists():
                return jsonify(status="updating"), 503
    translator.run(args.host, args.port, debug=args.debug)
    return 0


async def main(argv=None):
    return _run_server(argv)


if __name__ == '__main__':
    raise SystemExit(asyncio.run(main()))
