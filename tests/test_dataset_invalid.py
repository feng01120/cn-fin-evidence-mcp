# -*- coding: utf-8 -*-
"""损坏数据集必须返回 DATASET_INVALID，而不是抛出异常或伪装成缺数据。"""

import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fin_evidence.server as srv

ROOT = Path(__file__).resolve().parents[1]
SOURCE_DATASET = ROOT / 'data' / '600519' / '2025-12-31' / '2026-04-17'
BLOCKS = {'data', 'evidence', 'meta', 'quality'}


class TestDatasetInvalidEnvelope(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = Path(self.tmp.name)
        shutil.copytree(SOURCE_DATASET, self.base / '600519' / '2025-12-31' / '2026-04-17')
        self.patch = patch.object(srv, 'BASE', str(self.base))
        self.patch.start()
        self.addCleanup(self.patch.stop)
        self.dataset = self.base / '600519' / '2025-12-31' / '2026-04-17'

    def assert_error(self, result, code):
        self.assertIsInstance(result, dict)
        self.assertEqual(set(result), BLOCKS | {'error'})
        self.assertIsNone(result['data'])
        self.assertEqual(result['evidence'], [])
        self.assertEqual(result['meta'], {})
        self.assertEqual(result['quality']['status'], 'fail')
        self.assertEqual(result['error']['code'], code)
        self.assertIn('message', result['error'])
        return result

    def all_tools(self):
        return {
            'list_companies': lambda: srv.list_companies(),
            'get_statement': lambda: srv.get_statement('600519', '2025'),
            'get_ratio': lambda: srv.get_ratio('600519', '2025'),
            'get_evidence': lambda: srv.get_evidence(
                stock_code='600519', period='2025', metric='revenue'),
            'verify_fact': lambda: srv.verify_fact('600519', '2025', 'revenue', 1.0),
            'get_source_comparison': lambda: srv.get_source_comparison('600519', '2025'),
            'get_quality_report': lambda: srv.get_quality_report('600519', '2025'),
        }

    def dataset_tools(self):
        return {name: call for name, call in self.all_tools().items()
                if name != 'list_companies'}

    def assert_all_tools_error(self, tools, code):
        for name, call in tools.items():
            with self.subTest(tool=name):
                self.assert_error(call(), code)

    def test_corrupt_meta_returns_dataset_invalid_for_all_tools(self):
        (self.dataset / 'meta.json').write_text('{"company": ', encoding='utf-8')
        self.assert_all_tools_error(self.all_tools(), 'DATASET_INVALID')

    def test_corrupt_facts_returns_dataset_invalid_for_all_tools(self):
        (self.dataset / 'facts.json').write_text('[{"evidence_id": ', encoding='utf-8')
        self.assert_all_tools_error(self.all_tools(), 'DATASET_INVALID')

    def test_non_object_meta_is_dataset_invalid(self):
        (self.dataset / 'meta.json').write_text('[]', encoding='utf-8')
        result = srv.get_statement('600519', '2025')
        self.assert_error(result, 'DATASET_INVALID')
        self.assertEqual(result['error']['file'], 'meta.json')

    def test_missing_dataset_returns_dataset_not_found(self):
        empty = tempfile.TemporaryDirectory()
        self.addCleanup(empty.cleanup)
        with patch.object(srv, 'BASE', empty.name):
            self.assert_all_tools_error(self.dataset_tools(), 'DATASET_NOT_FOUND')


if __name__ == '__main__':
    unittest.main()
