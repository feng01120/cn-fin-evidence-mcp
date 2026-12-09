# -*- coding: utf-8 -*-
"""MCP stdio 冒烟脚本自身的失败路径测试。"""

import importlib.util
import io
import sys
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('smoke_mcp', ROOT / 'scripts' / 'smoke_mcp.py')
smoke = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(smoke)


class TestSmokeMcp(unittest.TestCase):
    def test_envelope_requires_structured_content(self):
        with self.assertRaises(smoke.SmokeError) as raised:
            smoke.envelope('list_companies', {
                'content': [{'type': 'text', 'text': '{"data": []}'}],
                'isError': False,
            })
        self.assertEqual(raised.exception.tool, 'list_companies')
        self.assertIn('structuredContent', raised.exception.message)

    def test_error_code_requires_null_data_and_empty_evidence(self):
        wrapped = {'result': {
            'data': None, 'evidence': [], 'meta': {},
            'quality': {'status': 'fail'}, 'error': {'code': 'INVALID_CODE'},
        }}
        self.assertEqual(smoke.error_code('get_statement',
                                          {'structuredContent': wrapped}), 'INVALID_CODE')
        for payload in (
            {'data': {'x': 1}, 'evidence': [], 'meta': {},
             'quality': {'status': 'fail'}, 'error': {'code': 'INVALID_CODE'}},
            {'data': None, 'evidence': [{'page': 1}], 'meta': {},
             'quality': {'status': 'fail'}, 'error': {'code': 'INVALID_CODE'}},
        ):
            with self.subTest(payload=payload):
                with self.assertRaises(smoke.SmokeError) as raised:
                    smoke.error_code('get_statement',
                                     {'structuredContent': {'result': payload}})
                self.assertEqual(raised.exception.tool, 'get_statement')

    def test_tool_set_reports_missing_and_extra_tools(self):
        with self.assertRaises(smoke.SmokeError) as missing:
            smoke.check_tool_names(list(smoke.EXPECTED_TOOLS[:-1]))
        self.assertIn(smoke.EXPECTED_TOOLS[-1], missing.exception.message)
        with self.assertRaises(smoke.SmokeError) as extra:
            smoke.check_tool_names(list(smoke.EXPECTED_TOOLS) + ['extra_tool'])
        self.assertIn('extra_tool', extra.exception.message)

    def test_jsonrpc_error_names_tool(self):
        response = {'jsonrpc': '2.0', 'id': 7,
                    'error': {'code': -32601, 'message': 'Method not found'}}
        with mock.patch.object(smoke, 'send'), \
                mock.patch.object(smoke, 'read_one', return_value=response):
            with self.assertRaises(smoke.SmokeError) as raised:
                smoke.call(object(), 7, 'tools/call', {}, tool='verify_fact')
        self.assertEqual(raised.exception.tool, 'verify_fact')
        self.assertIn('JSON-RPC error', raised.exception.message)

    def test_unknown_method_must_return_error(self):
        response = {'jsonrpc': '2.0', 'id': 2,
                    'error': {'code': -32602, 'message': 'Invalid request parameters'}}
        with mock.patch.object(smoke, 'send'), \
                mock.patch.object(smoke, 'read_one', return_value=response):
            result = smoke.call_error(object(), 2, 'debug/unknown', tool='unknown_method')
        self.assertEqual(result['kind'], 'jsonrpc_error')
        self.assertEqual(result['code'], -32602)

        with mock.patch.object(smoke, 'send'), \
                mock.patch.object(smoke, 'read_one', return_value={'id': 2, 'result': {}}):
            with self.assertRaises(smoke.SmokeError) as raised:
                smoke.call_error(object(), 2, 'debug/unknown', tool='unknown_method')
        self.assertEqual(raised.exception.tool, 'unknown_method')
        self.assertIn('期望 JSON-RPC error', raised.exception.message)

    def test_malformed_json_must_emit_error_notification(self):
        notification = {
            'method': 'notifications/message',
            'params': {'level': 'error', 'logger': 'mcp.server.exception_handler',
                       'data': 'Internal Server Error'},
            'jsonrpc': '2.0',
        }
        result = smoke.parse_protocol_error(notification, tool='malformed_json')
        self.assertEqual(result['kind'], 'error_notification')
        self.assertIn('Internal Server Error', result['message'])

        with self.assertRaises(smoke.SmokeError) as raised:
            smoke.parse_protocol_error({'jsonrpc': '2.0', 'id': 4, 'result': {}},
                                       tool='malformed_json')
        self.assertEqual(raised.exception.tool, 'malformed_json')

    def test_bad_tool_arguments_require_is_error(self):
        result = {'isError': True, 'content': [{
            'type': 'text',
            'text': 'Error executing tool get_statement: validation error',
        }]}
        marker = smoke.check_tool_parse_error('get_statement', result)
        self.assertEqual(marker['kind'], 'is_error')
        with self.assertRaises(smoke.SmokeError) as raised:
            smoke.check_tool_parse_error('get_statement', {'isError': False})
        self.assertEqual(raised.exception.tool, 'get_statement')

    def test_main_returns_nonzero_and_names_tool(self):
        with mock.patch.object(smoke, 'run',
                               side_effect=smoke.SmokeError('get_ratio', 'boom')), \
                mock.patch.object(sys, 'argv', ['smoke_mcp.py']):
            stderr = io.StringIO()
            with redirect_stderr(stderr):
                code = smoke.main()
        self.assertEqual(code, 1)
        self.assertIn('[get_ratio]', stderr.getvalue())


if __name__ == '__main__':
    unittest.main()
