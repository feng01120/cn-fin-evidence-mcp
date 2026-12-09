# -*- coding: utf-8 -*-
"""MCP 工具 schema 快照守卫。

公开工具的名字、描述、输入 schema 和输出 schema 都是客户端契约。
本脚本把当前 `mcp.list_tools()` 的结果保存为 `docs/tool_schema.json`，
默认模式下逐项比对；只有显式传 `--update` 才允许改写快照。

用法：
    python3 scripts/check_tool_schema.py
    python3 scripts/check_tool_schema.py --update
"""
import argparse
import asyncio
import json
import sys
from pathlib import Path
from typing import Any, Dict, List

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from fin_evidence.server import mcp  # noqa: E402
from fin_evidence import __version__  # noqa: E402

DEFAULT_SNAPSHOT = ROOT / 'docs' / 'tool_schema.json'
EXPECTED_TOOL_COUNT = 8
SNAPSHOT_VERSION = 1
TOOL_FIELDS = ('name', 'description', 'input_schema', 'output_schema')


def canonical_tool(tool: Any) -> Dict[str, Any]:
    """把 MCP Tool 转成只包含公开契约字段的稳定字典。"""
    return {
        'name': str(tool.name),
        'description': str(tool.description or '').strip(),
        'input_schema': tool.inputSchema or {},
        'output_schema': tool.outputSchema or {},
    }


def collect_tools() -> List[Dict[str, Any]]:
    """读取当前运行中的 8 个工具 schema，按工具名排序。"""
    tools = asyncio.run(mcp.list_tools())
    return sorted((canonical_tool(tool) for tool in tools), key=lambda item: item['name'])


def snapshot_document(tools: List[Dict[str, Any]]) -> Dict[str, Any]:
    return {
        'schema_version': SNAPSHOT_VERSION,
        'tools': tools,
    }


def load_snapshot(path: Path) -> Dict[str, Any]:
    """读取并校验快照结构；格式错误抛出 ValueError。"""
    path = Path(path)
    try:
        doc = json.loads(path.read_text(encoding='utf-8'))
    except FileNotFoundError:
        raise ValueError('SNAPSHOT_MISSING: %s' % path)
    except json.JSONDecodeError as exc:
        raise ValueError('SNAPSHOT_JSON_INVALID: %s' % exc)
    if not isinstance(doc, dict):
        raise ValueError('SNAPSHOT_ROOT_NOT_OBJECT')
    if doc.get('schema_version') != SNAPSHOT_VERSION:
        raise ValueError('SNAPSHOT_VERSION_INVALID: 期望 %d' % SNAPSHOT_VERSION)
    tools = doc.get('tools')
    if not isinstance(tools, list):
        raise ValueError('SNAPSHOT_TOOLS_NOT_LIST')
    if not tools:
        raise ValueError('SNAPSHOT_TOOLS_EMPTY')
    names = []
    for index, item in enumerate(tools, 1):
        if not isinstance(item, dict) or set(item) != set(TOOL_FIELDS):
            raise ValueError('SNAPSHOT_TOOL_FIELDS: 第 %d 个工具字段必须为 %s'
                             % (index, ', '.join(TOOL_FIELDS)))
        if not isinstance(item['name'], str) or not item['name']:
            raise ValueError('SNAPSHOT_TOOL_NAME: 第 %d 个工具 name 为空' % index)
        if not isinstance(item['description'], str):
            raise ValueError('SNAPSHOT_TOOL_DESCRIPTION: %s' % item['name'])
        if not isinstance(item['input_schema'], dict) or not isinstance(item['output_schema'], dict):
            raise ValueError('SNAPSHOT_TOOL_SCHEMA: %s schema 必须是对象' % item['name'])
        names.append(item['name'])
    if len(names) != len(set(names)):
        raise ValueError('SNAPSHOT_TOOL_DUPLICATE: 工具名重复')
    if sorted(names) != names:
        raise ValueError('SNAPSHOT_TOOL_ORDER: 工具必须按 name 升序排列')
    return doc


