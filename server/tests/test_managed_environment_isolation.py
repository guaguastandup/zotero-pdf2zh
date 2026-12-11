import unittest
import subprocess
import sys
from pathlib import Path
from unittest.mock import patch
from utils import environment_lifecycle as lifecycle

from utils.environment_lifecycle import managed_python_env


class ManagedEnvironmentIsolationTest(unittest.TestCase):
    def test_python_path_pollution_is_removed_without_losing_other_settings(self):
        source = {
            "PATH": "managed-bin;system-bin",
            "PYTHONPATH": r"C:\python3.11.4\Lib\site-packages",
            "PYTHONHOME": r"C:\python3.11.4",
            "PythonPath": r"C:\another-global-site-packages",
            "HTTPS_PROXY": "http://127.0.0.1:7890",
            "CUDA_VISIBLE_DEVICES": "0",
        }

        isolated = managed_python_env(source)

        self.assertNotIn("PYTHONPATH", isolated)
        self.assertNotIn("PYTHONHOME", isolated)
        self.assertNotIn("PythonPath", isolated)
        self.assertEqual(isolated["PYTHONNOUSERSITE"], "1")
        self.assertEqual(isolated["PATH"], source["PATH"])
        self.assertEqual(isolated["HTTPS_PROXY"], source["HTTPS_PROXY"])
        self.assertEqual(isolated["CUDA_VISIBLE_DEVICES"], "0")
        self.assertIn("PYTHONPATH", source, "the caller's mapping must not be mutated")


class ProbeOutputTests(unittest.TestCase):
    def test_non_utf8_child_error_retains_original_diagnostic(self):
        real_run = subprocess.run
        def run_probe(command, **kwargs):
            # Windows native tools may emit a local code page even under UTF-8 Python.
            return real_run([sys.executable, "-c",
                "import os,sys; os.write(2, b'ImportError: native dependency \\xc8\\xff'); sys.exit(1)"], **kwargs)
        with patch.object(lifecycle.subprocess, "run", side_effect=run_probe):
            healthy, reason = lifecycle.managed_runtime_health("pdf2zh_next", Path(sys.executable))
        self.assertFalse(healthy)
        self.assertIn("ImportError: native dependency", reason)
        self.assertNotIn("NoneType", reason)
        self.assertNotIn("UnicodeDecodeError", reason)

    def test_missing_output_is_not_reported_as_strip_error(self):
        result = subprocess.CompletedProcess([], 0, stdout=None, stderr=None)
        with patch.object(lifecycle.subprocess, "run", return_value=result):
            healthy, reason = lifecycle.managed_runtime_health("pdf2zh_next", Path(sys.executable))
        self.assertFalse(healthy)
        self.assertNotIn("NoneType", reason)


if __name__ == "__main__":
    unittest.main()
