import subprocess
import unittest
from pathlib import Path
from unittest.mock import patch

from packaging.requirements import Requirement
from utils import environment_lifecycle as lifecycle
from utils.dependency_compat import install_phases, known_metadata_exception


class DependencyCompatTests(unittest.TestCase):
    def test_only_exact_reviewed_pair_gets_two_phases(self):
        requirements = ['pdf2zh_next==2.10.2', 'BabelDOC==0.8.2', 'custom-helper==1']
        self.assertEqual(install_phases(requirements), [
            ['pdf2zh_next==2.10.2', 'BabelDOC==0.7.1', 'custom-helper==1'],
            ['BabelDOC==0.8.2', 'custom-helper==1'],
        ])
        for other in ['pdf2zh-next==2.10.3', 'pdf2zh-next>=2.10.2', 'wenyi-cli']:
            reqs = [other, 'BabelDOC==0.8.2']
            self.assertEqual(install_phases(reqs), [reqs])
        reqs = ['pdf2zh-next==2.10.2', 'BabelDOC==0.8.3']
        self.assertEqual(install_phases(reqs), [reqs])

    def test_optional_extras_are_not_silently_removed(self):
        reqs = ['pdf2zh-next==2.10.2', 'BabelDOC[directml]==0.8.2']
        self.assertEqual(install_phases(reqs), [reqs])

    def test_explicit_user_constraints_survive_both_phases(self):
        reqs = ['pdf2zh-next==2.10.2', 'BabelDOC==0.8.2', 'PyMuPDF==1.28.1']
        phases = install_phases(reqs)
        self.assertEqual(len(phases), 2)
        self.assertTrue(all('PyMuPDF==1.28.1' in phase for phase in phases))

    def test_metadata_exception_does_not_hide_other_conflicts(self):
        req = Requirement('babeldoc<0.8.0,>=0.7.1')
        self.assertTrue(known_metadata_exception('pdf2zh_next', '2.10.2', req, '0.8.2'))
        for parent, parent_version, dependency, installed in [
            ('wenyi', '2.10.2', req, '0.8.2'),
            ('pdf2zh-next', '2.10.3', req, '0.8.2'),
            ('pdf2zh-next', '2.10.2', req, '0.8.3'),
            ('pdf2zh-next', '2.10.2', Requirement('pymupdf<1.25'), '1.28.2'),
        ]:
            self.assertFalse(known_metadata_exception(parent, parent_version, dependency, installed))

    def test_forced_repair_does_not_force_shared_wheels_twice(self):
        for tool, flag in (("uv", "--reinstall"), ("conda", "--force-reinstall")):
            with patch.object(lifecycle.shutil, "which", return_value="uv"), \
                    patch.object(lifecycle.subprocess, "run") as run:
                self.assertTrue(lifecycle._run_install(tool, Path("/tmp/env/python"),
                    ["pdf2zh_next==2.10.2", "BabelDOC==0.8.2", "PyMuPDF==1.28.2"],
                    ["https://first.test/simple"], reinstall=True))
                first, final, check = [call.args[0] for call in run.call_args_list]
                self.assertIn(flag, first)
                self.assertNotIn(flag, final)
                self.assertIn("PyMuPDF==1.28.2", final)
                self.assertIn("BabelDOC==0.8.2", final)
                self.assertEqual(check[-1], "check")

    def test_final_dependency_failure_is_not_reported_as_install_success(self):
        for tool in ('uv', 'conda'):
            with self.subTest(tool=tool), patch.object(lifecycle.shutil, 'which', return_value='uv'), \
                    patch.object(lifecycle.subprocess, 'run', side_effect=[None, None, subprocess.CalledProcessError(1, ['check'])]) as run:
                self.assertFalse(lifecycle._run_install(tool, Path('/tmp/env/python'),
                    ['pdf2zh_next==2.10.2', 'BabelDOC==0.8.2'], ['https://pypi.org/simple']))
                commands = [call.args[0] for call in run.call_args_list]
                self.assertIn('BabelDOC==0.7.1', commands[0])
                self.assertIn('BabelDOC==0.8.2', commands[1])
                self.assertEqual(commands[2][-1], 'check')
                self.assertTrue(all('--no-deps' not in command for command in commands))
