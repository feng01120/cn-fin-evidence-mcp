# -*- coding: utf-8 -*-
"""审计日志隐私字段守卫：固定字段、参数摘要、路径与返回值不落盘。"""

import json
import os
import shutil
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
os.environ.setdefault('FIN_EVIDENCE_DATA', str(ROOT / 'data'))

import fin_evidence.server as srv
import fin_evidence.store as store

DEMO_COMPANY = ROOT / 'src' / 'fin_evidence' / 'demo_data' / '600519'
RECORD_FIELDS = {'time', 'tool', 'args', 'status', 'prev_hash', 'record_hash',
                 'seq', 'prev', 'hash', 'alg', 'record'}


class TestAuditLog(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name) / 'data'
        self.base.mkdir()
        shutil.copytree(DEMO_COMPANY, self.base / '600519')

    def tearDown(self):
        self.tmp.cleanup()

    def records(self):
        path = self.base / 'audit.jsonl'
        return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]

    def test_tool_call_log_has_only_summary_fields(self):
        with patch.object(srv, 'BASE', self.base):
            result = srv.get_statement('600519', '2025', '合并资产负债表',
                                       items='货币资金', limit=3,
                                       announce_date='2026-04-17')
        record = self.records()[0]
        self.assertEqual(set(record), RECORD_FIELDS)
        self.assertEqual(record['tool'], 'get_statement')
        self.assertEqual(record['status'], 'ok')
        self.assertEqual(record['args']['items'], {'count': 1})
        self.assertEqual(record['args']['stock_code'], '600519')
        self.assertEqual(record['prev_hash'], store.AUDIT_GENESIS)
        self.assertEqual(record['record_hash'], store.audit_record_hash(record))
        self.assertEqual(record['seq'], 1)
        self.assertEqual(record['prev'], store.AUDIT_GENESIS)
        self.assertEqual(record['record']['tool'], 'get_statement')
        self.assertRegex(record['hash'], r'^[0-9a-f]{64}$')
        payload = json.dumps(record, ensure_ascii=False)
        for evidence in result['evidence']:
            self.assertNotIn(evidence['snippet'], payload)
        self.assertNotIn('dataset_path', payload)
        self.assertNotIn(str(self.base), payload)

    def test_tool_call_log_redacts_personal_path(self):
        with patch.object(srv, 'BASE', self.base):
            srv.get_statement('600519', '2025', '合并资产负债表',
                              items='/home/feng/private/report.pdf', limit=1,
                              announce_date='2026-04-17')
        record = self.records()[0]
        self.assertEqual(record['args']['items'], {'count': 1})
        payload = json.dumps(record, ensure_ascii=False)
        self.assertNotIn('/home/feng', payload)
        self.assertNotIn('private', payload)
        self.assertNotIn('report.pdf', payload)

    def test_summary_whitelist_ignores_unknown_and_nested_values(self):
        summary = store.summarize_audit_args({
            'stock_code': '600519',
            'items': '货币资金, 应收账款',
            'dataset_path': '/home/feng/private',
            'full_return': {'snippet': '原文片段'},
        })
        self.assertEqual(summary['items'], {'count': 2})
        self.assertNotIn('dataset_path', summary)
        self.assertNotIn('full_return', summary)
        self.assertEqual(store.summarize_audit_args({'ratio': '/home/feng/private'}),
                         {'ratio': '<path>'})

    def test_append_audit_rejects_extra_fields(self):
        with self.assertRaises(ValueError):
            store.append_audit(self.base, {
                'tool': 'get_statement',
                'args': {},
                'status': 'ok',
                'data': {'snippet': '完整返回'},
            })
        self.assertFalse((self.base / 'audit.jsonl').exists())

    def test_audit_log_stays_gitignored(self):
        lines = (ROOT / '.gitignore').read_text(encoding='utf-8').splitlines()
        self.assertIn('data/audit.jsonl', lines)


if __name__ == '__main__':
    unittest.main()
