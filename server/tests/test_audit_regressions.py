import unittest
from unittest.mock import patch
from utils.config import _safe_log_value
from utils.task_manager import TaskManager
from utils.execute import _execute_with_pty


class AuditRegressions(unittest.TestCase):
    def test_task_snapshots_do_not_expose_mutable_state(self):
        manager = TaskManager()
        manager.active_tasks['test'] = {'warnings': ['original']}
        snapshot = manager.get_active_tasks_list()
        snapshot[0]['warnings'].append('changed')
        self.assertEqual(manager.active_tasks['test']['warnings'], ['original'])

    def test_sensitive_mapped_fields_and_url_are_redacted(self):
        self.assertNotIn('synthetic-secret', _safe_log_value('TENCENTCLOUD_SECRET_ID', 'synthetic-secret'))
        self.assertEqual(_safe_log_value('apiUrl', 'https://user:pass@example.com/v1?token=secret#hidden'), 'https://example.com/v1')
