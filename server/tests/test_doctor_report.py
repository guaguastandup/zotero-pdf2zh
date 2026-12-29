import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from utils.doctor_service import run_server_doctor, task_diagnostic_report, _tail_log_lines

class DoctorReportTests(unittest.TestCase):
    def test_language_is_request_scoped_and_preserves_raw_evidence(self):
        secret = "sk-" + "n" * 20
        task = {"taskId": "a", "status": "失败", "modelName": "Google 翻译",
                "result": {"errorCode": "API_AUTH_FAILED", "exitCode": 1}}
        with tempfile.TemporaryDirectory() as directory, \
                patch("utils.doctor_service.find_existing_environment", return_value=None), \
                patch("utils.doctor_service.active_log_file", return_value=None):
            params = dict(root_path=directory, args=SimpleNamespace(enable_venv=True),
                          server_version="test", output_folder=directory, config_folder=directory,
                          recent_failures=[task],
                          task_log_reader=lambda _: [f"服务拒绝请求 Authorization: Bearer {secret}"])
            report = run_server_doctor(**params, lang="ja-JP")
            self.assertEqual(report["directories"][0]["detail"], "Writable")
            self.assertTrue(all("No managed environment" in env["detail"] for env in report["engines"]))
            text = report["reportText"]
            for expected in ("Task ID: a", "Model: Google Translate", "Status: failed", "Engine exit code: 1",
                             "Error code: API_AUTH_FAILED", "服务拒绝请求", "[Folder checks]"):
                self.assertIn(expected, text)
            self.assertNotIn(secret, text)
            self.assertIn("任务 ID: a", run_server_doctor(**params)["reportText"])
            self.assertEqual(task["status"], "失败")

    def test_failure_context_survives_polling_and_is_task_scoped(self):
        with tempfile.TemporaryDirectory() as directory:
            root=Path(directory); log=root/'server.log'
            log.write_text('ERROR diagnostic start\n' + '\n'.join('HTTP GET /api/doctor -> 200 (1 ms)' for _ in range(100)))
            tasks=[{'taskId':'a','error':'missing dual','config':{'noDual':False}}, {'taskId':'b','error':'quota'}]
            logs={'a':['Traceback (most recent call last):','ValueError: original engine cause'], 'b':['HTTP 402 balance exhausted']}
            with patch('utils.doctor_service.active_log_file',return_value=str(log)):
                report=run_server_doctor(root_path=directory,args=SimpleNamespace(enable_venv=False),server_version='4.2.0',output_folder=directory,config_folder=directory,recent_failures=tasks,task_log_reader=lambda task_id:logs[task_id])['reportText']
            self.assertLess(report.index('ValueError: original engine cause'),report.index('[目录检查]'))
            self.assertIn('任务 ID: b',report)
            self.assertNotIn('GET /api/doctor',report)
            self.assertEqual(_tail_log_lines(str(log)),['ERROR diagnostic start'])

    def test_task_export_does_not_include_other_configuration_or_credentials(self):
        secret='sk-' + 'a' * 20  # Synthetic credential for redaction tests.
        report=task_diagnostic_report({'taskId':'x','fileName':f'api_key={secret}', 'config':{'apiKey':secret,'noDual':True}}, [f'Authorization: Bearer {secret}', 'https://user:password123@host.test/v1?api_key='+secret])
        self.assertNotIn(secret,report)
        self.assertNotIn('password123',report)
        self.assertIn('noDual: True',report)
        self.assertNotIn('apiKey:',report)

    def test_task_report_masks_windows_user_names_in_escaped_paths(self):
        report = task_diagnostic_report({'taskId': 'path'},
            [r'C:\Users\Example Author\AppData\Local', r'C:\\Users\\Example Author\\AppData\\Local'])
        self.assertNotIn("Example Author", report)
        self.assertEqual(report.count("AppData"), 2)

    def test_missing_logs_are_not_replaced_with_error_summary(self):
        report=task_diagnostic_report({'taskId':'old','error':'old summary'},[])
        self.assertIn('原始日志已不可用',report)
        self.assertEqual(report.count('old summary'),1)

    def test_tail_limit_is_explicit(self):
        report=task_diagnostic_report({'taskId':'long'},[f'line {i}' for i in range(200)])
        self.assertNotIn('\nline 0\n',report)
        self.assertIn('\nline 199\n',report)
        self.assertIn('最近最多 160 行',report)
