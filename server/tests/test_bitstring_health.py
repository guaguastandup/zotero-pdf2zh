"""Regression tests for the bitstring 5.x/BabelDOC compatibility incident."""

from __future__ import annotations

import contextlib
import io
import json
import os
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest.mock import patch

import manage_packages
from utils import environment_lifecycle as lifecycle


class BitstringHealthTests(unittest.TestCase):
    def _probe_code(self) -> str:
        fake_result = subprocess.CompletedProcess(
            [], 0, stdout='{"ok":true,"reason":"ok"}', stderr=""
        )
        with patch.object(lifecycle.subprocess, "run", return_value=fake_result) as run:
            self.assertEqual(
                lifecycle.managed_runtime_health("pdf2zh_next", Path(sys.executable)),
                (True, "ok"),
            )
        command = run.call_args.args[0]
        self.assertEqual(command[1:5], ["-I", "-X", "utf8", "-c"])
        return command[-1]

    @staticmethod
    def _run_probe(code: str, *, has_bitstream: bool, pymupdf_state="ok") -> dict:
        modules = {}
        for name in (
            "pydantic",
            "pydantic_core",
            "pydantic_core._pydantic_core",
            "bitstring",
            "pymupdf",
            "openai",
        ):
            module = types.ModuleType(name)
            module.__file__ = str(
                Path(sys.prefix) / "share" / (name.replace(".", "_") + ".py")
            )
            modules[name] = module
        if pymupdf_state == "namespace":
            modules["pymupdf"].__file__ = None
        elif pymupdf_state == "ok":
            modules["pymupdf"].Document = contextlib.nullcontext
        if has_bitstream:
            class BitStream:
                pass

            modules["bitstring"].BitStream = BitStream

        output = io.StringIO()
        with patch.dict(sys.modules, modules):
            with contextlib.redirect_stdout(output):
                exec(code, {})
        return json.loads(output.getvalue())

    def test_missing_bitstream_is_rejected_even_when_package_exists(self):
        result = self._run_probe(self._probe_code(), has_bitstream=False)
        self.assertFalse(result["ok"])
        self.assertIn("BitStream", result["reason"])

    def test_compatible_bitstream_import_and_construction_pass(self):
        result = self._run_probe(self._probe_code(), has_bitstream=True)
        self.assertEqual(result["reason"], "ok")
        self.assertTrue(result["ok"])

    def test_partial_pymupdf_installations_fail_health_check(self):
        for state in ("namespace", "missing_document"):
            with self.subTest(state=state):
                result = self._run_probe(self._probe_code(), has_bitstream=True, pymupdf_state=state)
                self.assertFalse(result["ok"])
                self.assertIn("pymupdf", result["reason"])

    def test_partial_uv_wheel_repair_preserves_other_packages(self):
        from types import SimpleNamespace
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "pyvenv.cfg").touch()
            python = root / "Scripts" / "python.exe"
            versions = {"PyMuPDF": "1.28.2", "BabelDOC": "0.7.1"}
            error = "ImportError: cannot import name 'Document' from 'pymupdf' (unknown location)"
            with (
                patch.object(lifecycle, "managed_runtime_health", return_value=(False, error)),
                patch.object(lifecycle, "read_versions", return_value=versions),
                patch.object(lifecycle, "load_requirements", return_value=("3.12", ["PyMuPDF==1.28.2"])),
                patch.object(lifecycle, "probe_indexes", return_value=[]),
                patch.object(lifecycle, "usable_indexes", return_value=[SimpleNamespace(url="https://first.test/simple")]),
                patch.object(lifecycle.shutil, "which", return_value="uv"),
                patch.object(lifecycle.subprocess, "run") as run,
            ):
                self.assertTrue(lifecycle.repair_uv_pymupdf(python, None, None))
                command = run.call_args.args[0]
                for arg in ("--no-deps", "--no-cache", "--reinstall", "PyMuPDF==1.28.2", str(python)):
                    self.assertIn(arg, command)
                self.assertNotIn("babeldoc", " ".join(command).lower())
                versions["PyMuPDF"] = "1.28.1"
                self.assertIsNone(lifecycle.repair_uv_pymupdf(python, None, None))
                run.assert_called_once()

    def test_upgrade_selects_repair_only_for_unhealthy_managed_uv(self):
        from utils.venv import VirtualEnvManager
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            existing = ("uv", root, root / "Scripts" / "python.exe")
            for skip, checks, repaired, expected in (
                (False, [True], None, True),
                (True, [], None, True),
                (False, [False, True], True, True),
                (False, [False, False], True, False),
                (False, [False], False, False),
            ):
                manager = VirtualEnvManager(str(root / "venv.json"), None, "uv", skip_install=True)
                manager.skip_install = skip
                with (
                    self.subTest(skip=skip, checks=checks, repaired=repaired),
                    patch.object(manager, "_existing", return_value=existing),
                    patch.object(manager, "_requirements_ok", side_effect=checks) as check,
                    patch("utils.venv.repair_uv_pymupdf", return_value=repaired) as repair,
                    patch.object(manager, "install_packages") as full,
                ):
                    self.assertEqual(manager.ensure_env("pdf2zh_next"), expected)
                    self.assertEqual(bool(manager.ensured_env.get("pdf2zh_next")), expected)
                    self.assertEqual(check.call_count, len(checks))
                    self.assertEqual(repair.call_count, int(repaired is not None))
                    full.assert_not_called()

    def test_old_custom_config_gets_compatibility_constraint(self):
        config = {
            "pdf2zh_next": {
                "uv": {
                    "python_version": "3.12",
                    "packages": ["pdf2zh_next==2.9.0"],
                }
            }
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "venv.json"
            path.write_text(json.dumps(config), encoding="utf-8")
            _, requirements = lifecycle.load_requirements(
                "pdf2zh_next", "uv", config_path=path
            )
        self.assertIn("bitstring>=4.3.0,<5", requirements)
        self.assertIn("bitstring", lifecycle.VERSION_PACKAGES["pdf2zh_next"])

    def test_conflicting_explicit_pin_is_not_silently_dropped(self):
        config = {
            "pdf2zh_next": {
                "conda": {
                    "python_version": "3.12",
                    "packages": ["pdf2zh_next==2.9.0", "bitstring==5.0.0"],
                }
            }
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "venv.json"
            path.write_text(json.dumps(config), encoding="utf-8")
            _, requirements = lifecycle.load_requirements(
                "pdf2zh_next", "conda", config_path=path
            )
        self.assertIn("bitstring==5.0.0", requirements)
        self.assertIn("bitstring>=4.3.0,<5", requirements)


class DoctorTests(unittest.TestCase):
    def _diagnose(self, bitstring_version: str, health: tuple[bool, str]):
        existing = ("uv", Path("/tmp/managed-next"), Path(sys.executable))
        output = io.StringIO()
        with (
            patch.object(manage_packages, "find_existing_environment", return_value=existing),
            patch.object(
                manage_packages,
                "read_versions",
                return_value={"pdf2zh-next": "2.9.0", "bitstring": bitstring_version},
            ),
            patch.object(manage_packages, "managed_runtime_health", return_value=health),
            patch.object(manage_packages, "server_version_from_source", return_value="4.1.8"),
            patch.object(
                manage_packages,
                "transactional_install_or_update",
                side_effect=AssertionError("doctor must never install"),
            ),
            contextlib.redirect_stdout(output),
        ):
            result = manage_packages.doctor("pdf2zh_next", "auto")
        return result, output.getvalue()

    def test_doctor_exposes_correct_python_and_healthy_import(self):
        ok, output = self._diagnose("4.4.0", (True, "ok"))
        self.assertTrue(ok)
        self.assertIn("Server: 4.1.8", output)
        self.assertIn(str(Path(sys.executable)), output)
        self.assertIn("bitstring 4.4.0", output)
        self.assertIn("bitstring.BitStream", output)

    def test_doctor_rejects_bitstring_5_even_if_health_is_misreported(self):
        ok, output = self._diagnose("5.0.0", (True, "ok"))
        self.assertFalse(ok)
        self.assertIn("不满足", output)
        self.assertIn("python update_packages.py", output)

    def test_doctor_checks_both_uv_and_conda_in_auto_mode(self):
        uv = ("uv", Path("/tmp/uv-next"), Path("/tmp/uv-next/python"))
        conda = ("conda", Path("/tmp/conda-next"), Path("/tmp/conda-next/python"))
        output = io.StringIO()
        with (
            patch.object(
                manage_packages,
                "find_existing_environment",
                side_effect=lambda engine, tool: uv if tool == "uv" else conda,
            ) as finder,
            patch.object(
                manage_packages,
                "read_versions",
                return_value={"pdf2zh-next": "2.9.0", "bitstring": "4.4.0"},
            ),
            patch.object(manage_packages, "managed_runtime_health", return_value=(True, "ok")),
            patch.object(manage_packages, "server_version_from_source", return_value="4.1.8"),
            contextlib.redirect_stdout(output),
        ):
            self.assertTrue(manage_packages.doctor("pdf2zh_next", "auto"))
        self.assertEqual(finder.call_count, 2)
        self.assertIn(str(uv[2]), output.getvalue())
        self.assertIn(str(conda[2]), output.getvalue())
        self.assertIn("实际运行环境", output.getvalue())

    def test_doctor_reports_import_failure_with_compatible_metadata(self):
        ok, output = self._diagnose("4.4.0", (False, "ImportError: BitStream missing"))
        self.assertFalse(ok)
        self.assertIn("BitStream missing", output)


if __name__ == "__main__":
    unittest.main()
