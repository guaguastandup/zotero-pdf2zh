"""Run Wenyi in a separate process; this adapter never imports its Python packages."""

import hashlib
import json
import math
import os
import shutil
import subprocess
import threading
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import urlsplit
from uuid import UUID

from pypdf import PdfReader
from pypdf.errors import PdfReadError
from utils.environment_lifecycle import managed_python_env
from utils.wenyi_runner import BRIDGE_ENV, LOGICAL_BRIDGE_URL
from utils.wenyi_settings import llm_config


def file_digest(path):
    digest = hashlib.sha256()
    with Path(path).open("rb") as handle:
        for block in iter(lambda: handle.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def read_json(path):
    path = Path(path)
    if path.stat().st_size > 1024 * 1024:
        raise ValueError("Wenyi machine output exceeds the size limit")
    value = json.loads(path.read_text(encoding="utf-8"))
    if not isinstance(value, dict) or value.get("protocol_version") != 1:
        raise ValueError("Unsupported Wenyi machine output protocol")
    return value


def language_code(value):
    value = {"zh-CN": "zh", "zh-TW": "zh-Hant", "zh-HK": "zh-Hant"}.get(value, value)
    if value not in {
        "auto",
        "zh",
        "zh-Hant",
        "en",
        "ja",
        "ko",
        "fr",
        "de",
        "es",
        "it",
        "pt",
        "ru",
        "vi",
    }:
        raise ValueError("This language is not supported by Wenyi")
    return value


class WenyiAdapter:
    """Own only process supervision and isolated task files, not translation logic."""

    # 每个 wenyi 任务的 CLI 子进程句柄, 按 task_id 登记。
    # 取消任务只终止自己的进程; 共享 BabelDOC bridge 绝不能动——
    # 它是所有任务共用的, 关掉它等于杀死其他正在跑的任务。
    _task_processes: dict = {}
    # 取消事件: 取消可能在 Popen 之前到达(文件校验/digest 阶段),
    # 那时还没有进程句柄可杀——事件保证这类取消同样生效。
    _cancel_events: dict = {}

    def __init__(
        self,
        task_root,
        output_root,
        *,
        state_root,
        cache_root,
        python=None,
        bridge_url="http://127.0.0.1:8765",
        timeout=10800,
        runtime=None,
    ):
        self.task_root = Path(task_root).resolve()
        self.output_root = Path(output_root).resolve()
        self.state_root = Path(state_root).resolve()
        self.cache_root = Path(cache_root).resolve()
        self.python = python or sys.executable
        self.bridge_url = bridge_url
        self.timeout = timeout
        self.runtime = runtime
        url = urlsplit(bridge_url)
        if (
            url.scheme not in {"http", "https"}
            or not url.hostname
            or url.username
            or url.password
            or url.query
            or url.fragment
        ):
            raise ValueError("Wenyi bridge URL must be HTTP(S) without credentials or query")
        if not math.isfinite(timeout) or timeout <= 0:
            raise ValueError("Wenyi timeout must be positive and finite")

    def workspace(self, task_id):
        # Task IDs come from the Server, never from client-supplied paths.
        key = UUID(str(task_id)).hex
        path = self.task_root / key
        path.mkdir(parents=True, exist_ok=True)
        return path

    def translate(self, input_path, config, task_id, on_progress):
        if config.skip_last_pages:
            raise ValueError("Wenyi v1 supports complete PDFs only; set Skip Last Pages to 0")
        if any((config.mono_cut, config.dual_cut, config.crop_compare, config.compare)):
            raise ValueError("Wenyi does not support cropping or comparison layouts")
        mono = config.mono and not config.no_mono
        bilingual = config.dual and not config.no_dual
        if not mono and not bilingual:
            raise ValueError("Select at least one Wenyi PDF output")
        if config.ocr or config.auto_ocr or config.only_include_translated_page:
            raise ValueError("Wenyi v1 does not support OCR or page selection")
        source = language_code(config.sourceLang)
        target = language_code(config.targetLang)
        if target == "auto" or source == target:
            raise ValueError("Wenyi requires different source and target languages")
        input_path = Path(input_path).resolve()
        workspace = self.workspace(task_id)
        if input_path.parent != workspace:
            raise ValueError("Wenyi input must belong to its isolated task directory")
        try:
            page_count = len(PdfReader(input_path).pages)
        except (OSError, PdfReadError) as error:
            raise ValueError("Wenyi input is not a readable PDF") from error
        if not page_count:
            raise ValueError("Wenyi input has no pages")
        digest = file_digest(input_path)
        # Core locates PDF state by stem, not by hash. Use an immutable per-attempt
        # copy with a stable internal stem; never rename or rewrite the upload.
        canonical = workspace / "input" / "source.pdf"
        canonical.parent.mkdir(parents=True, exist_ok=True)
        try:
            with canonical.open("xb") as stable, input_path.open("rb") as uploaded:
                shutil.copyfileobj(uploaded, stable)
        except FileExistsError:
            raise ValueError(
                "Wenyi task already has execution files; do not start it twice"
            ) from None
        if file_digest(canonical) != digest or file_digest(input_path) != digest:
            raise ValueError("Wenyi source changed while preparing the task; submit it again")
        # Source mode is explicit (auto is separate from en, etc.). Page selection
        # is deliberately unsupported; keep its full-document identity explicit.
        # Core appends source/targets/<target> and owns all checkpoint/run locks.
        state = self.state_root / "v1" / digest / source / "all-pages"
        output = workspace / "translation.mono.pdf"
        bilingual_output = workspace / "translation.mono-bi.pdf"
        outputs = {}
        if mono:
            outputs[output] = "mono"
        if bilingual:
            outputs[bilingual_output] = "dual"
        progress = workspace / "progress.json"
        result = workspace / "result.json"
        settings = workspace / "config.yaml"
        if any(path.exists() for path in (result, progress, output, bilingual_output)):
            raise ValueError("Wenyi task already has execution files; do not start it twice")
        if self.runtime is not None:
            on_progress(
                {"status": "running", "progress": 0, "message": "Preparing Wenyi environment"}
            )
            command, environment, bridge_url = self.runtime.prepare()
        else:
            command = [str(self.python), "-I", str(Path(__file__).with_name("wenyi_runner.py"))]
            environment = managed_python_env()
            bridge_url = self.bridge_url
        environment = environment.copy()
        environment["DEEPSEEK_API_KEY"] = config.llm_api["apiKey"]
        environment[BRIDGE_ENV] = bridge_url
        environment["ZOTERO_WENYI_CACHE_DIR"] = str(self.cache_root)
        environment["TIKTOKEN_CACHE_DIR"] = str(self.cache_root / "tiktoken")
        # JSON is valid YAML. Keep provider defaults in Wenyi as the single source
        # of truth; the plugin sends only explicitly chosen non-secret overrides.
        settings.write_text(
            json.dumps(
                {
                    "language": {"source": source, "target": target},
                    "llm": llm_config(config.wenyi_options),
                    "pipeline": {
                        "pdf_backend": "babeldoc",
                        "babeldoc_bridge_url": LOGICAL_BRIDGE_URL,
                        **config.wenyi_options.get("pipeline", {}),
                    },
                    "paths": {"state_dir": str(state)},
                    "output": {
                        "mono": mono,
                        "bilingual": bilingual,
                        **config.wenyi_options["output"],
                    },
                },
                ensure_ascii=False,
                indent=2,
            ),
            encoding="utf-8",
        )
        command = [
            *command,
            "--config",
            str(settings),
            "--prompt-genre",
            config.wenyi_options["prompt_genre"],
            "translate",
            str(canonical),
            "--format",
            "pdf",
            "--out",
            str(output),
            "--mono" if mono else "--no-mono",
            "--bilingual" if bilingual else "--no-bilingual",
            "--progress-json",
            str(progress),
            "--result-json",
            str(result),
        ]

        cancel_event = self._cancel_events.setdefault(task_id, threading.Event())
        if cancel_event.is_set():
            self._cancel_events.pop(task_id, None)
            raise RuntimeError("Wenyi cancelled by user before engine start")
        print(f"🚀 [wenyi {task_id[:8]}] 开始翻译: {input_path.name} | 主题={config.wenyi_options['prompt_genre']} | 输出={list(outputs.values())}")
        # A new task directory is required; old receipts must never be accepted if
        # the child cannot start or exits without writing the machine protocol.
        started = time.monotonic()
        run_id = None
        with (workspace / "wenyi.log").open("wb") as log:
            process = subprocess.Popen(
                command,
                cwd=workspace,
                shell=False,
                stdout=log,
                stderr=log,
                env=environment,
                creationflags=subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0,
            )
            self._task_processes[task_id] = process
            try:
                while process.poll() is None:
                    if cancel_event.is_set():
                        process.terminate()
                        try:
                            process.wait(timeout=5)
                        except subprocess.TimeoutExpired:
                            process.kill()
                            process.wait()
                        raise RuntimeError("Wenyi cancelled by user")
                    if time.monotonic() - started > self.timeout:
                        raise TimeoutError("Wenyi timed out; completed checkpoints are retained")
                    run_id = self._progress(progress, run_id, on_progress)
                    time.sleep(0.25)
                if process.returncode != 0:
                    print(f"❌ [wenyi {task_id[:8]}] 退出码 {process.returncode}, 详见 {workspace / 'wenyi.log'}")
                    raise RuntimeError(
                        f"Wenyi exited with code {process.returncode}; checkpoints are retained. "
                        f"Check {workspace / 'wenyi.log'} for the bridge/session or installation "
                        "error. Update wenyi-cli/core or select their interpreter with --wenyi-python."
                    )
                run_id = self._progress(progress, run_id, on_progress)
            finally:
                self._task_processes.pop(task_id, None)
                self._cancel_events.pop(task_id, None)
                if process.poll() is None:
                    process.terminate()
                    try:
                        process.wait(timeout=5)
                    except subprocess.TimeoutExpired:
                        process.kill()
                        process.wait()
        try:
            receipt = read_json(result)
            entries = receipt.get("outputs")
            if (
                not run_id
                or receipt.get("run_id") != run_id
                or receipt.get("status") != "success"
                or receipt.get("source_sha256") != digest
                or file_digest(input_path) != digest
                or not isinstance(entries, list)
                or len(entries) != len(outputs)
            ):
                raise ValueError("Wenyi did not publish a matching success receipt")
            pending = set(outputs)
            for artifact in entries:
                if not isinstance(artifact, dict):
                    raise ValueError("Wenyi output receipt must describe a PDF")
                path = Path(artifact.get("path", "")).resolve()
                if path not in pending:
                    raise ValueError("Wenyi output receipt has an unexpected or duplicate PDF")
                pending.remove(path)
                if (
                    Path(artifact["path"]).is_symlink()
                    or path.stat().st_size != artifact.get("size")
                    or file_digest(path) != artifact.get("sha256")
                    or len(PdfReader(path).pages) != page_count
                ):
                    raise ValueError("Wenyi output failed PDF, page-count or checksum validation")
        except (OSError, KeyError, TypeError, json.JSONDecodeError, PdfReadError) as error:
            raise ValueError("Wenyi did not publish a valid output receipt") from error
        # Validate every requested edition before publishing any attachments.
        self.output_root.mkdir(parents=True, exist_ok=True)
        published = []
        for path, edition in outputs.items():
            name = f"{UUID(str(task_id)).hex}.{input_path.stem[:100]}.{target}.{edition}.pdf"
            destination = self.output_root / name
            descriptor, temporary = tempfile.mkstemp(prefix=".wenyi-", dir=self.output_root)
            os.close(descriptor)
            try:
                shutil.copyfile(path, temporary)
                os.replace(temporary, destination)
            finally:
                if os.path.exists(temporary):
                    os.unlink(temporary)
            published.append(str(destination))
        return published




    def cancel_task(self, task_id):
        """终止指定任务的 CLI 子进程; 不动共享 Bridge, 不影响其他任务。

        取消可能在进程启动前到达(文件校验阶段): 此时先置取消事件,
        translate 的预检与轮询循环会随即中止并跳过产物发布。
        """
        event = self._cancel_events.setdefault(task_id, threading.Event())
        event.set()
        acted = False
        process = self._task_processes.pop(task_id, None)
        if process is not None and process.poll() is None:
            process.terminate()
            try:
                process.wait(timeout=5)
            except subprocess.TimeoutExpired:
                process.kill()
                process.wait()
            acted = True
        if acted:
            print(f"🛑 [wenyi {task_id[:8]}] 已终止该任务的 CLI 进程")
        return acted or event.is_set()

    def close(self):
        if self.runtime is not None:
            self.runtime.close()

    @staticmethod
    def _progress(path, run_id, callback):
        try:
            frame = read_json(path)
        except FileNotFoundError:
            return run_id
        identity = frame.get("run_id")
        if not isinstance(identity, str) or not identity or (run_id and run_id != identity):
            raise ValueError("Wenyi progress belongs to another invocation")
        done, total = frame.get("done"), frame.get("total")
        percent = 0
        if (
            isinstance(done, int)
            and not isinstance(done, bool)
            and isinstance(total, int)
            and not isinstance(total, bool)
            and total > 0
        ):
            percent = max(0, min(99, int(done / total * 100)))
        callback(
            {
                "status": "running",
                "progress": percent,
                "message": str(frame.get("label") or "Wenyi is running")[:300],
            }
        )
        return identity
