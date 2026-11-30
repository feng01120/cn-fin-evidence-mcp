# -*- coding: utf-8 -*-
"""校验本地审计日志的 SHA-256 哈希链。

默认要求每条记录都带 prev_hash / record_hash；T21 之前写入的旧格式记录
没有哈希，使用 --allow-legacy 时只把它们当作链前遗留前缀，不能校验其内容。
成功输出 status=pass 并退出 0；任一断链、字段篡改或格式错误退出 1，并给出
具体的 1-based 行号与字段路径。
"""
import argparse
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Dict

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from fin_evidence.store import (  # noqa: E402
    AUDIT_FIELDS, AUDIT_GENESIS, audit_record_hash,
)

HASH_RE = re.compile(r'^[0-9a-f]{64}$')


def default_path() -> Path:
    data_dir = os.environ.get('FIN_EVIDENCE_DATA')
    return (Path(data_dir) if data_dir else ROOT / 'data') / 'audit.jsonl'


def display_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT.resolve()))
    except ValueError:
        return str(path)


def fail(path: Path, line: int, reason: str, **extra) -> int:
    result = {
        'status': 'fail',
        'path': display_path(path),
        'line': line,
        'reason': reason,
        **extra,
    }
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 1


def verify(path: Path, allow_legacy: bool = False) -> int:
    if not path.exists():
        print(json.dumps({
            'status': 'pass',
            'path': display_path(path),
            'records': 0,
            'chain_records': 0,
            'legacy_records': 0,
            'missing': True,
        }, ensure_ascii=False, sort_keys=True))
        return 0

    lines = path.read_text(encoding='utf-8').splitlines()
    expected_prev = AUDIT_GENESIS
    records = 0
    chain_records = 0
    legacy_records = 0
    chain_started = False

    for line_no, line in enumerate(lines, 1):
        if not line.strip():
            continue
        records += 1
        try:
            record = json.loads(line)
        except json.JSONDecodeError as exc:
            return fail(path, line_no, 'INVALID_JSON', message=str(exc))
        if not isinstance(record, dict):
            return fail(path, line_no, 'RECORD_NOT_OBJECT')

        has_prev = 'prev_hash' in record
        has_hash = 'record_hash' in record
        if not has_prev and not has_hash:
            if chain_started:
                return fail(path, line_no, 'LEGACY_AFTER_CHAIN')
            if not allow_legacy:
                return fail(
                    path, line_no, 'LEGACY_RECORD',
                    message='T21 前旧记录无哈希；确认是迁移前本地日志时加 --allow-legacy',
                )
            legacy_records += 1
            continue
        if not has_prev or not has_hash:
            return fail(path, line_no, 'HASH_FIELDS_MISSING',
                        missing=[key for key in ('prev_hash', 'record_hash')
                                 if key not in record])

        extras = sorted(set(record) - AUDIT_FIELDS)
        missing = sorted(AUDIT_FIELDS - set(record))
        if extras or missing:
            return fail(path, line_no, 'UNEXPECTED_FIELD',
                        extra=extras, missing=missing)
        if not isinstance(record.get('args'), dict):
            return fail(path, line_no, 'ARGS_NOT_OBJECT')
        for key in ('prev_hash', 'record_hash'):
            if not isinstance(record.get(key), str) or not HASH_RE.fullmatch(record[key]):
                return fail(path, line_no, 'HASH_FORMAT', field=key)
        if record['prev_hash'] != expected_prev:
            return fail(path, line_no, 'PREV_HASH_MISMATCH',
                        expected=expected_prev, actual=record['prev_hash'])
        computed = audit_record_hash(record)
        if record['record_hash'] != computed:
            return fail(path, line_no, 'RECORD_HASH_MISMATCH',
                        field='record_hash', expected=computed,
                        actual=record['record_hash'])
        expected_prev = record['record_hash']
        chain_records += 1
        chain_started = True

    print(json.dumps({
        'status': 'pass',
        'path': display_path(path),
        'records': records,
        'chain_records': chain_records,
        'legacy_records': legacy_records,
        'legacy_prefix_allowed': bool(legacy_records),
    }, ensure_ascii=False, sort_keys=True))
    return 0


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='校验 data/audit.jsonl 的 SHA-256 哈希链')
    parser.add_argument('--path', default=str(default_path()), help='审计日志路径')
    parser.add_argument('--allow-legacy', action='store_true',
                        help='允许 T21 前无哈希的旧记录作为未校验前缀')
    args = parser.parse_args(argv)
    return verify(Path(args.path), allow_legacy=args.allow_legacy)


if __name__ == '__main__':
    raise SystemExit(main())
