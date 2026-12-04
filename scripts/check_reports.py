#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""检查审计、验收与逐数据集重建报告的关键计数是否一致。"""
import argparse
import json
import sys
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
    """读取对象报告；缺失或非法 JSON 返回错误文本，不抛异常。"""
    if not path.is_file():
        return None, 'REPORT_MISSING: %s' % path
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        return None, 'REPORT_INVALID: %s: %s' % (path, exc)
    if not isinstance(value, dict):
        return None, 'REPORT_INVALID: %s: top-level must be an object' % path
    return value, ''


def read_json_array(path: Path):
    """读取数组报告；重建报告按数据集逐条记录，不是对象。"""
    if not path.is_file():
        return None, 'REPORT_MISSING: %s' % path
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        return None, 'REPORT_INVALID: %s: %s' % (path, exc)
    if not isinstance(value, list):
        return None, 'REPORT_INVALID: %s: top-level must be an array' % path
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
    """逐项比较两份对象报告，返回 (checks, mismatches)。"""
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


def _year(value):
    """把重建报告的 year 与数据集的 period/report_date 统一为四位年份。"""
    text = str(value or '').strip()
    return text[:4] if text[:4].isdigit() else ''


def _dataset_key(code, year):
    return '%s/%s' % (code, year)


def _read_json_array_count(path: Path):
    """返回数组条数；文件缺失或不是数组时抛 ValueError。"""
    if not path.is_file():
        raise ValueError('MISSING %s' % path.name)
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        raise ValueError('INVALID %s: %s' % (path.name, exc))
    if not isinstance(value, list):
        raise ValueError('INVALID %s: top-level must be an array' % path.name)
    return len(value)


def scan_current_datasets(data_dir: Path):
    """按 list_datasets 的去重结果读取当前数据集的路径与 facts/rows 条数。"""
    data_dir = Path(data_dir)
    src_dir = ROOT / 'src'
    if str(src_dir) not in sys.path:
        sys.path.insert(0, str(src_dir))
    from fin_evidence.store import DatasetInvalidError, list_datasets

    try:
        items = list_datasets(data_dir)
    except DatasetInvalidError as exc:
        return None, 'CURRENT_DATA_INVALID: %s' % exc

    records = {}
    for item in items:
        code = str(item.get('code') or '').strip()
        year = _year(item.get('report_date') or item.get('period'))
        if not code or not year:
            return None, 'CURRENT_DATA_INVALID: dataset without code/year: %s' % item.get('path')
        path = Path(item['path'])
        try:
            fact_count = _read_json_array_count(path / 'facts.json')
            row_count = _read_json_array_count(path / 'rows.json')
        except ValueError as exc:
            return None, 'CURRENT_DATA_INVALID: %s/%s: %s' % (code, year, exc)
        key = _dataset_key(code, year)
        if key in records:
            return None, 'CURRENT_DATA_INVALID: duplicate dataset key: %s' % key
        records[key] = {
            'code': code,
            'year': year,
            'path': str(path.resolve()),
            'fact_count': fact_count,
            'row_count': row_count,
            'quality_gate': item.get('quality_gate') or '',
        }
    return records, ''


def _resolve_report_path(raw, data_dir: Path):
    """把重建报告的 dataset 字段解析为绝对路径，兼容 data/ 前缀与自定义目录。"""
    path = Path(str(raw or ''))
    if path.is_absolute():
        return path.resolve()
    for candidate in (data_dir / path, ROOT / path):
        if candidate.exists():
            return candidate.resolve()
    return (data_dir / path).resolve()


def _drift(key, reason, field=None, expected=None, actual=None, detail=None):
    item = {'check': 'rebuild', 'ok': False, 'reason': reason, 'dataset': key}
    if field is not None:
        item['field'] = field
    if expected is not None:
        item['expected'] = expected
    if actual is not None:
        item['actual'] = actual
    if detail:
        item['detail'] = detail
    return item


