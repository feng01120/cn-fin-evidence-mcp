#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""检查 pyproject.toml 运行时直接依赖与 THIRD_PARTY_LICENSES.md 的覆盖关系。

只比较 `[project].dependencies`，不把 `[build-system].requires` 当作运行时
依赖。依赖名按 PEP 503 规范化后比较，因此 `PyMuPDF`、`pymupdf` 与
`pymupdf>=1.24` 指向同一个组件。

缺失、多出或重复条目都退出 1；只读检查，不修改任何文件。
"""
import argparse
import ast
import re
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Set, Tuple

try:  # Python 3.11+
    import tomllib
except ModuleNotFoundError:  # pragma: no cover - exercised on Python 3.10
    tomllib = None

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = Path('pyproject.toml')
LICENSES = Path('THIRD_PARTY_LICENSES.md')

PROJECT_SECTION_RE = re.compile(r'(?ms)^\[project\]\s*\n(.*?)(?=^\[|\Z)')
DEPENDENCIES_RE = re.compile(r'(?m)^\s*dependencies\s*=\s*')
REQUIREMENT_NAME_RE = re.compile(r'^([A-Za-z0-9][A-Za-z0-9._-]*)')
BACKTICK_RE = re.compile(r'`([^`]+)`')
SEPARATOR_RE = re.compile(r':?-{3,}:?')
LICENSE_HEADER_NAMES = {'component', 'package', '组件', '依赖'}


def read_text(path: Path) -> Optional[str]:
    try:
        return path.read_text(encoding='utf-8')
    except OSError:
        return None


def canonicalize(name: str) -> str:
    """按 PEP 503 把包名规范化为小写、连字符形式。"""
    return re.sub(r'[-_.]+', '-', name.strip().lower())


def requirement_name(raw: str) -> Optional[str]:
    """从 PEP 508 依赖串提取包名，拒绝空值和裸 URL。"""
    text = raw.strip()
    if not text:
        return None
    if text.lower().startswith(('http://', 'https://', 'git+', 'file:', 'ssh://')):
        return None
    match = REQUIREMENT_NAME_RE.match(text)
    return match.group(1) if match else None


def _find_array_end(text: str, start: int) -> Optional[int]:
    """从数组左方括号开始，找到匹配的右方括号。"""
    depth = 0
    quote = ''
    escaped = False
    in_comment = False
    for index in range(start, len(text)):
        char = text[index]
        if in_comment:
            if char == '\n':
                in_comment = False
            continue
        if quote:
            if escaped:
                escaped = False
            elif char == '\\':
                escaped = True
            elif char == quote:
                quote = ''
            continue
        if char == '#':
            in_comment = True
        elif char in ('"', "'"):
            quote = char
        elif char == '[':
            depth += 1
        elif char == ']':
            depth -= 1
            if depth == 0:
                return index
    return None


def _split_array_items(inner: str) -> List[str]:
    """按顶层逗号切分 TOML 字符串数组，忽略字符串内与注释里的逗号。"""
    items: List[str] = []
    current: List[str] = []
    quote = ''
    escaped = False
    in_comment = False
    for char in inner:
        if in_comment:
            if char == '\n':
                in_comment = False
            continue
        if quote:
            current.append(char)
            if escaped:
                escaped = False
            elif char == '\\':
                escaped = True
            elif char == quote:
                quote = ''
            continue
        if char == '#':
            in_comment = True
        elif char in ('"', "'"):
            quote = char
            current.append(char)
        elif char == ',':
            item = ''.join(current).strip()
            if item:
                items.append(item)
            current = []
        else:
            current.append(char)
    item = ''.join(current).strip()
    if item:
        items.append(item)
    return items


def _parse_array_fallback(array_text: str) -> List[str]:
    """不依赖 tomllib 的字符串数组解析，供 Python 3.10 使用。"""
    stripped = array_text.strip()
    if not (stripped.startswith('[') and stripped.endswith(']')):
        raise ValueError('dependencies 必须是 TOML 数组')
    values: List[str] = []
    for item in _split_array_items(stripped[1:-1]):
        try:
            value = ast.literal_eval(item)
        except (SyntaxError, ValueError) as exc:
            raise ValueError('无法解析依赖项 %r: %s' % (item, exc))
        if not isinstance(value, str):
            raise ValueError('依赖项必须是字符串: %r' % (item,))
        values.append(value)
    return values


def parse_dependencies_array(array_text: str) -> List[str]:
    """优先用 tomllib 解析，3.10 回退到受控的字符串数组解析。"""
    if tomllib is not None:
        try:
            data = tomllib.loads('dependencies = %s\n' % array_text)
            value = data.get('dependencies')
            if isinstance(value, list) and all(isinstance(item, str) for item in value):
                return value
        except (ValueError, TypeError):
            pass
    return _parse_array_fallback(array_text)


def read_project_dependencies(root: Path) -> Tuple[List[str], List[str]]:
    """读取并规范化 [project].dependencies，返回 (包名列表, 问题列表)。"""
    path = root / PYPROJECT
    text = read_text(path)
    if text is None:
        return [], ['PYPROJECT_MISSING: %s' % PYPROJECT]
    section_match = PROJECT_SECTION_RE.search(text)
    if not section_match:
        return [], ['PYPROJECT_PROJECT_SECTION_MISSING: [project]']
    section = section_match.group(1)
    match = DEPENDENCIES_RE.search(section)
    if not match:
        return [], ['PYPROJECT_DEPENDENCIES_MISSING: [project].dependencies']
    start = match.end()
    while start < len(section) and section[start] in ' \t\r\n':
        start += 1
    if start >= len(section) or section[start] != '[':
        return [], ['PYPROJECT_DEPENDENCIES_INVALID: dependencies 必须是数组']
    end = _find_array_end(section, start)
    if end is None:
        return [], ['PYPROJECT_DEPENDENCIES_UNCLOSED: 数组缺少右方括号']
    try:
        values = parse_dependencies_array(section[start:end + 1])
    except ValueError as exc:
        return [], ['PYPROJECT_DEPENDENCIES_INVALID: %s' % exc]

    dependencies: List[str] = []
    problems: List[str] = []
    for index, value in enumerate(values, 1):
        name = requirement_name(value)
        if name is None:
            problems.append('PYPROJECT_REQUIREMENT_INVALID: 第 %d 项: %r' % (index, value))
            continue
        dependencies.append(canonicalize(name))
    duplicates = sorted({name for name in dependencies if dependencies.count(name) > 1})
    for name in duplicates:
        problems.append('PYPROJECT_REQUIREMENT_DUPLICATE: %s' % name)
    return dependencies, problems


def _table_cells(line: str) -> Optional[List[str]]:
    stripped = line.strip()
    if not (stripped.startswith('|') and stripped.endswith('|')):
        return None
    return [cell.strip() for cell in stripped[1:-1].split('|')]


def _component_names(cell: str) -> List[str]:
    """从表格组件单元格提取包名，支持反引号、大小写和普通文本。"""
    names = BACKTICK_RE.findall(cell)
    if not names:
        names = [re.sub(r'[*_`]', '', cell).strip()]
    result: List[str] = []
    for name in names:
        parsed = requirement_name(name)
        if parsed:
            result.append(canonicalize(parsed))
    return result


def read_license_components(root: Path) -> Tuple[List[str], List[str]]:
    """读取 THIRD_PARTY_LICENSES.md 的组件表，返回组件名与问题列表。"""
    path = root / LICENSES
    text = read_text(path)
    if text is None:
        return [], ['LICENSES_MISSING: %s' % LICENSES]
    lines = text.splitlines()
    header_index: Optional[int] = None
    for index, line in enumerate(lines):
        cells = _table_cells(line)
        if cells and len(cells) >= 2 and cells[0].strip().lower() in LICENSE_HEADER_NAMES:
            header_index = index
            break
    if header_index is None or header_index + 1 >= len(lines):
        return [], ['LICENSES_TABLE_MISSING: 未找到“组件 / 许可证”表格']
    separator = _table_cells(lines[header_index + 1])
    if not separator or not all(SEPARATOR_RE.fullmatch(cell) for cell in separator):
        return [], ['LICENSES_TABLE_SEPARATOR: 表头后缺少分隔行']

    components: List[str] = []
    problems: List[str] = []
    for line_number, line in enumerate(lines[header_index + 2:], header_index + 3):
        if not line.strip():
            break
        cells = _table_cells(line)
        if cells is None:
            break
        if len(cells) < 2:
            problems.append('LICENSES_ROW_INVALID: line %d 列数不足' % line_number)
            continue
        names = _component_names(cells[0])
        if not names:
            problems.append('LICENSES_COMPONENT_INVALID: line %d: %s'
                            % (line_number, cells[0]))
            continue
        components.extend(names)
    duplicates = sorted({name for name in components if components.count(name) > 1})
    for name in duplicates:
        problems.append('LICENSES_DUPLICATE: %s' % name)
    return components, problems


def check_repository(root: Path = ROOT) -> dict:
    root = Path(root).expanduser().resolve()
    dependencies, dependency_problems = read_project_dependencies(root)
    licenses, license_problems = read_license_components(root)
    problems = dependency_problems + license_problems

    dependency_set: Set[str] = set(dependencies)
    license_set: Set[str] = set(licenses)
    missing = sorted(dependency_set - license_set)
    extra = sorted(license_set - dependency_set)
    for name in missing:
        problems.append('LICENSE_MISSING: %s（pyproject.toml 有，THIRD_PARTY_LICENSES.md 没有）'
                        % name)
    for name in extra:
        problems.append('LICENSE_EXTRA: %s（THIRD_PARTY_LICENSES.md 有，pyproject.toml 没有）'
                        % name)

    return {
        'status': 'pass' if not problems else 'fail',
        'dependencies': sorted(dependency_set),
        'licenses': sorted(license_set),
        'missing': missing,
        'extra': extra,
        'problems': problems,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description='检查 pyproject.toml 运行时依赖与 THIRD_PARTY_LICENSES.md 的覆盖关系')
    parser.add_argument('--root', default=str(ROOT), help='仓库根目录')
    args = parser.parse_args(argv)

    result = check_repository(Path(args.root))
    if result['status'] == 'pass':
        print('PASS 依赖许可证: %d 个运行时直接依赖均有清单条目（%s）'
              % (len(result['dependencies']), ', '.join(result['dependencies'])))
        return 0

    print('FAIL 依赖许可证: %d 个问题' % len(result['problems']))
    for problem in result['problems']:
        print('  ' + problem)
    print('  dependencies: ' + ', '.join(result['dependencies']))
    print('  licenses: ' + ', '.join(result['licenses']))
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
