# -*- coding: utf-8 -*-
"""数据审计 warning 指纹基线的回归测试。"""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('audit_data', ROOT / 'scripts' / 'audit_data.py')
audit_data = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(audit_data)


class TestWarningBaseline(unittest.TestCase):
    def test_baseline_saves_only_category_and_fingerprint(self):
        warnings = [
            '000333/2023/check-cash_bs_vs_cf: 现金口径差异',
            '000333/2023/structured-total_cost: 无法交叉核对',
            '000333/2023/sina-profit: 三源差异',
            '数据集数量为 60，预期 60',
        ]
        with tempfile.TemporaryDirectory() as td:
            path = Path(td) / 'baseline.json'
            audit_data.write_warning_baseline(path, warnings)
            raw = path.read_text(encoding='utf-8')
            records = json.loads(raw)

        self.assertEqual(len(records), len(warnings))
        self.assertEqual({r['category'] for r in records},
                         {'check', 'structured', 'sina', 'general'})
        for record in records:
            self.assertEqual(set(record), {'category', 'fingerprint'})
            self.assertRegex(record['fingerprint'], r'^[0-9a-f]{64}$')
        self.assertNotIn('000333', raw)
        self.assertNotIn('现金口径差异', raw)
        self.assertNotIn('check-cash_bs_vs_cf', raw)
        self.assertNotIn('structured-total_cost', raw)
        self.assertNotIn('sina-profit', raw)

    def test_identical_warnings_have_no_diff(self):
        warnings = ['000333/2023/check-cash_bs_vs_cf: 现金口径差异']
        baseline = audit_data.warning_baseline(warnings)
        added, resolved = audit_data.compare_warning_baseline(warnings, baseline)
        self.assertEqual(added, [])
        self.assertEqual(resolved, [])

    def test_new_warning_is_detected(self):
        baseline = audit_data.warning_baseline(['000333/2023/check-cash_bs_vs_cf: 旧口径差异'])
        warnings = [
            '000333/2023/check-cash_bs_vs_cf: 旧口径差异',
            '000333/2024/structured-total_cost: 新增无法核对',
        ]
        added, resolved = audit_data.compare_warning_baseline(warnings, baseline)
        self.assertEqual(len(added), 1)
        self.assertEqual(added[0][0], 'structured')
        self.assertEqual(resolved, [])

    def test_reduced_warning_is_reported_without_regression(self):
        warnings = ['000333/2023/check-cash_bs_vs_cf: 旧口径差异']
        baseline = audit_data.warning_baseline([
            '000333/2023/check-cash_bs_vs_cf: 旧口径差异',
            '000333/2024/structured-total_cost: 已解决',
        ])
        added, resolved = audit_data.compare_warning_baseline(warnings, baseline)
        self.assertEqual(added, [])
        self.assertEqual(len(resolved), 1)
        self.assertEqual(resolved[0][0], 'structured')


class TestBaselineCli(unittest.TestCase):
    def run_empty_audit(self, argv):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td) / 'data'
            base.mkdir()
            with mock.patch.object(audit_data, 'BASE', base), \
                    mock.patch.object(audit_data, 'PDF_DIR', base / 'raw'), \
                    mock.patch.object(audit_data, 'list_datasets', return_value=[]):
                return audit_data.main(argv)

    def test_new_warning_exits_one(self):
        with tempfile.TemporaryDirectory() as td:
            baseline = Path(td) / 'baseline.json'
            baseline.write_text('[]\n', encoding='utf-8')
            self.assertEqual(
                self.run_empty_audit(['--baseline', str(baseline)]),
                1,
            )

    def test_written_baseline_matches_and_exits_zero(self):
        with tempfile.TemporaryDirectory() as td:
            baseline = Path(td) / 'baseline.json'
            self.assertEqual(
                self.run_empty_audit(['--write-baseline', str(baseline)]),
                0,
            )
            self.assertEqual(
                self.run_empty_audit(['--baseline', str(baseline)]),
                0,
            )

    def test_reduced_warning_exits_zero(self):
        with tempfile.TemporaryDirectory() as td:
            baseline = Path(td) / 'baseline.json'
            records = audit_data.warning_baseline([
                '数据集数量为 0，预期 60',
                '000333/2024/structured-total_cost: 已解决',
            ])
            baseline.write_text(json.dumps(records, ensure_ascii=False), encoding='utf-8')
            self.assertEqual(
                self.run_empty_audit(['--baseline', str(baseline)]),
                0,
            )


if __name__ == '__main__':
    unittest.main()
