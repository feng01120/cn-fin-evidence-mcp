# -*- coding: utf-8 -*-
"""get_statement 分页边界：200 行上限、连续翻页完整性与非法 cursor。"""

import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fin_evidence.server as srv

TOTAL_ROWS = 250
STATEMENT = '合并资产负债表'


class TestStatementPagination(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        dataset = (Path(self.tmp.name) / '600001' / '2025-12-31' /
                   '2026-03-01')
        dataset.mkdir(parents=True)
        meta = {
            'company': {'code': '600001', 'name': '分页测试公司'},
            'period': '2025',
            'report_date': '2025-12-31',
            'announce_date': '2026-03-01',
            'evidence_level': 'verified',
        }
        self.expected_items = ['测试科目%03d' % i for i in range(TOTAL_ROWS)]
        rows = [{
            'page': 10 + i // 40,
            'statement': STATEMENT,
            'item': item,
            'note': None,
            'value': float(i),
            'prior_value': None,
            'snippet': '%s%d' % (item, i),
            'bbox': {'x0': 10.0, 'y0': 20.0, 'x1': 30.0, 'y1': 40.0},
            'complete': True,
        } for i, item in enumerate(self.expected_items)]
        (dataset / 'meta.json').write_text(
            json.dumps(meta, ensure_ascii=False), encoding='utf-8')
        (dataset / 'rows.json').write_text(
            json.dumps(rows, ensure_ascii=False), encoding='utf-8')
        self.base_patch = patch.object(srv, 'BASE', self.tmp.name)
        self.base_patch.start()

    def tearDown(self):
        self.base_patch.stop()
        self.tmp.cleanup()

    def assert_envelope(self, result):
        self.assertIsInstance(result, dict)
        self.assertEqual(set(result) & {'data', 'evidence', 'meta', 'quality'},
                         {'data', 'evidence', 'meta', 'quality'})
        self.assertIsInstance(result['evidence'], list)
        self.assertIsInstance(result['meta'], dict)
        self.assertIsInstance(result['quality'], dict)

    def assert_cursor_error(self, result, cursor):
        self.assert_envelope(result)
        self.assertIsNone(result['data'])
        self.assertEqual(result['evidence'], [])
        self.assertEqual(result['error']['code'], 'CURSOR_INVALID')
        self.assertEqual(result['error']['cursor'], cursor)
        self.assertEqual(result['quality']['status'], 'fail')

    def test_page_limit_caps_at_200(self):
        result = srv.get_statement('600001', '2025', STATEMENT, limit=500)
        self.assert_envelope(result)
        self.assertEqual(result['meta']['total'], TOTAL_ROWS)
        self.assertEqual(result['meta']['returned'], 200)
        self.assertEqual(len(result['data']['items']), 200)
        self.assertEqual(len(result['evidence']), 200)
        self.assertEqual(result['meta']['next_cursor'], '200')
        self.assertEqual([r['item'] for r in result['data']['items']],
                         self.expected_items[:200])

    def test_cursor_pagination_has_no_duplicates_or_gaps(self):
        seen = []
        page_sizes = []
        cursor = ''
        for _ in range(10):
            result = srv.get_statement('600001', '2025', STATEMENT,
                                       cursor=cursor, limit=73)
            self.assert_envelope(result)
            self.assertEqual(result['quality']['status'], 'pass')
            page_sizes.append(result['meta']['returned'])
            seen.extend(r['item'] for r in result['data']['items'])
            cursor = result['meta']['next_cursor']
            if not cursor:
                break
        self.assertEqual(page_sizes, [73, 73, 73, 31])
        self.assertEqual(cursor, '')
        self.assertEqual(seen, self.expected_items)
        self.assertEqual(len(seen), len(set(seen)))

    def test_invalid_cursor_returns_structured_error(self):
        for cursor in ('abc', '-1', '1.5', '01', ' 1', str(TOTAL_ROWS),
                       '9' * 5000):
            with self.subTest(cursor=cursor[:20]):
                self.assert_cursor_error(
                    srv.get_statement('600001', '2025', STATEMENT,
                                      cursor=cursor), cursor)
        self.assert_cursor_error(
            srv.get_statement('600001', '2025', STATEMENT, cursor=250), 250)
        for limit in (0, -1):
            result = srv.get_statement('600001', '2025', STATEMENT, limit=limit)
            self.assert_envelope(result)
            self.assertIsNone(result['data'])
            self.assertEqual(result['error']['code'], 'INVALID_LIMIT')


if __name__ == '__main__':
    unittest.main()
