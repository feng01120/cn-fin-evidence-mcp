#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""检查数据审计报告与 20 条证据验收报告的关键计数是否一致。"""
import argparse
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'

# (检查项, 审计报告字段路径, 验收报告字段路径)
COUNT_PAIRS = (
    ('companies', ('companies',), ('companies',)),
    ('datasets', ('datasets',), ('datasets',)),
    ('error_count', ('error_count',), ('row_audit', 'error_count')),
    ('warning_count', ('warning_count',), ('row_audit', 'warning_count')),
    ('hard_checks.total', ('hard_checks', 'total'), ('hard_checks', 'total')),
    ('hard_checks.pass', ('hard_checks', 'pass'), ('hard_checks', 'pass')),
)


def read_json(path: Path):
    """读取报告；缺失或非法 JSON 返回错误文本，不抛异常。"""
    if not path.is_file():
        return None, 'REPORT_MISSING: %s' % path
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        return None, 'REPORT_INVALID: %s: %s' % (path, exc)
    if not isinstance(value, dict):
        return None, 'REPORT_INVALID: %s: top-level must be an object' % path
    return value, ''


def get_value(report, keys):
    """按字段路径取计数；缺失时抛 KeyError，路径错误由调用方记录。"""
    value = report
    for key in keys:
        if not isinstance(value, dict) or key not in value:
            raise KeyError('.'.join(keys))
        value = value[key]
    return value


def _is_count(value):
    return isinstance(value, int) and not isinstance(value, bool) and value >= 0


def compare_reports(audit, acceptance):
    """逐项比较两份报告，返回 (checks, mismatches)。"""
    checks = []
    mismatches = []
    for name, audit_keys, acceptance_keys in COUNT_PAIRS:
        row = {'check': name, 'ok': True}
        try:
            audit_value = get_value(audit, audit_keys)
            acceptance_value = get_value(acceptance, acceptance_keys)
        except KeyError as exc:
            row.update({'ok': False, 'reason': 'MISSING_FIELD',
                        'field': str(exc.args[0])})
            checks.append(row)
            mismatches.append(row.copy())
            continue
        row.update({'audit': audit_value, 'acceptance': acceptance_value})
        if not _is_count(audit_value) or not _is_count(acceptance_value):
            row.update({'ok': False, 'reason': 'NOT_COUNT'})
        elif audit_value != acceptance_value:
            row.update({'ok': False, 'reason': 'COUNT_DRIFT',
                        'delta': acceptance_value - audit_value})
        checks.append(row)
        if not row['ok']:
            mismatches.append(row.copy())
    return checks, mismatches


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', default=str(DATA), metavar='DIR',
                        help='包含 audit_report.json 与 acceptance_report.json 的目录')
    args = parser.parse_args(argv)

    data_dir = Path(args.data)
    audit_path = data_dir / 'audit_report.json'
    acceptance_path = data_dir / 'acceptance_report.json'
    audit, audit_error = read_json(audit_path)
    acceptance, acceptance_error = read_json(acceptance_path)

    checks = []
    mismatches = []
    for error in (audit_error, acceptance_error):
        if error:
            mismatches.append({'check': 'report', 'ok': False, 'reason': error})

    if audit is not None and acceptance is not None:
        counts, drift = compare_reports(audit, acceptance)
        checks.extend(counts)
        mismatches.extend(drift)

    result = {
        'status': 'pass' if not mismatches else 'fail',
        'audit_report': str(audit_path),
        'acceptance_report': str(acceptance_path),
        'checks': checks,
        'mismatches': mismatches,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['status'] == 'pass' else 1


if __name__ == '__main__':
    raise SystemExit(main())
