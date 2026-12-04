# -*- coding: utf-8 -*-
"""内置 `fin-evidence audit verify` 的正常、篡改、断链与 legacy 参数测试。"""

import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import fin_evidence.cli as cli
from fin_evidence import store


def append_records(base: Path, count: int = 3):
    for index in range(1, count + 1):
        store.append_audit(base, {
            'tool': 'get_statement',
            'args': {'stock_code': '600519', 'period': '2025'},
            'status': 'ok' if index < count else 'error',
        })


def read_records(path: Path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]


def write_records(path: Path, records):
    path.write_text('\n'.join(json.dumps(record, ensure_ascii=False)
                              for record in records) + '\n', encoding='utf-8')


class TestAuditCli(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name) / 'data'
        self.base.mkdir()
        self.path = self.base / 'audit.jsonl'

    def tearDown(self):
        self.tmp.cleanup()

    def run_cli(self, *args):
        output = io.StringIO()
        with patch.object(sys, 'argv', ['fin-evidence', *args]), \
                contextlib.redirect_stdout(output):
            code = cli.main()
        return code, json.loads(output.getvalue())

    def test_valid_chain_with_explicit_path_returns_zero_and_counts(self):
        append_records(self.base, 3)
        code, result = self.run_cli(
            '--data', str(self.base), 'audit', 'verify', '--path', str(self.path))
        self.assertEqual(code, 0)
        self.assertEqual(result['status'], 'pass')
        self.assertEqual(result['records'], 3)
        self.assertEqual(result['chain_records'], 3)
        self.assertEqual(result['legacy_records'], 0)
        self.assertEqual(Path(result['path']), self.path.resolve())

    def test_default_path_uses_data_dir_audit_log(self):
        append_records(self.base, 2)
        code, result = self.run_cli('--data', str(self.base), 'audit', 'verify')
        self.assertEqual(code, 0)
        self.assertEqual(result['records'], 2)
        self.assertEqual(result['chain_records'], 2)
        self.assertEqual(Path(result['path']), self.path.resolve())

    def test_missing_audit_log_passes_with_zero_counts(self):
        code, result = self.run_cli('--data', str(self.base), 'audit', 'verify')
        self.assertEqual(code, 0)
        self.assertTrue(result['missing'])
        self.assertEqual(result['records'], 0)
        self.assertEqual(result['chain_records'], 0)
        self.assertEqual(result['legacy_records'], 0)

    def test_field_tamper_returns_one_with_record_hash_mismatch(self):
        append_records(self.base, 3)
        records = read_records(self.path)
        records[1]['status'] = 'tampered'
        write_records(self.path, records)
        code, result = self.run_cli('--data', str(self.base), 'audit', 'verify')
        self.assertEqual(code, 1)
        self.assertEqual(result['status'], 'fail')
        self.assertEqual(result['reason'], 'RECORD_HASH_MISMATCH')
        self.assertEqual(result['line'], 2)
        self.assertEqual(result['field'], 'record_hash')

    def test_deleting_middle_record_returns_one_with_prev_hash_mismatch(self):
        append_records(self.base, 3)
        records = read_records(self.path)
        deleted_hash = records[1]['record_hash']
        del records[1]
        write_records(self.path, records)
        code, result = self.run_cli('--data', str(self.base), 'audit', 'verify')
        self.assertEqual(code, 1)
        self.assertEqual(result['reason'], 'PREV_HASH_MISMATCH')
        self.assertEqual(result['line'], 2)
        self.assertEqual(result['actual'], deleted_hash)

    def test_legacy_prefix_requires_allow_and_is_counted(self):
        legacy = {
            'time': '2026-11-24T16:53:44+08:00', 'tool': 'list_companies',
            'args': {}, 'status': 'ok', 'evidence': [],
        }
        write_records(self.path, [legacy])
        append_records(self.base, 1)
        records = read_records(self.path)
        self.assertEqual(records[1]['prev_hash'], store.AUDIT_GENESIS)

        code, result = self.run_cli('--data', str(self.base), 'audit', 'verify')
        self.assertEqual(code, 1)
        self.assertEqual(result['reason'], 'LEGACY_RECORD')
        self.assertEqual(result['line'], 1)

        code, result = self.run_cli(
            '--data', str(self.base), 'audit', 'verify', '--allow-legacy')
        self.assertEqual(code, 0)
        self.assertEqual(result['records'], 2)
        self.assertEqual(result['legacy_records'], 1)
        self.assertEqual(result['chain_records'], 1)


if __name__ == '__main__':
    unittest.main()
