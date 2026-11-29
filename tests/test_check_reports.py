# -*- coding: utf-8 -*-
"""数据审计与验收报告一致性检查器的回归测试。"""
import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'check_reports', ROOT / 'scripts' / 'check_reports.py')
check_reports = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check_reports)


def audit_report(**overrides):
    report = {
        'companies': 20,
        'datasets': 60,
        'error_count': 0,
        'warning_count': 75,
        'hard_checks': {'total': 240, 'pass': 240, 'pass_rate': 1.0},
    }
    report.update(overrides)
    return report


def acceptance_report(**overrides):
    report = {
        'companies': 20,
        'datasets': 60,
        'row_audit': {'error_count': 0, 'warning_count': 75},
        'hard_checks': {'total': 240, 'pass': 240, 'pass_rate': 1.0},
    }
    report.update(overrides)
    return report


def write_reports(directory, audit, acceptance):
    (directory / 'audit_report.json').write_text(
        json.dumps(audit, ensure_ascii=False), encoding='utf-8')
    (directory / 'acceptance_report.json').write_text(
        json.dumps(acceptance, ensure_ascii=False), encoding='utf-8')


def run_main(directory):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = check_reports.main(['--data', str(directory)])
    return code, output.getvalue()


class TestCheckReports(unittest.TestCase):
    def test_repo_reports_are_consistent(self):
        code, output = run_main(ROOT / 'data')
        self.assertEqual(code, 0, output)
        self.assertEqual(json.loads(output)['mismatches'], [])

    def test_missing_report_fails(self):
        with tempfile.TemporaryDirectory() as td:
            directory = Path(td)
            (directory / 'audit_report.json').write_text(
                json.dumps(audit_report()), encoding='utf-8')
            code, output = run_main(directory)
        self.assertEqual(code, 1)
        self.assertIn('REPORT_MISSING', output)

    def test_company_count_drift_fails(self):
        with tempfile.TemporaryDirectory() as td:
            directory = Path(td)
            write_reports(directory, audit_report(), acceptance_report(companies=19))
            code, output = run_main(directory)
        result = json.loads(output)
        self.assertEqual(code, 1)
        self.assertEqual(result['status'], 'fail')
        drift = [m for m in result['mismatches'] if m.get('reason') == 'COUNT_DRIFT']
        self.assertEqual(drift[0]['check'], 'companies')
        self.assertEqual(drift[0]['delta'], -1)

    def test_hard_check_drift_fails(self):
        with tempfile.TemporaryDirectory() as td:
            directory = Path(td)
            accept = acceptance_report()
            accept['hard_checks']['pass'] = 239
            write_reports(directory, audit_report(), accept)
            code, output = run_main(directory)
        result = json.loads(output)
        self.assertEqual(code, 1)
        self.assertIn('hard_checks.pass', [m['check'] for m in result['mismatches']])

    def test_missing_nested_field_fails(self):
        with tempfile.TemporaryDirectory() as td:
            directory = Path(td)
            audit = audit_report()
            del audit['hard_checks']
            write_reports(directory, audit, acceptance_report())
            code, output = run_main(directory)
        self.assertEqual(code, 1)
        self.assertIn('MISSING_FIELD', output)


if __name__ == '__main__':
    unittest.main()
