# -*- coding: utf-8 -*-
"""sdist 成员清单检查器的回归测试。"""

import io
import importlib.util
import tarfile
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'verify_sdist_demo', ROOT / 'scripts' / 'verify_sdist_demo.py')
verify_sdist_demo = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verify_sdist_demo)

PREFIX = 'cn_fin_evidence-0.2.4'
BASE_FILES = (
    'pyproject.toml',
    'LICENSE',
    'README.md',
    verify_sdist_demo.DEMO_LEDGER,
)
DATASETS = (
    '600519/2023-12-31/2024-04-03',
    '600519/2024-12-31/2025-04-03',
    '600519/2025-12-31/2026-04-17',
    '601088/2023-12-31/2024-03-23',
    '601088/2024-12-31/2025-03-22',
    '601088/2025-12-31/2026-03-31',
)


def members(datasets=DATASETS, base=BASE_FILES, extra=()):
    names = [PREFIX + '/' + name for name in base]
    for dataset in datasets:
        for filename in verify_sdist_demo.DEMO_FILES:
            names.append(PREFIX + '/' + verify_sdist_demo.DEMO_PREFIX + dataset + '/' + filename)
    names.extend(PREFIX + '/' + name for name in extra)
    return names


class TestVerifySdistDemo(unittest.TestCase):
    def test_complete_members_pass(self):
        problems, stats = verify_sdist_demo.check_members(members())
        self.assertEqual(problems, [])
        self.assertEqual(stats['demo_datasets'], 6)
        self.assertEqual(stats['demo_json'], 43)
        self.assertEqual(stats['companies'], 2)

    def test_missing_required_file_is_reported(self):
        base = tuple(name for name in BASE_FILES if name != 'README.md')
        problems, _ = verify_sdist_demo.check_members(members(base=base))
        self.assertIn('MISSING: README.md', problems)

    def test_wrong_demo_dataset_count_is_reported(self):
        problems, stats = verify_sdist_demo.check_members(members(datasets=DATASETS[:5]))
        self.assertTrue(any(p.startswith('DEMO_DATASET_COUNT:') for p in problems))
        self.assertTrue(any(p.startswith('DEMO_JSON_COUNT:') for p in problems))
        self.assertEqual(stats['demo_datasets'], 5)

    def test_missing_demo_companion_is_reported(self):
        full = members()
        missing = '%s/%s%s/meta.json' % (
            PREFIX, verify_sdist_demo.DEMO_PREFIX, DATASETS[0])
        problems, _ = verify_sdist_demo.check_members(name for name in full if name != missing)
        self.assertIn('MISSING_DEMO_FILE: %s%s/meta.json' % (
            verify_sdist_demo.DEMO_PREFIX, DATASETS[0]), problems)

    def test_repo_data_member_is_reported(self):
        problems, _ = verify_sdist_demo.check_members(
            members(extra=('data/601088/2025-12-31/2026-03-31/facts.json',)))
        self.assertIn('REPO_DATA_INCLUDED: sdist 不应包含仓库 data/', problems)

    def test_inspect_sdist_reports_missing_ledger(self):
        base = tuple(name for name in BASE_FILES if name != verify_sdist_demo.DEMO_LEDGER)
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'broken.tar.gz'
            with tarfile.open(path, 'w:gz') as archive:
                for name in members(base=base):
                    info = tarfile.TarInfo(name)
                    info.size = 0
                    archive.addfile(info, io.BytesIO(b''))
            problems, _ = verify_sdist_demo.inspect_sdist(path)
        self.assertIn('MISSING: %s' % verify_sdist_demo.DEMO_LEDGER, problems)


if __name__ == '__main__':
    unittest.main()
