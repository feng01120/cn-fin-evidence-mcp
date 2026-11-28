# -*- coding: utf-8 -*-
"""发布审计的版本一致性与 sdist 守卫检查回归测试。"""

import importlib.util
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


if __name__ == '__main__':
    unittest.main()