def compare_rebuild(report, current, data_dir=DATA):
    """逐条比较重建报告与当前数据集，返回 (summary, mismatches)。"""
    mismatches = []
    seen = set()
    report_facts = 0
    report_rows = 0

    if not isinstance(report, list):
        return ({}, [_drift('-', 'REBUILD_NOT_ARRAY')])

    for index, item in enumerate(report, 1):
        if not isinstance(item, dict):
            mismatches.append(_drift('record#%d' % index, 'REBUILD_RECORD_NOT_OBJECT'))
            continue
        code = str(item.get('code') or '').strip()
        year = _year(item.get('year'))
        if not code or not year:
            mismatches.append(_drift('record#%d' % index, 'REBUILD_KEY_INVALID'))
            continue
        key = _dataset_key(code, year)
        if key in seen:
            mismatches.append(_drift(key, 'REBUILD_DUPLICATE_KEY'))
            continue
        seen.add(key)

        quality = item.get('quality_gate')
        if quality != 'pass':
            mismatches.append(_drift(key, 'REBUILD_QUALITY_GATE',
                                     field='quality_gate', expected='pass', actual=quality))

        actual = current.get(key)
        if actual is None:
            mismatches.append(_drift(key, 'REBUILD_DATASET_MISSING',
                                     detail='当前数据集中不存在该 code/year'))
            continue

        dataset = item.get('dataset')
        if not isinstance(dataset, str) or not dataset.strip():
            mismatches.append(_drift(key, 'REBUILD_DATASET_PATH_EMPTY',
                                     field='dataset'))
        else:
            reported_path = _resolve_report_path(dataset, Path(data_dir))
            actual_path = Path(actual['path']).resolve()
            if reported_path != actual_path:
                mismatches.append(_drift(key, 'REBUILD_DATASET_PATH_MISMATCH',
                                         field='dataset', expected=str(actual_path),
                                         actual=str(reported_path)))

        fact_count = item.get('fact_count')
        row_count = item.get('row_count')
        if not _is_count(fact_count):
            mismatches.append(_drift(key, 'REBUILD_FACT_COUNT_NOT_COUNT',
                                     field='fact_count', actual=fact_count))
        else:
            report_facts += fact_count
            if fact_count != actual['fact_count']:
                mismatches.append(_drift(key, 'REBUILD_FACT_COUNT_DRIFT',
                                         field='fact_count', expected=actual['fact_count'],
                                         actual=fact_count))

        if not _is_count(row_count):
            mismatches.append(_drift(key, 'REBUILD_ROW_COUNT_NOT_COUNT',
                                     field='row_count', actual=row_count))
        else:
            report_rows += row_count
            if row_count != actual['row_count']:
                mismatches.append(_drift(key, 'REBUILD_ROW_COUNT_DRIFT',
                                         field='row_count', expected=actual['row_count'],
                                         actual=row_count))

    extra = sorted(set(current) - seen)
    for key in extra:
        mismatches.append(_drift(key, 'REBUILD_EXTRA_DATASET',
                                 detail='当前数据集未出现在重建报告中'))

    current_facts = sum(item['fact_count'] for item in current.values())
    current_rows = sum(item['row_count'] for item in current.values())
    summary = {
        'records': len(report),
        'current_datasets': len(current),
        'facts_total': report_facts,
        'rows_total': report_rows,
        'current_facts_total': current_facts,
        'current_rows_total': current_rows,
        'missing_datasets': sorted(set(current) - seen),
        'extra_datasets': extra,
    }
    if report_facts != current_facts:
        mismatches.append(_drift('-', 'REBUILD_FACT_TOTAL_DRIFT',
                                 expected=current_facts, actual=report_facts))
    if report_rows != current_rows:
        mismatches.append(_drift('-', 'REBUILD_ROW_TOTAL_DRIFT',
                                 expected=current_rows, actual=report_rows))
    return summary, mismatches


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--data', default=str(DATA), metavar='DIR',
                        help='包含 audit/acceptance/rebuild 报告的目录')
    args = parser.parse_args(argv)

    data_dir = Path(args.data)
    audit_path = data_dir / 'audit_report.json'
    acceptance_path = data_dir / 'acceptance_report.json'
    rebuild_path = data_dir / 'rebuild_report.json'
    audit, audit_error = read_json(audit_path)
    acceptance, acceptance_error = read_json(acceptance_path)
    rebuild, rebuild_error = read_json_array(rebuild_path)

    checks = []
    mismatches = []
    for error in (audit_error, acceptance_error, rebuild_error):
        if error:
            mismatches.append({'check': 'report', 'ok': False, 'reason': error})

    if audit is not None and acceptance is not None:
        counts, drift = compare_reports(audit, acceptance)
        checks.extend(counts)
        mismatches.extend(drift)

    rebuild_summary = {}
    if rebuild is not None:
        current, current_error = scan_current_datasets(data_dir)
        if current_error:
            mismatches.append({'check': 'rebuild', 'ok': False,
                               'reason': current_error})
        else:
            rebuild_summary, rebuild_mismatches = compare_rebuild(
                rebuild, current, data_dir=data_dir)
            mismatches.extend(rebuild_mismatches)

    result = {
        'status': 'pass' if not mismatches else 'fail',
        'audit_report': str(audit_path),
        'acceptance_report': str(acceptance_path),
        'rebuild_report': str(rebuild_path),
        'checks': checks,
        'rebuild': rebuild_summary,
        'mismatches': mismatches,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['status'] == 'pass' else 1


if __name__ == '__main__':
    raise SystemExit(main())
