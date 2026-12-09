# -*- coding: utf-8 -*-
"""审计日志 SHA-256 哈希链校验，供内置 CLI 与仓库脚本共用。"""

import json
import re
from pathlib import Path
from typing import Any, Dict

from .paths import repo_root
from .store import AUDIT_GENESIS, audit_record_hash

HASH_RE = re.compile(r'^[0-9a-f]{64}$')
LOCAL_FIELDS = frozenset({'time', 'tool', 'args', 'status', 'prev_hash', 'record_hash'})
REMOTE_FIELDS = frozenset({'seq', 'prev', 'hash', 'alg', 'record'})
ALLOWED_FIELDS = LOCAL_FIELDS | REMOTE_FIELDS


def display_path(path: Path) -> str:
    """仓库内路径显示为相对路径，仓库外保留绝对路径。"""
    try:
        return str(Path(path).resolve().relative_to(repo_root().resolve()))
    except ValueError:
        return str(path)


def _fail(path: Path, line: int, reason: str, **extra: Any) -> Dict[str, Any]:
    return {
        'status': 'fail',
        'path': display_path(path),
        'line': line,
        'reason': reason,
        **extra,
    }


def verify_file(path: Path, allow_legacy: bool = False) -> Dict[str, Any]:
    """校验审计日志并返回结果字典，不负责打印。

    默认要求每条记录都带 prev_hash / record_hash；T21 之前写入的旧格式记录
    没有哈希，allow_legacy=True 时只把它们当作链前遗留前缀，不校验其内容。
    """
    path = Path(path)
    if not path.exists():
        return {
            'status': 'pass',
            'path': display_path(path),
            'records': 0,
            'chain_records': 0,
            'legacy_records': 0,
            'missing': True,
        }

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
            return _fail(path, line_no, 'INVALID_JSON', message=str(exc))
        if not isinstance(record, dict):
            return _fail(path, line_no, 'RECORD_NOT_OBJECT')

        has_prev = 'prev_hash' in record
        has_hash = 'record_hash' in record
        if not has_prev and not has_hash:
            if chain_started:
                return _fail(path, line_no, 'LEGACY_AFTER_CHAIN')
            if not allow_legacy:
                return _fail(
                    path, line_no, 'LEGACY_RECORD',
                    message='T21 前旧记录无哈希；确认是迁移前本地日志时加 --allow-legacy',
                )
            legacy_records += 1
            continue
        if not has_prev or not has_hash:
            return _fail(path, line_no, 'HASH_FIELDS_MISSING',
                         missing=[key for key in ('prev_hash', 'record_hash')
                                  if key not in record])

        extras = sorted(set(record) - ALLOWED_FIELDS)
        missing = sorted(LOCAL_FIELDS - set(record))
        if extras or missing:
            return _fail(path, line_no, 'UNEXPECTED_FIELD',
                         extra=extras, missing=missing)
        if not isinstance(record.get('args'), dict):
            return _fail(path, line_no, 'ARGS_NOT_OBJECT')
        for key in ('prev_hash', 'record_hash'):
            if not isinstance(record.get(key), str) or not HASH_RE.fullmatch(record[key]):
                return _fail(path, line_no, 'HASH_FORMAT', field=key)
        if record['prev_hash'] != expected_prev:
            return _fail(path, line_no, 'PREV_HASH_MISMATCH',
                         expected=expected_prev, actual=record['prev_hash'])
        computed = audit_record_hash(record)
        if record['record_hash'] != computed:
            return _fail(path, line_no, 'RECORD_HASH_MISMATCH',
                         field='record_hash', expected=computed,
                         actual=record['record_hash'])
        expected_prev = record['record_hash']
        chain_records += 1
        chain_started = True

    return {
        'status': 'pass',
        'path': display_path(path),
        'records': records,
        'chain_records': chain_records,
        'legacy_records': legacy_records,
        'legacy_prefix_allowed': bool(legacy_records),
    }


def verify(path: Path, allow_legacy: bool = False) -> int:
    """校验并输出单行 JSON；有效链退出 0，断链或篡改退出 1。"""
    result = verify_file(path, allow_legacy=allow_legacy)
    print(json.dumps(result, ensure_ascii=False, sort_keys=True))
    return 0 if result['status'] == 'pass' else 1
