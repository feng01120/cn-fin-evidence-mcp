#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""校验仓库内 MCP 客户端配置示例。

检查目标：
1. examples/claude-desktop.json 使用 mcpServers；
2. .vscode/mcp.json 使用 servers 且 type=stdio；
3. examples/cursor-mcp.json 使用 mcpServers；
4. 三个示例的命令都是 fin-evidence，args 以 serve 结尾并带 --data 参数；
5. JSON 中不出现常见密钥模式或敏感字段。

文档中的 `/absolute/path/...` 与 `${workspaceFolder}/data` 是占位符，
本脚本只校验存在非空数据路径，不要求该路径在当前机器上真实存在。
"""
import argparse
import json
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
SERVER_NAME = 'cn-fin-evidence'
SENSITIVE_KEY = re.compile(
    r'(api[_-]?key|secret|token|password|authorization|credential)', re.IGNORECASE)
SECRET_PATTERNS = (
    ('GITHUB_TOKEN', re.compile(r'gh[pousr]_[A-Za-z0-9]{20,}')),
    ('GITHUB_PAT', re.compile(r'github_pat_[A-Za-z0-9_]{20,}')),
    ('OPENAI_KEY', re.compile(r'sk-[A-Za-z0-9]{20,}')),
    ('AWS_ACCESS_KEY', re.compile(r'AKIA[0-9A-Z]{16}')),
    ('SLACK_TOKEN', re.compile(r'xox[baprs]-[A-Za-z0-9-]{10,}')),
    ('PRIVATE_KEY', re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----')),
)


@dataclass(frozen=True)
class ExampleSpec:
    label: str
    path: Path
    container: str
    server_type: Optional[str] = None


EXAMPLES = (
    ExampleSpec('Claude Desktop', ROOT / 'examples' / 'claude-desktop.json', 'mcpServers'),
    ExampleSpec('VS Code', ROOT / '.vscode' / 'mcp.json', 'servers', 'stdio'),
    ExampleSpec('Cursor', ROOT / 'examples' / 'cursor-mcp.json', 'mcpServers'),
)


def display_path(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(ROOT))
    except ValueError:
        return str(path)


def iter_strings(value: Any, path: Tuple[str, ...] = ()) -> Iterable[Tuple[Tuple[str, ...], str]]:
    """递归遍历 JSON 中的字符串，保留字段路径用于报错。"""
    if isinstance(value, str):
        yield path, value
    elif isinstance(value, list):
        for index, item in enumerate(value):
            yield from iter_strings(item, path + ('[%d]' % index,))
    elif isinstance(value, dict):
        for key, item in value.items():
            yield from iter_strings(item, path + (str(key),))


def secret_errors(document: Any) -> List[Tuple[str, str]]:
    """返回 (错误码, 字段路径)；错误文本不打印密钥值。"""
    errors: List[Tuple[str, str]] = []
    for path, text in iter_strings(document):
        for name, pattern in SECRET_PATTERNS:
            if pattern.search(text):
                errors.append(('SECRET_PATTERN', '%s (%s)' % ('.'.join(path), name)))
    for path, text in iter_strings(document):
        if len(path) < 2 or not text.strip():
            continue
        key = path[-1]
        if SENSITIVE_KEY.search(key):
            errors.append(('SECRET_FIELD', '.'.join(path)))
    return errors


def check_data_arg(args: List[str]) -> Tuple[Optional[str], List[Tuple[str, str]]]:
    """提取 --data 值并检查缺失、空值与重复。"""
    errors: List[Tuple[str, str]] = []
    values: List[str] = []
    index = 0
    while index < len(args):
        token = args[index]
        if token == '--data':
            if index + 1 >= len(args):
                errors.append(('DATA_ARG_VALUE_MISSING', 'args[%d]' % index))
                index += 1
                continue
            value = args[index + 1]
            if not value or value.startswith('--') or value == 'serve':
                errors.append(('DATA_ARG_VALUE_MISSING', 'args[%d]' % (index + 1)))
            else:
                values.append(value)
            index += 2
            continue
        if token.startswith('--data='):
            value = token[len('--data='):]
            if not value:
                errors.append(('DATA_ARG_VALUE_MISSING', 'args[%d]' % index))
            else:
                values.append(value)
        index += 1
    if not values and not any(code == 'DATA_ARG_VALUE_MISSING' for code, _ in errors):
        errors.append(('DATA_ARG_MISSING', 'args'))
    if len(values) > 1:
        errors.append(('DATA_ARG_DUPLICATE', 'args (%d 个 --data)' % len(values)))
    return (values[0] if values else None), errors


def check_example(spec: ExampleSpec) -> Tuple[Dict[str, Any], List[Dict[str, str]]]:
    """检查单个示例，返回摘要与结构化错误。"""
    summary: Dict[str, Any] = {
        'label': spec.label,
        'path': display_path(spec.path),
        'container': spec.container,
        'server': SERVER_NAME,
    }
    errors: List[Tuple[str, str]] = []

    def finish() -> Tuple[Dict[str, Any], List[Dict[str, str]]]:
        summary['status'] = 'fail' if errors else 'pass'
        summary['error_count'] = len(errors)
        return summary, [
            {'code': code, 'example': spec.label, 'detail': detail}
            for code, detail in errors
        ]

    if not spec.path.is_file():
        errors.append(('FILE_MISSING', str(spec.path)))
        return finish()
    try:
        document = json.loads(spec.path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError, UnicodeDecodeError) as exc:
        errors.append(('JSON_INVALID', str(exc)))
        return finish()
    errors.extend(secret_errors(document))
    if not isinstance(document, dict):
        errors.append(('ROOT_NOT_OBJECT', 'top-level'))
        return finish()

    servers = document.get(spec.container)
    if not isinstance(servers, dict):
        errors.append(('CONTAINER_MISSING', spec.container))
        return finish()
    config = servers.get(SERVER_NAME)
    if not isinstance(config, dict):
        errors.append(('SERVER_MISSING', '%s.%s' % (spec.container, SERVER_NAME)))
        return finish()
    if spec.server_type is not None:
        actual_type = config.get('type')
        if actual_type is None:
            errors.append(('TYPE_MISSING', 'type'))
        elif actual_type != spec.server_type:
            errors.append(('TYPE_INVALID', 'type=%r' % actual_type))

    command = config.get('command')
    summary['command'] = command
    if command is None:
        errors.append(('COMMAND_MISSING', 'command'))
    elif command != 'fin-evidence':
        errors.append(('COMMAND_NOT_FIN_EVIDENCE', 'command=%r' % command))

    args = config.get('args')
    summary['args'] = args
    if not isinstance(args, list):
        errors.append(('ARGS_NOT_LIST', 'args'))
        return finish()
    if not args:
        errors.append(('ARGS_EMPTY', 'args'))
        return finish()
    if not all(isinstance(item, str) for item in args):
        errors.append(('ARGS_ITEM_NOT_STRING', 'args'))
        return finish()
    if args[-1] != 'serve':
        errors.append(('ARGS_END_NOT_SERVE', 'args[-1]=%r' % args[-1]))
    data_value, data_errors = check_data_arg(args)
    errors.extend(data_errors)
    summary['data_arg'] = data_value
    return finish()


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='校验 MCP 客户端配置示例')
    parser.add_argument('--claude', default=str(EXAMPLES[0].path),
                        help='Claude Desktop 示例路径')
    parser.add_argument('--vscode', default=str(EXAMPLES[1].path),
                        help='VS Code 示例路径')
    parser.add_argument('--cursor', default=str(EXAMPLES[2].path),
                        help='Cursor 示例路径')
    args = parser.parse_args(argv)

    specs = (
        ExampleSpec('Claude Desktop', Path(args.claude), 'mcpServers'),
        ExampleSpec('VS Code', Path(args.vscode), 'servers', 'stdio'),
        ExampleSpec('Cursor', Path(args.cursor), 'mcpServers'),
    )
    summaries = []
    errors: List[Dict[str, str]] = []
    for spec in specs:
        summary, example_errors = check_example(spec)
        summaries.append(summary)
        errors.extend(example_errors)

    result = {
        'status': 'pass' if not errors else 'fail',
        'examples': summaries,
        'errors': errors,
    }
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['status'] == 'pass' else 1


if __name__ == '__main__':
    raise SystemExit(main())
