#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""核心证据黄金基准集：用固定案例守住六元组与拒答契约。

默认读取 `benchmark/evidence_cases.json`，逐个调用真实的 MCP 工具函数，
把结果写到 `data/benchmark_report.json`。任何预期错误码、页码、质量状态
或其他字段不一致时退出 1，并指出具体 case id 与字段路径。

用法：
    python3 scripts/run_evidence_benchmark.py
    python3 scripts/run_evidence_benchmark.py --cases benchmark/evidence_cases.json \
        --output data/benchmark_report.json
"""
import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

DEFAULT_CASES = ROOT / 'benchmark' / 'evidence_cases.json'
DEFAULT_DATA = ROOT / 'data'
DEFAULT_OUTPUT = DEFAULT_DATA / 'benchmark_report.json'
SCHEMA_VERSION = 1
TOOLS = (
    'list_companies', 'get_statement', 'get_ratio', 'get_evidence',
    'verify_fact', 'get_source_comparison', 'get_quality_report',
)
BLOCKS = ('data', 'evidence', 'meta', 'quality')
_SEGMENT_RE = re.compile(r'^(.*?)((?:\[\d+\])*)$')
_INDEX_RE = re.compile(r'\[(\d+)\]')


class BenchmarkError(RuntimeError):
    """基准集文件或执行环境错误。"""


def resolve_path(value: Any, path: str) -> Tuple[bool, Any]:
    """按 `data.items[0].page` / `evidence.length` 这类路径取值。"""
    current = value
    for segment in path.split('.'):
        match = _SEGMENT_RE.match(segment)
        if not match:
            return False, None
        name, indexes = match.groups()
        if name:
            if name == 'length' and isinstance(current, (list, dict)):
                current = len(current)
            elif isinstance(current, dict) and name in current:
                current = current[name]
            else:
                return False, None
        for raw_index in _INDEX_RE.findall(indexes):
            index = int(raw_index)
            if not isinstance(current, list) or index >= len(current):
                return False, None
            current = current[index]
    return True, current


def _same_value(expected: Any, actual: Any) -> bool:
    """严格区分 bool 与数字，避免 True == 1 的误通过。"""
    if isinstance(expected, bool) != isinstance(actual, bool):
        return False
    return expected == actual


def load_cases(path: Path) -> List[Dict[str, Any]]:
    """读取并校验固定案例；结构错误抛出 BenchmarkError。"""
    path = Path(path)
    try:
        document = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        raise BenchmarkError('CASES_MISSING: %s' % path)
    except json.JSONDecodeError as exc:
        raise BenchmarkError('CASES_JSON_INVALID: %s: %s' % (path, exc))
    if not isinstance(document, dict):
        raise BenchmarkError('CASES_ROOT_NOT_OBJECT')
    if document.get('schema_version') != SCHEMA_VERSION:
        raise BenchmarkError('CASES_VERSION_INVALID: 期望 %d' % SCHEMA_VERSION)
    cases = document.get('cases')
    if not isinstance(cases, list) or not cases:
        raise BenchmarkError('CASES_EMPTY')
    seen = set()
    for index, case in enumerate(cases, 1):
        if not isinstance(case, dict):
            raise BenchmarkError('CASE_NOT_OBJECT: 第 %d 个案例' % index)
        case_id = case.get('id')
        if not isinstance(case_id, str) or not case_id:
            raise BenchmarkError('CASE_ID_MISSING: 第 %d 个案例' % index)
        if case_id in seen:
            raise BenchmarkError('CASE_ID_DUPLICATE: %s' % case_id)
        seen.add(case_id)
        if case.get('tool') not in TOOLS:
            raise BenchmarkError('CASE_TOOL_INVALID: %s' % case_id)
        if not isinstance(case.get('args', {}), dict):
            raise BenchmarkError('CASE_ARGS_INVALID: %s' % case_id)
        expect = case.get('expect')
        if not isinstance(expect, dict) or not expect:
            raise BenchmarkError('CASE_EXPECT_INVALID: %s' % case_id)
        flags = case.get('flags', [])
        if not isinstance(flags, list) or any(not isinstance(flag, str) for flag in flags):
            raise BenchmarkError('CASE_FLAGS_INVALID: %s' % case_id)
    return cases


def _load_server(data_dir: Path):
    import fin_evidence.server as server  # 延迟导入，确保 --data 先生效
    server.BASE = Path(data_dir).resolve()
    return server


def run_case(case: Dict[str, Any], server: Any) -> Dict[str, Any]:
    """执行一个案例并逐项比较期望字段。"""
    case_id = case['id']
    tool = case['tool']
    args = case.get('args') or {}
    checks = []
    try:
        result = getattr(server, tool)(**args)
    except Exception as exc:  # 工具崩溃必须带 case id 返回，而不是中断整个基准
        return {
            'id': case_id,
            'tool': tool,
            'status': 'fail',
            'checks': [{'path': '<exception>', 'ok': False,
                        'expected': 'no exception',
                        'actual': '%s: %s' % (type(exc).__name__, exc)}],
            'mismatches': [{'path': '<exception>', 'expected': 'no exception',
                            'actual': '%s: %s' % (type(exc).__name__, exc)}],
        }
    if not isinstance(result, dict):
        return {
            'id': case_id,
            'tool': tool,
            'status': 'fail',
            'checks': [{'path': '<result>', 'ok': False,
                        'expected': 'object', 'actual': type(result).__name__}],
            'mismatches': [{'path': '<result>', 'expected': 'object',
                            'actual': type(result).__name__}],
        }
    missing_blocks = [key for key in BLOCKS if key not in result]
    if missing_blocks:
        checks.append({'path': '<envelope>', 'ok': False, 'expected': list(BLOCKS),
                       'actual': 'missing: %s' % ', '.join(missing_blocks)})
    for path, expected in case['expect'].items():
        found, actual = resolve_path(result, path)
        if not found:
            checks.append({'path': path, 'ok': False, 'expected': expected,
                           'actual': '<missing>'})
            continue
        checks.append({'path': path, 'ok': _same_value(expected, actual),
                       'expected': expected, 'actual': actual})
    ok = all(check['ok'] for check in checks)
    return {
        'id': case_id,
        'tool': tool,
        'status': 'pass' if ok else 'fail',
        'checks': checks,
        'mismatches': [check for check in checks if not check['ok']],
    }


def summarize(cases: List[Dict[str, Any]], results: List[Dict[str, Any]],
              cases_path: Path) -> Dict[str, Any]:
    failures = [result for result in results if result['status'] != 'pass']
    tools = sorted({case['tool'] for case in cases})
    refusal_classes = sorted({case.get('refusal_class') for case in cases
                              if case.get('refusal_class')})
    flags = {flag for case in cases for flag in (case.get('flags') or [])}
    coverage = {
        'tools': tools,
        'tool_count': len(tools),
        'refusal_classes': refusal_classes,
        'refusal_class_count': len(refusal_classes),
        'reviewed_restatement': int('reviewed_restatement' in flags),
        'structured_no_page': int('structured_no_page' in flags),
    }
    try:
        cases_label = str(cases_path.resolve().relative_to(ROOT))
    except ValueError:
        cases_label = cases_path.name
    return {
        'schema_version': SCHEMA_VERSION,
        'status': 'pass' if not failures else 'fail',
        'cases_file': cases_label,
        'cases_total': len(cases),
        'passed': len(results) - len(failures),
        'failed': len(failures),
        'pass_rate': round((len(results) - len(failures)) / len(results), 4) if results else 0.0,
        'coverage': coverage,
        'failures': failures,
        'results': results,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--cases', default=str(DEFAULT_CASES), metavar='PATH',
                        help='固定案例 JSON 路径')
    parser.add_argument('--data', default=str(DEFAULT_DATA), metavar='DIR',
                        help='数据集目录')
    parser.add_argument('--output', default=str(DEFAULT_OUTPUT), metavar='PATH',
                        help='基准报告输出路径')
    args = parser.parse_args(argv)

    cases_path = Path(args.cases)
    data_dir = Path(args.data)
    output_path = Path(args.output)
    if not cases_path.is_absolute():
        cases_path = ROOT / cases_path
    if not data_dir.is_absolute():
        data_dir = ROOT / data_dir
    if not output_path.is_absolute():
        output_path = ROOT / output_path

    try:
        cases = load_cases(cases_path)
        server = _load_server(data_dir)
    except BenchmarkError as exc:
        print('FAIL %s' % exc)
        return 1
    except Exception as exc:
        print('FAIL [environment] %s: %s' % (type(exc).__name__, exc))
        return 1

    results = [run_case(case, server) for case in cases]
    report = summarize(cases, results, cases_path)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n',
                           encoding='utf-8')

    if report['status'] != 'pass':
        for failure in report['failures']:
            for mismatch in failure['mismatches']:
                print('FAIL %s: %s expected=%r actual=%r'
                      % (failure['id'], mismatch['path'],
                         mismatch['expected'], mismatch['actual']))
        print(json.dumps({key: report[key] for key in
                          ('status', 'cases_total', 'passed', 'failed', 'pass_rate')},
                         ensure_ascii=False))
        return 1
    print(json.dumps({key: report[key] for key in
                      ('status', 'cases_total', 'passed', 'failed', 'pass_rate',
                       'cases_file', 'coverage')}, ensure_ascii=False, indent=2))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
