# -*- coding: utf-8 -*-
"""数据目录解析回归：空值、相对/绝对路径、缺目录时的 CLI 与 MCP。"""

import io
import json
import os
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest.mock import patch

import fin_evidence.cli as cli
import fin_evidence.server as srv
from fin_evidence.paths import default_data_dir, repo_root, resolve_data_dir

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'


class TestDataPaths(unittest.TestCase):
    def test_empty_env_falls_back_to_default(self):
        with patch.dict(os.environ, {'FIN_EVIDENCE_DATA': ''}, clear=False):
            self.assertEqual(resolve_data_dir(None), default_data_dir())
            self.assertEqual(resolve_data_dir('   '), default_data_dir())
            self.assertNotEqual(default_data_dir(), Path.cwd())

    def test_relative_path_uses_repo_root_from_other_cwd(self):
        expected = repo_root() / 'data'
        with tempfile.TemporaryDirectory() as tmp:
            old = os.getcwd()
            os.chdir(tmp)
            try:
                self.assertEqual(resolve_data_dir('data'), expected)
                self.assertTrue(expected.is_dir())
            finally:
                os.chdir(old)

    def test_absolute_path_is_unchanged(self):
        absolute = DATA.resolve()
        self.assertEqual(resolve_data_dir(str(absolute)), absolute)

    def test_cli_list_missing_dir_returns_code_2_without_loading(self):
        missing = DATA / '__missing_for_paths__'
        out = io.StringIO()
        with patch.object(sys, 'argv', ['fin-evidence', '--data', str(missing), 'list']), \
                patch('fin_evidence.cli.list_datasets') as list_datasets, \
                redirect_stdout(out):
            code = cli.main()
        self.assertEqual(code, 2)
        report = json.loads(out.getvalue())
        self.assertEqual(report['error']['code'], 'DATA_DIR_NOT_FOUND')
        self.assertIsNone(report['data'])
        list_datasets.assert_not_called()

    def test_cli_relative_data_works_from_other_cwd(self):
        with tempfile.TemporaryDirectory() as tmp:
            old = os.getcwd()
            os.chdir(tmp)
            try:
                out = io.StringIO()
                with patch.object(sys, 'argv', ['fin-evidence', '--data', 'data', 'list']), \
                        redirect_stdout(out):
                    code = cli.main()
                self.assertEqual(code, 0)
                self.assertGreaterEqual(len(json.loads(out.getvalue())), 20)
            finally:
                os.chdir(old)

    def test_mcp_tools_missing_dir_return_data_dir_not_found(self):
        missing = DATA / '__missing_for_paths__'
        with patch.object(srv, 'BASE', missing):
            listed = srv.list_companies()
            self.assertEqual(listed['error']['code'], 'DATA_DIR_NOT_FOUND')
            self.assertIsNone(listed['data'])
            statement = srv.get_statement('600519', '2025')
            self.assertEqual(statement['error']['code'], 'DATA_DIR_NOT_FOUND')
            self.assertIsNone(statement['data'])
            evidence = srv.get_evidence('600519-2025-cash')
            self.assertEqual(evidence['error']['code'], 'DATA_DIR_NOT_FOUND')
            self.assertIsNone(evidence['data'])


if __name__ == '__main__':
    unittest.main()
