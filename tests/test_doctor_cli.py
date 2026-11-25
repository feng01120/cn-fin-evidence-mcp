# -*- coding: utf-8 -*-
"""doctor 环境自检命令的成功/失败路径测试。"""

import io
import json
import sys
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from fin_evidence.cli import main
from fin_evidence.doctor import build_report

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'


class TestDoctorCli(unittest.TestCase):
    def run_cli(self, *args):
        out = io.StringIO()
        with patch.object(sys, 'argv', ['fin-evidence', *args]), redirect_stdout(out):
            code = main()
        return code, json.loads(out.getvalue())

    def test_doctor_success_reports_environment(self):
        code, report = self.run_cli('--data', str(DATA), 'doctor')
        self.assertEqual(code, 0)
        self.assertNotIn('error', report)
        self.assertEqual(report['quality']['status'], 'pass')
        data = report['data']
        self.assertTrue(Path(data['data_dir']).is_dir())
        self.assertTrue(data['python_version'])
        self.assertEqual(data['package_version'], '0.2.4')
        self.assertEqual(data['datasets'], 60)
        self.assertEqual(data['pdfs'], 60)
        for name in ('mcp', 'pymupdf', 'pydantic', 'requests'):
            self.assertIn(name, data['dependencies'])
            self.assertNotEqual(data['dependencies'][name], 'not-installed')

    def test_doctor_missing_data_dir_returns_code_2(self):
        missing = DATA / '__missing_for_doctor__'
        code, report = self.run_cli('--data', str(missing), 'doctor')
        self.assertEqual(code, 2)
        self.assertIsNone(report['data'])
        self.assertEqual(report['evidence'], [])
        self.assertEqual(report['quality']['status'], 'fail')
        self.assertEqual(report['error']['code'], 'DATA_DIR_NOT_FOUND')

    def test_doctor_report_has_envelope(self):
        report = build_report(DATA)
        self.assertEqual(set(report), {'data', 'evidence', 'meta', 'quality'})
        self.assertEqual(report['evidence'], [])
        self.assertEqual(report['meta'], {})
        self.assertEqual(report['quality']['status'], 'pass')


if __name__ == '__main__':
    unittest.main()
