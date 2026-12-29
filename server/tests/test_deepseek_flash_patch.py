"""No-API tests for DeepSeek Flash thinking and version compatibility."""

import io
import multiprocessing
import os
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from importlib.metadata import distribution
from importlib.util import module_from_spec, spec_from_file_location
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

import toml

from utils import deepseek_flash_patch, deepseek_thinking, table_runner
from utils.table_runtime import prepare_table_runtime_command


class DeepSeekFlashTests(unittest.TestCase):
    def test_deepseek_flash_control_is_explicit_and_not_an_alias(self):
        self.assertTrue(deepseek_thinking.is_deepseek_flash_model("deepseek-flash"))
        self.assertTrue(deepseek_thinking.is_deepseek_thinking_model("deepseek-v4-pro"))
        self.assertFalse(deepseek_thinking.is_deepseek_thinking_model("deepseek-chat"))
        self.assertFalse(deepseek_thinking.is_deepseek_flash_model("deepseek-flash-custom"))
        self.assertFalse(deepseek_thinking.is_deepseek_flash_model("DeepSeek-Flash"))
        with self.assertRaisesRegex(ValueError, "区分大小写"):
            deepseek_thinking.normalize_deepseek_extra_data(
                {"model": "DeepSeek-Flash", "extraData": {}}, {}
            )
        user = {"model": "deepseek-flash", "extraData": {}}
        self.assertEqual(
            deepseek_thinking.normalize_deepseek_extra_data(user, {}),
            "deepseek-flash",
        )
        self.assertEqual(user["extraData"]["deepseek_thinking_mode"], "disabled")
        self.assertIs(user["extraData"]["deepseek_enable_json_mode"], True)

    def _prepare(self, available):
        with tempfile.TemporaryDirectory() as directory:
            config = Path(directory) / "config.toml"
            config.write_text(
                toml.dumps({"deepseek_detail": {
                    "deepseek_model": "deepseek-flash",
                    "deepseek_thinking_mode": "disabled",
                }}), encoding="utf-8",
            )
            command = ["pdf2zh_next", "paper.pdf", "--deepseek",
                       "--config-file", str(config)]
            with patch.object(
                deepseek_thinking, "_runtime_supports_thinking",
                return_value=available,
            ), redirect_stdout(io.StringIO()):
                return deepseek_thinking.prepare_deepseek_runtime_command(command)

    def test_runtime_adds_explicit_disabled_flag_and_patch(self):
        result = self._prepare(True)
        self.assertEqual(
            result[result.index("--deepseek-thinking-mode") + 1], "disabled"
        )
        self.assertIn(deepseek_thinking.FLASH_PATCH_FLAG, result)
        self.assertNotIn("--deepseek-model", result)

    def test_unsupported_runtime_blocks_before_api(self):
        with self.assertRaisesRegex(ValueError, "调用 API 前停止"):
            self._prepare(False)

    def test_python_runner_honors_flash_only_and_combined_modes(self):
        legacy = [sys.executable, "-m", "pdf2zh_next"]
        self.assertIs(prepare_table_runtime_command(legacy), legacy)
        cmd = legacy + [
            "paper.pdf", "--deepseek", deepseek_thinking.FLASH_PATCH_FLAG,
        ]
        wrapped = prepare_table_runtime_command(cmd)
        self.assertEqual(wrapped[:2], [sys.executable, "-u"])
        self.assertEqual(
            wrapped[3:5], ["none", deepseek_thinking.FLASH_PATCH_FLAG]
        )
        combined = prepare_table_runtime_command(
            cmd + ["--zotero-table-mode", "fixed", "--zotero-reference-skip"]
        )
        self.assertEqual(
            combined[3:6],
            ["fixed", "--zotero-reference-skip", deepseek_thinking.FLASH_PATCH_FLAG],
        )

    def test_standalone_exe_is_refused_before_api(self):
        with tempfile.TemporaryDirectory() as directory:
            exe = Path(directory) / "pdf2zh.exe"
            exe.touch()
            with (
                patch.object(sys, "argv", [
                    "server.py", "--enable_winexe", "true",
                    "--winexe_path", str(exe),
                ]),
                self.assertRaisesRegex(ValueError, "Windows 独立 EXE"),
            ):
                deepseek_thinking.validate_winexe_runtime_if_selected(
                    "config.toml", "deepseek-flash", "disabled",
                )

    def test_runner_removes_private_flag_and_restores_hook(self):
        calls = []

        def install(mode, reference_skip=False, flash_patch=False):
            self.assertIsNone(mode)
            self.assertFalse(reference_skip)
            self.assertTrue(flash_patch)
            calls.append("install")
            return lambda: calls.append("restore")

        def run_entry():
            self.assertNotIn(deepseek_thinking.FLASH_PATCH_FLAG, sys.argv)
            calls.append("entry")
            return 0

        entry = SimpleNamespace(
            group="console_scripts", name="pdf2zh_next", load=lambda: run_entry
        )
        with (
            patch.object(sys, "argv", [
                "table_runner.py", "none", deepseek_thinking.FLASH_PATCH_FLAG,
                "paper.pdf", "--deepseek",
            ]),
            patch(
                "utils.table_process.install_table_process_policy",
                side_effect=install,
            ),
            patch(
                "importlib.metadata.distribution",
                return_value=SimpleNamespace(entry_points=[entry]),
            ),
        ):
            self.assertEqual(table_runner.main(), 0)
        self.assertEqual(calls, ["install", "entry", "restore"])


