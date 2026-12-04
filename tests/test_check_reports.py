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


def write_reports(directory, audit, acceptance, rebuild=None):
    (directory / 'audit_report.json').write_text(
        json.dumps(audit, ensure_ascii=False), encoding='utf-8')
    (directory / 'acceptance_report.json').write_text(
        json.dumps(acceptance, ensure_ascii=False), encoding='utf-8')
    (directory / 'rebuild_report.json').write_text(
        json.dumps([] if rebuild is None else rebuild, ensure_ascii=False),
        encoding='utf-8')


def make_dataset(data_dir, code='600519', fact_count=1, row_count=1,
                 quality_gate='pass'):
    dataset = Path(data_dir) / code / '2025-12-31' / '2026-04-17'
    dataset.mkdir(parents=True)
    meta = {
        'company': {'code': code, 'name': '测试公司', 'short_name': '测试'},
        'period': '2025',
        'report_date': '2025-12-31',
        'announce_date': '2026-04-17',
        'quality_gate': quality_gate,
        'fact_count': fact_count,
        'row_count': row_count,
    }
    (dataset / 'meta.json').write_text(
        json.dumps(meta, ensure_ascii=False), encoding='utf-8')
    (dataset / 'facts.json').write_text(
        json.dumps([{'evidence_id': '%s-%d' % (code, i)}
                    for i in range(fact_count)], ensure_ascii=False),
        encoding='utf-8')
    (dataset / 'rows.json').write_text(
        json.dumps([{'page': 1} for _ in range(row_count)], ensure_ascii=False),
        encoding='utf-8')
    return {
        'code': code,
        'year': '2025',
        'dataset': '%s/2025-12-31/2026-04-17' % code,
        'fact_count': fact_count,
        'row_count': row_count,
        'quality_gate': quality_gate,
    }


def run_main(directory):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = check_reports.main(['--data', str(directory)])
    return code, output.getvalue()


class TestCheckReports(unittest.TestCase):
    def test_repo_reports_are_consistent(self):
        code, output = run_main(ROOT / 'data')
        self.assertEqual(code, 0, output)
        result = json.loads(output)
        self.assertEqual(result['mismatches'], [])
        self.assertEqual(result['rebuild']['records'], 60)
        self.assertEqual(result['rebuild']['current_datasets'], 60)
        self.assertEqual(result['rebuild']['facts_total'], 2016)
        self.assertEqual(result['rebuild']['rows_total'], 8352)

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

    def test_rebuild_missing_current_dataset_fails(self):
        with tempfile.TemporaryDirectory() as td:
            directory = Path(td)
            make_dataset(directory)
            write_reports(directory, audit_report(), acceptance_report())
            code, output = run_main(directory)
        result = json.loads(output)
        self.assertEqual(code, 1)
        self.assertIn('REBUILD_EXTRA_DATASET',
                      [m['reason'] for m in result['mismatches']])

    def test_rebuild_record_without_current_dataset_fails(self):
        with tempfile.TemporaryDirectory() as td:
            directory = Path(td)
            record = {
                'code': '600519', 'year': '2025',
                'dataset': '600519/2025-12-31/2026-04-17',
                'fact_count': 0, 'row_count': 0, 'quality_gate': 'pass',
            }
            write_reports(directory, audit_report(), acceptance_report(),
                          rebuild=[record])
            code, output = run_main(directory)
        result = json.loads(output)
        self.assertEqual(code, 1)
        self.assertIn('REBUILD_DATASET_MISSING',
                      [m['reason'] for m in result['mismatches']])

    def test_rebuild_fact_count_drift_fails_with_key_and_field(self):
        with tempfile.TemporaryDirectory() as td:
            directory = Path(td)
            record = make_dataset(directory)
            record['fact_count'] = 2
            write_reports(directory, audit_report(), acceptance_report(),
                          rebuild=[record])
            code, output = run_main(directory)
        result = json.loads(output)
        self.assertEqual(code, 1)
        mismatch = next(m for m in result['mismatches']
                        if m.get('reason') == 'REBUILD_FACT_COUNT_DRIFT')
        self.assertEqual(mismatch['dataset'], '600519/2025')
        self.assertEqual(mismatch['field'], 'fact_count')

    def test_rebuild_quality_gate_fail_fails(self):
        with tempfile.TemporaryDirectory() as td:
            directory = Path(td)
            record = make_dataset(directory)
            record['quality_gate'] = 'fail'
            write_reports(directory, audit_report(), acceptance_report(),
                          rebuild=[record])
            code, output = run_main(directory)
        result = json.loads(output)
        self.assertEqual(code, 1)
        mismatch = next(m for m in result['mismatches']
                        if m.get('reason') == 'REBUILD_QUALITY_GATE')
        self.assertEqual(mismatch['actual'], 'fail')


if __name__ == '__main__':
    unittest.main()
