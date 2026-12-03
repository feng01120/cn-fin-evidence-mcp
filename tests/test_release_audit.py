# -*- coding: utf-8 -*-
"""发布审计的版本一致性、sdist 守卫与证据源报告检查回归测试。"""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'release_audit', ROOT / 'scripts' / 'release_audit.py')
release_audit = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(release_audit)


def make_demo_datasets(root, count=6):
    demo = root / release_audit.DEMO_DATA
    for index in range(count):
        dataset = demo / ('company%d' % index) / '2024-12-31' / '2025-03-31'
        dataset.mkdir(parents=True, exist_ok=True)
        (dataset / 'facts.json').write_text('{}', encoding='utf-8')


class TestReleaseAudit(unittest.TestCase):
    def test_repo_versions_are_consistent(self):
        import fin_evidence

        result = release_audit.check_versions()
        self.assertEqual(result['status'], 'pass')
        self.assertEqual(result['package_version'], fin_evidence.__version__)
        self.assertEqual(result['package_version'], result['project_version'])

    def test_version_mismatch_is_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / 'src' / 'fin_evidence').mkdir(parents=True)
            (root / 'src' / 'fin_evidence' / '__init__.py').write_text(
                "__version__ = '0.2.4'\n", encoding='utf-8')
            (root / 'pyproject.toml').write_text(
                '[project]\nname = "cn-fin-evidence"\nversion = "9.9.9"\n',
                encoding='utf-8')
            result = release_audit.check_versions(root)
        self.assertEqual(result['status'], 'fail')
        self.assertEqual(result['package_version'], '0.2.4')
        self.assertEqual(result['project_version'], '9.9.9')
        self.assertIn('VERSION_MISMATCH', result['problems'][0])

    def test_repo_has_sdist_guard_and_six_demo_datasets(self):
        result = release_audit.check_sdist_demo_data()
        self.assertEqual(result['status'], 'pass')
        self.assertEqual(result['demo_datasets'], 6)
        self.assertEqual(len(result['datasets']), 6)
        self.assertTrue((ROOT / release_audit.SDIST_GUARD).is_file())

    def test_missing_sdist_guard_is_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            make_demo_datasets(root)
            result = release_audit.check_sdist_demo_data(root)
        self.assertEqual(result['status'], 'fail')
        self.assertEqual(result['demo_datasets'], 6)
        self.assertIn('MISSING_SDIST_GUARD', result['problems'][0])

    def test_repo_evidence_source_report_passes(self):
        result = release_audit.check_evidence_source_report()
        self.assertEqual(result['status'], 'pass')
        self.assertEqual(result['problems'], [])
        self.assertEqual(result['actual_counts']['datasets'], 60)
        self.assertEqual(result['actual_counts']['facts_checked'], 2016)
        self.assertEqual(result['actual_counts']['rows_checked'], 8352)
        self.assertEqual(result['report_counts'], result['actual_counts'])

    def test_missing_evidence_source_report_is_reported(self):
        with tempfile.TemporaryDirectory() as td:
            missing = Path(td) / 'evidence_source_report.json'
            result = release_audit.check_evidence_source_report(missing)
        self.assertEqual(result['status'], 'fail')
        self.assertIn('MISSING_EVIDENCE_SOURCE_REPORT', result['problems'][0])

    def test_evidence_source_count_drift_is_reported(self):
        report_path = release_audit.EVIDENCE_SOURCE_REPORT
        report = json.loads(report_path.read_text(encoding='utf-8'))
        report['rows_checked'] -= 1
        with tempfile.TemporaryDirectory() as td:
            drifted = Path(td) / 'evidence_source_report.json'
            drifted.write_text(json.dumps(report, ensure_ascii=False), encoding='utf-8')
            result = release_audit.check_evidence_source_report(drifted)
        self.assertEqual(result['status'], 'fail')
        self.assertTrue(any('ROWS_CHECKED_MISMATCH' in item
                            for item in result['problems']))
        self.assertEqual(result['report_counts']['rows_checked'],
                         report['rows_checked'])


if __name__ == '__main__':
    unittest.main()