class FlashWorkerLifecycleTests(unittest.TestCase):
    def test_spawn_fork_worker_and_parent_restore(self):
        server = Path(__file__).resolve().parents[1]
        fixture = server / "tests" / "fixtures" / "deepseek_flash_process_probe.py"
        env = {**os.environ, "PYTHONPATH": str(server)}
        for method in multiprocessing.get_all_start_methods():
            with self.subTest(method=method):
                result = subprocess.run(
                    [sys.executable, str(fixture), method],
                    check=False,
                    env=env,
                    capture_output=True,
                    text=True,
                    timeout=45,
                )
                self.assertEqual(
                    result.returncode, 0, result.stdout + result.stderr
                )



class RealTransformTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        if os.environ.get("PDF2ZH_TEST_CONFIG_ONLY") != "1":
            return
        # The --no-deps CI wheel's __init__ imports the full PDF engine.
        # Load its standalone Pydantic models directly for these offline tests.
        name = "pdf2zh_next.config.translate_engine_model"
        path = distribution("pdf2zh-next").locate_file(
            "pdf2zh_next/config/translate_engine_model.py"
        )
        spec = spec_from_file_location(name, path)
        module = module_from_spec(spec)
        cls.enterClassContext(patch.dict(sys.modules, {name: module}))
        spec.loader.exec_module(module)

    def test_upstream_2_9_0_transform_disabled_enabled_and_restored(self):
        try:
            from pdf2zh_next.config.translate_engine_model import DeepSeekSettings
        except ImportError as exc:
            self.skipTest(f"real upstream wheel not installed: {exc}")

        original = DeepSeekSettings.transform

        def settings(mode):
            return DeepSeekSettings(
                deepseek_api_key="no-network-test-key",
                deepseek_model="deepseek-flash",
                deepseek_thinking_mode=mode,
                deepseek_reasoning_effort="max" if mode == "enabled" else None,
            )

        self.assertIsNone(settings("disabled").transform()._openai_extra_body)
        il_translator = None
        try:
            from babeldoc.format.pdf.document_il.midend.il_translator import (
                ILTranslator as il_translator,
            )
        except ImportError:
            pass
        with patch.object(deepseek_flash_patch, "version", return_value="2.9.0"):
            restore = deepseek_flash_patch.install_deepseek_flash_patch()
            try:
                if il_translator is not None:
                    self.assertTrue(il_translator.translate_paragraph._zotero_source_echo)
                disabled = settings("disabled").transform()
                self.assertEqual(disabled.openai_model, "deepseek-flash")
                self.assertEqual(
                    disabled._openai_extra_body, {"thinking": {"type": "disabled"}}
                )
                self.assertFalse(disabled.openai_send_reasoning_effort)

                enabled = settings("enabled").transform()
                self.assertEqual(
                    enabled._openai_extra_body, {"thinking": {"type": "enabled"}}
                )
                self.assertTrue(enabled.openai_send_reasoning_effort)
                self.assertEqual(enabled.openai_reasoning_effort, "max")

                legacy = DeepSeekSettings(
                    deepseek_api_key="no-network-test-key",
                    deepseek_model="deepseek-v4-pro",
                    deepseek_thinking_mode="disabled",
                ).transform()
                self.assertEqual(
                    legacy._openai_extra_body, {"thinking": {"type": "disabled"}}
                )
                with self.assertRaisesRegex(RuntimeError, "重复安装"):
                    deepseek_flash_patch.install_deepseek_flash_patch()
            finally:
                restore()
        self.assertIs(DeepSeekSettings.transform, original)
        self.assertIsNone(settings("disabled").transform()._openai_extra_body)
        if il_translator is not None:
            self.assertFalse(getattr(il_translator.translate_paragraph, "_zotero_source_echo", False))

    def test_patched_validate_accepts_low_effort_only_for_api_tiers(self):
        """2.10.2 原生启动校验硬拒 low; 补丁只对 API 支持的档位放行。"""
        try:
            from pdf2zh_next.config.translate_engine_model import DeepSeekSettings
        except ImportError as exc:
            self.skipTest(f"real upstream wheel not installed: {exc}")

        original = DeepSeekSettings.validate_settings

        def make(effort):
            return DeepSeekSettings(
                deepseek_api_key="no-network-test-key",
                deepseek_model="deepseek-flash",
                deepseek_thinking_mode="enabled",
                deepseek_reasoning_effort=effort,
            )

        native_rejects_low = False
        try:
            make("low").validate_settings()
        except ValueError:
            native_rejects_low = True

        with patch.object(deepseek_flash_patch, "version", return_value="2.10.2"):
            restore = deepseek_flash_patch.install_deepseek_flash_patch()
            try:
                # low: 校验放行 + transform 透传(安装器自检已含此档位)
                settings = make("low")
                settings.validate_settings()
                result = settings.transform()
                self.assertEqual(result.openai_reasoning_effort, "low")
                self.assertTrue(result.openai_send_reasoning_effort)
                # API 档位全集照常放行
                for tier in ("low", "high", "max"):
                    make(tier).validate_settings()
                # 非法档位/非法思考模式/缺 key 仍被上游校验拒绝
                for bad, factory in (
                    ("bogus", lambda: make("bogus")),
                    ("mode", lambda: DeepSeekSettings(
                        deepseek_api_key="k", deepseek_model="deepseek-flash",
                        deepseek_thinking_mode="weird")),
                    ("key", lambda: DeepSeekSettings(
                        deepseek_api_key=None, deepseek_model="deepseek-flash",
                        deepseek_thinking_mode="enabled")),
                ):
                    with self.assertRaises(ValueError):
                        factory().validate_settings()
            finally:
                restore()
        self.assertIs(DeepSeekSettings.validate_settings, original)
        # 还原后回到原生行为
        if native_rejects_low:
            with self.assertRaises(ValueError):
                make("low").validate_settings()

    def test_unknown_version_fails_closed(self):
        with patch.object(deepseek_flash_patch, "version", return_value="2.9.1"):
            with self.assertRaisesRegex(RuntimeError, "尚未验证"):
                deepseek_flash_patch.install_deepseek_flash_patch()

    def test_verified_versions_all_install_and_message_lists_them(self):
        # 白名单是集合: 2.9.0(存量用户)与 2.10.2(venv.json 新装默认)都必须放行。
        for known in sorted(deepseek_flash_patch.SUPPORTED_PDF2ZH_NEXT):
            with patch.object(deepseek_flash_patch, "version", return_value=known):
                restore = deepseek_flash_patch.install_deepseek_flash_patch()
                restore()
        self.assertIn("2.9.0", deepseek_flash_patch.SUPPORTED_PDF2ZH_NEXT)
        self.assertIn("2.10.2", deepseek_flash_patch.SUPPORTED_PDF2ZH_NEXT)
        with patch.object(deepseek_flash_patch, "version", return_value="2.11.0"):
            with self.assertRaisesRegex(RuntimeError, "2.10.2、2.9.0"):
                deepseek_flash_patch.install_deepseek_flash_patch()


if __name__ == "__main__":
    unittest.main()
