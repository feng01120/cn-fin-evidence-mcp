# -*- coding: utf-8 -*-
"""审计日志哈希链与 verify_audit_log.py 的回归测试。"""
import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'verify_audit_log', ROOT / 'scripts' / 'verify_audit_log.py')
verify_audit_log = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verify_audit_log)

from fin_evidence import store  # noqa: E402


def append_records(base: Path, count: int = 3):
    for index in range(1, count + 1):
        store.append_audit(base, {
            'tool': 'get_statement',
            'args': {'stock_code': '600519', 'period': '2025',
                     'ratio': '毛利率', 'items': '货币资金, 应收账款'},
            'status': 'ok' if index < count else 'error',
        })


def read_records(path: Path):
    return [json.loads(line) for line in path.read_text(encoding='utf-8').splitlines()]


def write_records(path: Path, records):
    path.write_text('\n'.join(json.dumps(record, ensure_ascii=False)
                              for record in records) + '\n', encoding='utf-8')


def run_verifier(path: Path, *args):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = verify_audit_log.main(['--path', str(path), *args])
    return code, json.loads(output.getvalue())


class TestVerifyAuditLog(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.base = Path(self.tmp.name) / 'data'
        self.base.mkdir()
        self.path = self.base / 'audit.jsonl'

    def tearDown(self):
        self.tmp.cleanup()

    def test_normal_chain_passes_and_links_prev_hash(self):
        append_records(self.base, 3)
        records = read_records(self.path)
        self.assertEqual(len(records), 3)
        self.assertEqual(records[0]['prev_hash'], store.AUDIT_GENESIS)
        for previous, current in zip(records, records[1:]):
            self.assertEqual(current['prev_hash'], previous['record_hash'])
        code, result = run_verifier(self.path)
        self.assertEqual(code, 0)
        self.assertEqual(result['status'], 'pass')
        self.assertEqual(result['chain_records'], 3)
        self.assertEqual(result['legacy_records'], 0)

    def test_field_tamper_fails_with_record_hash_mismatch(self):
        append_records(self.base, 3)
        records = read_records(self.path)
        records[1]['status'] = 'tampered'
        write_records(self.path, records)
        code, result = run_verifier(self.path)
        self.assertEqual(code, 1)
        self.assertEqual(result['reason'], 'RECORD_HASH_MISMATCH')
        self.assertEqual(result['line'], 2)
        self.assertEqual(result['field'], 'record_hash')

    def test_deleting_middle_record_fails_with_prev_hash_mismatch(self):
        append_records(self.base, 3)
        records = read_records(self.path)
        deleted_hash = records[1]['record_hash']
        del records[1]
        write_records(self.path, records)
        code, result = run_verifier(self.path)
        self.assertEqual(code, 1)
        self.assertEqual(result['reason'], 'PREV_HASH_MISMATCH')
        self.assertEqual(result['line'], 2)
        self.assertEqual(result['actual'], deleted_hash)

    def test_legacy_prefix_requires_explicit_allow_and_is_not_hashed(self):
        legacy = {
            'time': '2026-11-24T16:53:44+08:00', 'tool': 'list_companies',
            'args': {}, 'status': 'ok', 'evidence': [],
        }
        write_records(self.path, [legacy])
        append_records(self.base, 1)
        records = read_records(self.path)
        self.assertEqual(records[1]['prev_hash'], store.AUDIT_GENESIS)

        code, result = run_verifier(self.path)
        self.assertEqual(code, 1)
        self.assertEqual(result['reason'], 'LEGACY_RECORD')
        self.assertEqual(result['line'], 1)

        code, result = run_verifier(self.path, '--allow-legacy')
        self.assertEqual(code, 0)
        self.assertEqual(result['legacy_records'], 1)
        self.assertEqual(result['chain_records'], 1)


if __name__ == '__main__':
    unittest.main()
