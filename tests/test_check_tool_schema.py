# -*- coding: utf-8 -*-
"""工具 schema 快照检查器的回归测试。"""

import contextlib
import copy
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'check_tool_schema', ROOT / 'scripts' / 'check_tool_schema.py')
check_tool_schema = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check_tool_schema)


def run_main(args):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = check_tool_schema.main(args)
    return code, output.getvalue()


class TestCheckToolSchema(unittest.TestCase):
    def test_repository_snapshot_matches_current_tools(self):
        code, output = run_main([])
        self.assertEqual(code, 0, output)
        self.assertIn('"status": "pass"', output)
        actual = check_tool_schema.collect_tools()
        self.assertEqual(len(actual), 8)
        self.assertEqual([tool['name'] for tool in actual],
                         sorted(tool['name'] for tool in actual))

    def test_missing_tool_exits_one_and_names_tool(self):
        actual = [tool for tool in check_tool_schema.collect_tools()
                  if tool['name'] != 'list_companies']
        with mock.patch.object(check_tool_schema, 'collect_tools', return_value=actual):
            code, output = run_main([])
        self.assertEqual(code, 1, output)
        self.assertIn('TOOL_MISSING: list_companies', output)

    def test_input_schema_drift_exits_one_and_names_field(self):
        document = check_tool_schema.load_snapshot(check_tool_schema.DEFAULT_SNAPSHOT)
        document = copy.deepcopy(document)
        target = next(tool for tool in document['tools'] if tool['name'] == 'get_statement')
        target['input_schema']['properties']['limit']['title'] = 'ChangedLimit'
        with tempfile.TemporaryDirectory() as td:
            snapshot = Path(td) / 'tool_schema.json'
            snapshot.write_text(json.dumps(document, ensure_ascii=False), encoding='utf-8')
            code, output = run_main(['--snapshot', str(snapshot)])
        self.assertEqual(code, 1, output)
        self.assertIn(
            'SCHEMA_DRIFT: get_statement input_schema.properties.limit.title',
            output,
        )


if __name__ == '__main__':
    unittest.main()
