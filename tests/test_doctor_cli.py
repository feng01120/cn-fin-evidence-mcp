# -*- coding: utf-8 -*-
"""doctor 环境自检命令的成功/失败路径测试。"""

import io
import json
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

from fin_evidence.cli import main
from fin_evidence.doctor import build_report

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
DEMO = ROOT / 'src' / 'fin_evidence' / 'demo_data'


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
        self.assertEqual(data['data_source'], 'repo')
        self.assertEqual(data['datasets'], 60)
        self.assertEqual(data['pdfs'], 60)
        for name in ('mcp', 'pymupdf', 'pydantic', 'requests'):
            self.assertIn(name, data['dependencies'])
            self.assertNotEqual(data['dependencies'][name], 'not-installed')

    def test_doctor_package_demo_reports_six_datasets(self):
        code, report = self.run_cli('--data', str(DEMO), 'doctor')
        self.assertEqual(code, 0)
        self.assertEqual(report['data']['data_source'], 'package_demo')
        self.assertEqual(report['data']['datasets'], 6)
        self.assertEqual(report['data']['pdfs'], 0)
        self.assertEqual(report['quality']['status'], 'pass')

    def test_doctor_custom_dir_reports_custom_source(self):
        with tempfile.TemporaryDirectory() as td:
            code, report = self.run_cli('--data', td, 'doctor')
        self.assertEqual(code, 0)
        self.assertEqual(report['data']['data_source'], 'custom')
        self.assertEqual(report['data']['datasets'], 0)
        self.assertEqual(report['data']['pdfs'], 0)

    def test_doctor_missing_data_dir_returns_code_2(self):
        missing = DATA / '__missing_for_doctor__'
        code, report = self.run_cli('--data', str(missing), 'doctor')
        self.assertEqual(code, 2)
        self.assertIsNone(report['data'])
        self.assertEqual(report['evidence'], [])
        self.assertEqual(report['quality']['status'], 'fail')
        self.assertEqual(report['error']['code'], 'DATA_DIR_NOT_FOUND')

    def assert_dataset_invalid(self, report):
        self.assertEqual(set(report), {'data', 'evidence', 'meta', 'quality', 'error'})
        self.assertIsNone(report['data'])
        self.assertEqual(report['evidence'], [])
        self.assertEqual(report['meta'], {})
        self.assertEqual(report['quality']['status'], 'fail')
        self.assertEqual(report['error']['code'], 'DATASET_INVALID')
        self.assertEqual(report['error']['file'], 'meta.json')
        self.assertIn('message', report['error'])

    def test_doctor_corrupt_meta_returns_dataset_invalid(self):
        with tempfile.TemporaryDirectory() as td:
            dataset = Path(td) / '600519' / '2025-12-31' / '2026-04-17'
            dataset.mkdir(parents=True)
            (dataset / 'meta.json').write_text('{"company": ', encoding='utf-8')
            code, report = self.run_cli('--data', td, 'doctor')
        self.assertEqual(code, 1)
        self.assert_dataset_invalid(report)

    def test_doctor_non_object_meta_returns_dataset_invalid(self):
        with tempfile.TemporaryDirectory() as td:
            dataset = Path(td) / '600519' / '2025-12-31' / '2026-04-17'
            dataset.mkdir(parents=True)
            (dataset / 'meta.json').write_text('[]', encoding='utf-8')
            code, report = self.run_cli('--data', td, 'doctor')
        self.assertEqual(code, 1)
        self.assert_dataset_invalid(report)

    def test_doctor_valid_custom_dataset_reports_counts(self):
        with tempfile.TemporaryDirectory() as td:
            dataset = Path(td) / '600519' / '2025-12-31' / '2026-04-17'
            dataset.mkdir(parents=True)
            (dataset / 'meta.json').write_text(json.dumps({
                'company': {'code': '600519'},
                'period': '2025',
                'report_date': '2025-12-31',
                'announce_date': '2026-04-17',
            }), encoding='utf-8')
            raw = Path(td) / 'raw'
            raw.mkdir()
            (raw / 'annual.pdf').write_bytes(b'%PDF-1.4')
            code, report = self.run_cli('--data', td, 'doctor')
        self.assertEqual(code, 0)
        self.assertNotIn('error', report)
        self.assertEqual(report['data']['data_source'], 'custom')
        self.assertEqual(report['data']['datasets'], 1)
        self.assertEqual(report['data']['pdfs'], 1)
        self.assertEqual(report['quality']['status'], 'pass')

    def test_doctor_report_has_envelope(self):
        report = build_report(DATA)
        self.assertEqual(set(report), {'data', 'evidence', 'meta', 'quality'})
        self.assertEqual(report['evidence'], [])
        self.assertEqual(report['meta'], {})
        self.assertEqual(report['quality']['status'], 'pass')


if __name__ == '__main__':
    unittest.main()
