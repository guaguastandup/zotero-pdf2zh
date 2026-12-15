"""Offline release check. Run with the Server Python and Node 22.18+ on PATH."""
from pathlib import Path
from unittest.mock import patch
import json
import subprocess
import sys
import unittest

root = Path(__file__).resolve().parents[1]
sys.path[:0] = [str(root / 'server'), str(root / 'server/tests')]

import server
from utils.error_catalog import ERROR_RULES
from test_job_lifecycle import JobLifecycleTest
from test_asset_warmup import AssetWarmupTests


def main():
    rows = []
    diagnose = server.PDFTranslator._diagnose_failure

    def collect(translator, *args, **kwargs):
        payload = diagnose(translator, *args, **kwargs)
        rows.append(payload)
        return payload

    suite = unittest.TestSuite(JobLifecycleTest('test_' + case) for case in (
        'translation_failure_matrix',
        'aliyun_stdout_before_zero_exit',
        'zero_exit_without_dual_has_actionable_single_task_report',
        'child_scope_excludes_warmup_and_prior_retry',
        'unknown_exit_does_not_report_success_or_borrow_another_job',
        'warning_recovery_never_blocks_a_delivered_file',
        'throttling_is_running_until_exit_and_clears_on_progress',
    ))
    suite.addTest(AssetWarmupTests('test_warmup_failure_reaches_server_diagnosis'))
    with patch.object(server.PDFTranslator, '_diagnose_failure', collect):
        if not unittest.TextTestRunner().run(suite).wasSuccessful():
            raise SystemExit(1)
    missing = {rule['code'] for rule in ERROR_RULES} - {row['errorCode'] for row in rows}
    if missing:
        raise SystemExit(f'Missing failure cases: {sorted(missing)}')
    subprocess.run(['node', 'tools/check_diagnostics.mjs'], cwd=root,
                   input=json.dumps(rows), text=True, check=True)


if __name__ == '__main__':
    main()
