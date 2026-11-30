# -*- coding: utf-8 -*-
"""核心证据黄金基准集的回归测试。"""
import contextlib
import copy
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'run_evidence_benchmark', ROOT / 'scripts' / 'run_evidence_benchmark.py')
run_evidence_benchmark = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(run_evidence_benchmark)


def run_main(args):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = run_evidence_benchmark.main(args)
    return code, output.getvalue()


class TestEvidenceBenchmark(unittest.TestCase):
    def test_repository_cases_all_pass_with_full_coverage(self):
        with tempfile.TemporaryDirectory() as td:
            report_path = Path(td) / 'benchmark_report.json'
            code, output = run_main(['--output', str(report_path)])
            self.assertEqual(code, 0, output)
            report = json.loads(report_path.read_text(encoding='utf-8'))
        self.assertEqual(report['cases_total'], 12)
        self.assertEqual(report['passed'], 12)
        self.assertEqual(report['failed'], 0)
        self.assertEqual(report['pass_rate'], 1.0)
        self.assertEqual(report['coverage']['tool_count'], 7)
        self.assertGreaterEqual(report['coverage']['refusal_class_count'], 4)
        self.assertEqual(report['coverage']['reviewed_restatement'], 1)
        self.assertEqual(report['coverage']['structured_no_page'], 1)

    def test_error_code_drift_fails_and_names_case(self):
        document = json.loads(
            (ROOT / 'benchmark' / 'evidence_cases.json').read_text(encoding='utf-8'))
        document = copy.deepcopy(document)
        target = next(case for case in document['cases']
                      if case['id'] == 'R01_METRIC_REFUSAL')
        target['expect']['error.code'] = 'WRONG_ERROR_CODE'
        with tempfile.TemporaryDirectory() as td:
            cases_path = Path(td) / 'cases.json'
            report_path = Path(td) / 'report.json'
            cases_path.write_text(json.dumps(document, ensure_ascii=False), encoding='utf-8')
            code, output = run_main(['--cases', str(cases_path),
                                     '--output', str(report_path)])
            report = json.loads(report_path.read_text(encoding='utf-8'))
        self.assertEqual(code, 1, output)
        self.assertIn('R01_METRIC_REFUSAL', output)
        self.assertIn('error.code', output)
        self.assertEqual(report['failed'], 1)

    def test_page_drift_fails_and_names_case(self):
        document = json.loads(
            (ROOT / 'benchmark' / 'evidence_cases.json').read_text(encoding='utf-8'))
        document = copy.deepcopy(document)
        target = next(case for case in document['cases']
                      if case['id'] == 'C04_GET_EVIDENCE_VERIFIED')
        target['expect']['evidence[0].page'] = 999
        with tempfile.TemporaryDirectory() as td:
            cases_path = Path(td) / 'cases.json'
            report_path = Path(td) / 'report.json'
            cases_path.write_text(json.dumps(document, ensure_ascii=False), encoding='utf-8')
            code, output = run_main(['--cases', str(cases_path),
                                     '--output', str(report_path)])
            report = json.loads(report_path.read_text(encoding='utf-8'))
        self.assertEqual(code, 1, output)
        self.assertIn('C04_GET_EVIDENCE_VERIFIED', output)
        self.assertIn('evidence[0].page', output)
        self.assertEqual(report['failed'], 1)


if __name__ == '__main__':
    unittest.main()
