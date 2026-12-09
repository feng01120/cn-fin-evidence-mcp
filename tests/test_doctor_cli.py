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
from fin_evidence import __version__ as PACKAGE_VERSION

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
DEMO = ROOT / 'src' / 'fin_evidence' / 'demo_data'


class TestDoctorCli(unittest.TestCase):
    def run_cli(self, *args):
        out = io.StringIO()
        with patch.object(sys, 'argv', ['fin-evidence', *args]), redirect_stdout(out):
            code = main()
        return code, json.loads(out.getvalue())

    def make_dataset(self, root, code, source_file, layers=()):
        dataset = Path(root) / code / '2025-12-31' / '2026-04-17'
        dataset.mkdir(parents=True)
        (dataset / 'meta.json').write_text(json.dumps({
            'company': {'code': code},
            'period': '2025',
            'report_date': '2025-12-31',
            'announce_date': '2026-04-17',
            'source_file': source_file,
            'quality_gate': 'pass',
        }), encoding='utf-8')
        for name in layers:
            (dataset / ('%s.json' % name)).write_text(json.dumps({'metrics': {}}), encoding='utf-8')

    def test_doctor_success_reports_environment(self):
        code, report = self.run_cli('--data', str(DATA), 'doctor')
        self.assertEqual(code, 0)
        self.assertNotIn('error', report)
        self.assertEqual(report['quality']['status'], 'pass')
        data = report['data']
        self.assertTrue(Path(data['data_dir']).is_dir())
        self.assertTrue(data['python_version'])
        self.assertEqual(data['package_version'], PACKAGE_VERSION)
        self.assertEqual(data['data_source'], 'repo')
        self.assertEqual(data['datasets'], 60)
        self.assertEqual(data['pdfs'], 60)
        self.assertEqual(data['datasets_with_pdf'], 60)
        self.assertEqual(data['datasets_missing_pdf'], 0)
        self.assertEqual(data['pdf_meta_mismatch'], 0)
        for name in ('mcp', 'pymupdf', 'pydantic', 'requests'):
            self.assertIn(name, data['dependencies'])
            self.assertNotEqual(data['dependencies'][name], 'not-installed')

    def test_doctor_package_demo_reports_six_datasets(self):
        code, report = self.run_cli('--data', str(DEMO), 'doctor')
        self.assertEqual(code, 0)
        self.assertEqual(report['data']['data_source'], 'package_demo')
        self.assertEqual(report['data']['datasets'], 6)
        self.assertEqual(report['data']['pdfs'], 0)
        self.assertEqual(report['data']['datasets_with_pdf'], 0)
        self.assertEqual(report['data']['datasets_missing_pdf'], 6)
        self.assertEqual(report['data']['pdf_meta_mismatch'], 0)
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
                'source_file': 'annual.pdf',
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
        self.assertEqual(report['data']['datasets_with_pdf'], 1)
        self.assertEqual(report['data']['datasets_missing_pdf'], 0)
        self.assertEqual(report['data']['pdf_meta_mismatch'], 0)
        self.assertEqual(report['data']['datasets_missing_structured'], 1)
        self.assertEqual(report['data']['datasets_missing_second_source'], 1)
        self.assertEqual(report['quality']['status'], 'warning')

    def test_doctor_repo_pdf_coverage_is_complete(self):
        report = build_report(DATA)
        data = report['data']
        self.assertEqual(data['datasets'], 60)
        self.assertEqual(data['pdfs'], 60)
        self.assertEqual(data['datasets_with_pdf'], 60)
        self.assertEqual(data['datasets_missing_pdf'], 0)
        self.assertEqual(data['pdf_meta_mismatch'], 0)
        self.assertEqual(report['quality']['status'], 'pass')

    def test_doctor_repo_quality_and_coverage_summary(self):
        report = build_report(DATA)
        data = report['data']
        self.assertEqual(data['quality_gate_pass'], 60)
        self.assertEqual(data['quality_gate_warning'], 0)
        self.assertEqual(data['quality_gate_fail'], 0)
        self.assertEqual(data['cross_source_pass'], 55)
        self.assertEqual(data['cross_source_pass_with_restatement'], 5)
        self.assertEqual(data['cross_source_fail'], 0)
        self.assertEqual(data['datasets_missing_structured'], 0)
        self.assertEqual(data['datasets_missing_second_source'], 0)
        self.assertEqual(report['quality']['status'], 'pass')

    def test_doctor_package_demo_quality_and_coverage_summary(self):
        report = build_report(DEMO)
        data = report['data']
        self.assertEqual(data['data_source'], 'package_demo')
        self.assertEqual(data['quality_gate_pass'], 6)
        self.assertEqual(data['quality_gate_warning'], 0)
        self.assertEqual(data['quality_gate_fail'], 0)
        self.assertEqual(data['cross_source_pass'], 4)
        self.assertEqual(data['cross_source_pass_with_restatement'], 2)
        self.assertEqual(data['cross_source_fail'], 0)
        self.assertEqual(data['datasets_missing_structured'], 0)
        self.assertEqual(data['datasets_missing_second_source'], 0)
        self.assertEqual(report['quality']['status'], 'pass')

    def test_doctor_missing_coverage_layers_is_warning_not_fail(self):
        with tempfile.TemporaryDirectory() as td:
            raw = Path(td) / 'raw'
            raw.mkdir()
            self.make_dataset(td, '600519', '600519_2025.pdf', layers=('structured',))
            self.make_dataset(td, '000001', '000001_2025.pdf', layers=('sina',))
            (raw / '600519_2025.pdf').write_bytes(b'%PDF-1.4')
            (raw / '000001_2025.pdf').write_bytes(b'%PDF-1.4')
            code, report = self.run_cli('--data', str(td), 'doctor')
        self.assertEqual(code, 0)
        self.assertNotIn('error', report)
        self.assertEqual(report['data']['datasets_missing_structured'], 1)
        self.assertEqual(report['data']['datasets_missing_second_source'], 1)
        self.assertEqual(report['data']['quality_gate_pass'], 2)
        self.assertEqual(report['data']['cross_source_pass'], 2)
        self.assertEqual(report['quality']['status'], 'warning')

    def test_doctor_missing_pdf_is_warning_not_fail(self):
        with tempfile.TemporaryDirectory() as td:
            raw = Path(td) / 'raw'
            raw.mkdir()
            self.make_dataset(td, '600519', '600519_2025.pdf')
            self.make_dataset(td, '000001', '000001_2025.pdf')
            (raw / '600519_2025.pdf').write_bytes(b'%PDF-1.4')
            (raw / '000001_2025.pdf').write_bytes(b'%PDF-1.4')
            (raw / '000001_2025.pdf').unlink()
            code, report = self.run_cli('--data', str(td), 'doctor')
        self.assertEqual(code, 0)
        self.assertNotIn('error', report)
        self.assertEqual(report['data']['datasets'], 2)
        self.assertEqual(report['data']['pdfs'], 1)
        self.assertEqual(report['data']['datasets_with_pdf'], 1)
        self.assertEqual(report['data']['datasets_missing_pdf'], 1)
        self.assertEqual(report['data']['pdf_meta_mismatch'], 0)
        self.assertEqual(report['quality']['status'], 'warning')

    def test_doctor_pdf_meta_mismatch_is_warning_not_fail(self):
        with tempfile.TemporaryDirectory() as td:
            raw = Path(td) / 'raw'
            raw.mkdir()
            self.make_dataset(td, '600519', '600519_2025.pdf')
            (raw / '600519_2025.pdf').write_bytes(b'%PDF-1.4')
            (raw / 'orphan.pdf').write_bytes(b'%PDF-1.4')
            code, report = self.run_cli('--data', str(td), 'doctor')
        self.assertEqual(code, 0)
        self.assertNotIn('error', report)
        self.assertEqual(report['data']['datasets'], 1)
        self.assertEqual(report['data']['pdfs'], 2)
        self.assertEqual(report['data']['datasets_with_pdf'], 1)
        self.assertEqual(report['data']['datasets_missing_pdf'], 0)
        self.assertEqual(report['data']['pdf_meta_mismatch'], 1)
        self.assertEqual(report['quality']['status'], 'warning')

    def test_doctor_report_has_envelope(self):
        report = build_report(DATA)
        self.assertEqual(set(report), {'data', 'evidence', 'meta', 'quality'})
        self.assertEqual(report['evidence'], [])
        self.assertEqual(report['meta'], {})
        self.assertEqual(report['quality']['status'], 'pass')


if __name__ == '__main__':
    unittest.main()
