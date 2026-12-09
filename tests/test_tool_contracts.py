# -*- coding: utf-8 -*-
"""7 个 MCP 工具的契约测试：成功路径与非法输入都返回四区块信封。"""

import asyncio
import importlib
import os
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
os.environ['FIN_EVIDENCE_DATA'] = str(ROOT / 'data')

import fin_evidence.server as srv
importlib.reload(srv)

BLOCKS = {'data', 'evidence', 'meta', 'quality'}


class TestToolContracts(unittest.TestCase):
    def assert_envelope(self, result):
        self.assertIsInstance(result, dict)
        self.assertEqual(set(result), BLOCKS | ({'error'} if 'error' in result else set()))
        self.assertIsInstance(result['evidence'], list)
        self.assertIsInstance(result['meta'], dict)
        self.assertIsInstance(result['quality'], dict)
        self.assertIn('status', result['quality'])

    def assert_error(self, result, code):
        self.assert_envelope(result)
        self.assertIsNone(result['data'])
        self.assertEqual(result['evidence'], [])
        self.assertEqual(result['error']['code'], code)
        self.assertIn(result['quality']['status'], ('fail', 'warning'))
        return result

    # list_companies
    def test_list_companies_success(self):
        r = srv.list_companies()
        self.assert_envelope(r)
        self.assertEqual(r['meta']['count'], 60)
        self.assertGreaterEqual(len({x['code'] for x in r['data']}), 20)
        self.assertEqual(r['quality']['status'], 'pass')

    def test_list_companies_rejects_arguments(self):
        r = srv.list_companies(unexpected='value')
        self.assert_error(r, 'INVALID_ARGUMENT')

    # get_statement
    def test_get_statement_success(self):
        r = srv.get_statement('600519', '2025', '合并资产负债表', limit=3)
        self.assert_envelope(r)
        self.assertEqual(len(r['data']['items']), 3)
        self.assertEqual(len(r['evidence']), 3)
        self.assertEqual(r['meta']['returned'], 3)
        self.assertEqual(r['meta']['next_cursor'], '3')
        self.assertGreater(r['meta']['total'], 3)
        for row, evidence in zip(r['data']['items'], r['evidence']):
            self.assertGreater(row['page'], 0)
            self.assertTrue(row['snippet'])
            self.assertGreater(evidence['page'], 0)

    def test_get_statement_invalid_inputs(self):
        cases = [
            (('600519', '2025', 'bad'), 'INVALID_STATEMENT'),
            (('60051', '2025'), 'INVALID_CODE'),
            (('600519', '2025-13'), 'INVALID_PERIOD'),
            (('600519', '2025', '合并资产负债表', '', 'abc'), 'CURSOR_INVALID'),
        ]
        for args, code in cases:
            with self.subTest(args=args):
                self.assert_error(srv.get_statement(*args), code)
        self.assert_error(srv.get_statement('600519', '2025', limit='abc'), 'INVALID_LIMIT')
        self.assert_error(srv.get_statement('600519', '2025', announce_date='20260417'),
                          'INVALID_ANNOUNCE_DATE')

    # get_ratio
    def test_get_ratio_success(self):
        r = srv.get_ratio('600519', '2025', '毛利率')
        self.assert_envelope(r)
        self.assertEqual(len(r['data']['ratios']), 1)
        self.assertEqual(r['data']['ratios'][0]['value_type'], 'computed')
        self.assertGreaterEqual(len(r['evidence']), 2)
        self.assertGreater(r['evidence'][0]['page'], 0)
        self.assertEqual(r['quality']['status'], 'pass')

    def test_get_ratio_invalid_inputs(self):
        self.assert_error(srv.get_ratio('600519', '2025', '不存在'), 'RATIO_NOT_FOUND')
        self.assert_error(srv.get_ratio('60051', '2025'), 'INVALID_CODE')
        self.assert_error(srv.get_ratio('600519', '2025', announce_date='20260417'),
                          'INVALID_ANNOUNCE_DATE')

    # get_evidence
    def test_get_evidence_success(self):
        r = srv.get_evidence(stock_code='600519', period='2025', metric='revenue')
        self.assert_envelope(r)
        self.assertEqual(r['data']['value'], 168838102514.79)
        self.assertEqual(r['evidence'][0]['page'], 61)
        self.assertEqual(r['evidence'][0]['value'], r['data']['value'])
        self.assertEqual(r['meta']['evidence_level'], 'verified')
        self.assertEqual(r['quality']['status'], 'pass')

    def test_get_evidence_invalid_inputs(self):
        self.assert_error(srv.get_evidence(), 'MISSING_ARGUMENT')
        self.assert_error(srv.get_evidence('bad-id'), 'EVIDENCE_NOT_FOUND')
        self.assert_error(srv.get_evidence(stock_code='600519', period='2025',
                                           metric='not_exist'), 'METRIC_NOT_FOUND')
        self.assert_error(srv.get_evidence('../../etc-2025-revenue'), 'EVIDENCE_NOT_FOUND')

    # verify_fact
    def test_verify_fact_success(self):
        r = srv.verify_fact('600519', '2025', 'cash', 51690610946.50)
        self.assert_envelope(r)
        self.assertEqual(r['data']['verdict'], 'match')
        self.assertEqual(r['data']['difference'], 0.0)
        self.assertEqual(r['evidence'][0]['evidence_id'], '600519-2025-cash')
        self.assertEqual(r['quality']['status'], 'pass')

    def test_verify_fact_invalid_inputs(self):
        self.assert_error(srv.verify_fact('600519', '2025', 'cash', 1.0, tolerance=-0.1),
                          'INVALID_TOLERANCE')
        self.assert_error(srv.verify_fact('600519', '2025', 'cash', 1.0, tolerance='abc'),
                          'INVALID_TOLERANCE')
        self.assert_error(srv.verify_fact('600519', '2025', 'cash', 'abc'), 'INVALID_CLAIM')
        self.assert_error(srv.verify_fact('600519', '2025', 'not_exist', 1.0), 'METRIC_NOT_FOUND')
        self.assert_error(srv.verify_fact('60051', '2025', 'cash', 1.0), 'INVALID_CODE')

    # get_source_comparison
    def test_get_source_comparison_success(self):
        r = srv.get_source_comparison('601088', '2025', 'total_assets')
        self.assert_envelope(r)
        self.assertEqual(r['data']['metrics']['total_assets']['status'], 'restatement_material')
        self.assertEqual(r['evidence'][0]['provider'], 'sina')
        self.assertTrue(r['evidence'][0]['source_url'])
        self.assertEqual(r['quality']['status'], 'pass_with_restatement')

    def test_get_source_comparison_invalid_inputs(self):
        self.assert_error(srv.get_source_comparison('601088', '2025', 'not_exist'),
                          'SOURCE_METRIC_NOT_FOUND')
        self.assert_error(srv.get_source_comparison('../../../etc', '2025'),
                          'INVALID_CODE')
        self.assert_error(srv.get_source_comparison('601088', '2025',
                                                    announce_date='20260331'),
                          'INVALID_ANNOUNCE_DATE')

    # get_quality_report
    def test_get_quality_report_success(self):
        r = srv.get_quality_report('600519', '2025')
        self.assert_envelope(r)
        self.assertEqual(r['data']['counts']['fail'], 0)
        self.assertTrue(r['data']['structured_overlay'])
        self.assertIn('structured_status', r['quality'])
        self.assertEqual(r['quality']['status'], 'warning')

    def test_get_quality_report_invalid_inputs(self):
        self.assert_error(srv.get_quality_report('../../etc', '2025'), 'INVALID_CODE')
        self.assert_error(srv.get_quality_report('600519', '../2024'), 'INVALID_PERIOD')
        self.assert_error(srv.get_quality_report('600519', '2025',
                                                 announce_date='20260417'),
                          'INVALID_ANNOUNCE_DATE')

    def test_all_eight_tools_registered(self):
        tools = asyncio.run(srv.mcp.list_tools())
        by_name = {t.name: t for t in tools}
        self.assertEqual(set(by_name), {
            'list_companies', 'get_statement', 'get_ratio', 'get_evidence',
            'verify_fact', 'get_source_comparison', 'get_quality_report',
            'get_chain_status',
        })
        self.assertEqual(by_name['list_companies'].inputSchema['properties'], {})

    def test_all_eight_tools_expose_structured_output_schema(self):
        tools = asyncio.run(srv.mcp.list_tools())
        for tool in tools:
            with self.subTest(tool=tool.name):
                self.assertIsNotNone(tool.outputSchema)
                self.assertEqual(set(tool.outputSchema['properties']), {'result'})
        by_name = {t.name: t for t in tools}
        # list_companies 是零参数工具，也必须保留返回注解，否则 FastMCP 不返回 structuredContent。
        self.assertIn('list_companiesOutput', by_name['list_companies'].outputSchema['title'])


if __name__ == '__main__':
    unittest.main()