def _join(path: str, part: str) -> str:
    return '%s.%s' % (path, part) if path else part


def diff_paths(expected: Any, actual: Any, path: str = '') -> List[str]:
    """返回两段 JSON 值的差异路径；只列叶子或结构差异，不打印完整值。"""
    if type(expected) is not type(actual):
        return [path or '<root>']
    if isinstance(expected, dict):
        out = []
        for key in sorted(set(expected) | set(actual)):
            child = _join(path, str(key))
            if key not in expected:
                out.append(child + ' (snapshot missing)')
            elif key not in actual:
                out.append(child + ' (actual missing)')
            else:
                out.extend(diff_paths(expected[key], actual[key], child))
        return out
    if isinstance(expected, list):
        out = []
        if len(expected) != len(actual):
            out.append(path + '[length]' if path else '<root>[length]')
        for index, (left, right) in enumerate(zip(expected, actual)):
            out.extend(diff_paths(left, right, '%s[%d]' % (path, index)))
        return out
    if expected != actual:
        return [path or '<root>']
    return []


def compare_tools(expected: List[Dict[str, Any]],
                  actual: List[Dict[str, Any]]) -> List[str]:
    """比较快照与当前工具；返回可读错误列表，空列表表示一致。"""
    errors: List[str] = []
    expected_names = [item.get('name') for item in expected]
    actual_names = [item.get('name') for item in actual]
    for name in sorted(set(expected_names) - set(actual_names)):
        errors.append('TOOL_MISSING: %s' % name)
    for name in sorted(set(actual_names) - set(expected_names)):
        errors.append('TOOL_EXTRA: %s' % name)
    expected_by_name = {item['name']: item for item in expected}
    actual_by_name = {item['name']: item for item in actual}
    for name in sorted(set(expected_names) & set(actual_names)):
        left = expected_by_name[name]
        right = actual_by_name[name]
        for field in ('description', 'input_schema', 'output_schema'):
            for path in diff_paths(left.get(field), right.get(field), field):
                errors.append('SCHEMA_DRIFT: %s %s' % (name, path))
    return errors


def write_snapshot(path: Path, tools: List[Dict[str, Any]]) -> None:
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(snapshot_document(tools), ensure_ascii=False, indent=2) + '\n',
        encoding='utf-8',
    )


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--snapshot', default=str(DEFAULT_SNAPSHOT),
                        help='快照文件路径，默认 docs/tool_schema.json')
    parser.add_argument('--update', action='store_true',
                        help='用当前工具 schema 覆盖快照；必须人工审阅 diff')
    args = parser.parse_args(argv)
    path = Path(args.snapshot)
    actual = collect_tools()
    if args.update:
        if len(actual) != EXPECTED_TOOL_COUNT:
            print(json.dumps({'status': 'fail', 'snapshot': str(path),
                              'errors': ['TOOL_COUNT: 期望 %d，实际 %d'
                                         % (EXPECTED_TOOL_COUNT, len(actual))]},
                             ensure_ascii=False))
            return 1
        write_snapshot(path, actual)
        print(json.dumps({'status': 'updated', 'snapshot': str(path),
                          'package_version': __version__, 'tools': len(actual)},
                         ensure_ascii=False))
        return 0
    try:
        document = load_snapshot(path)
    except ValueError as exc:
        print(json.dumps({'status': 'fail', 'snapshot': str(path),
                          'errors': [str(exc)]}, ensure_ascii=False))
        return 1
    errors: List[str] = []
    if len(actual) != EXPECTED_TOOL_COUNT:
        errors.append('TOOL_COUNT: 期望 %d，实际 %d'
                      % (EXPECTED_TOOL_COUNT, len(actual)))
    errors.extend(compare_tools(document['tools'], actual))
    print(json.dumps({
        'status': 'pass' if not errors else 'fail',
        'snapshot': str(path),
        'package_version': __version__,
        'tools': len(actual),
        'errors': errors,
    }, ensure_ascii=False, indent=2))
    return 0 if not errors else 1


if __name__ == '__main__':
    raise SystemExit(main())
