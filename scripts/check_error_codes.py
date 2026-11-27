#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""检查 docs/ERROR_CODES.md 与 server.py 中 _err 错误码的一致性。

源码里每个 `_err('CODE', ...)` 都必须在文档表格中出现且只出现一次；
文档里也不能出现源码没有的码。缺失、重复、多余或字段为空时退出 1。
"""
import argparse
import re
from collections import Counter
from pathlib import Path
from typing import Dict, List

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_SOURCE = ROOT / 'src' / 'fin_evidence' / 'server.py'
DEFAULT_DOC = ROOT / 'docs' / 'ERROR_CODES.md'

SOURCE_RE = re.compile(r"_err\(\s*(['\"])([A-Z][A-Z0-9_]*)\1")
CODE_CELL_RE = re.compile(r'^`([A-Z][A-Z0-9_]*)`$')
STATUSES = {'fail', 'warning'}


def extract_source_codes(text: str) -> List[str]:
    """按源码顺序提取 _err 调用中的错误码，保留重复用于诊断。"""
    return [match.group(2) for match in SOURCE_RE.finditer(text)]


def parse_table(text: str) -> List[Dict[str, object]]:
    """读取 Markdown 四列表格：错误码、触发条件、quality.status、返回形状。"""
    rows: List[Dict[str, object]] = []
    for line_no, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped.startswith('|'):
            continue
        cells = [cell.strip() for cell in stripped.strip('|').split('|')]
        if len(cells) != 4:
            continue
        matched = CODE_CELL_RE.fullmatch(cells[0])
        if not matched:
            continue
        rows.append({
            'code': matched.group(1),
            'trigger': cells[1],
            'status': cells[2].strip('`'),
            'shape': cells[3],
            'line': line_no,
        })
    return rows


def check(source_text: str, doc_text: str) -> List[str]:
    """返回问题列表；空列表表示源码码与文档表格完全一致。"""
    source_codes = sorted(set(extract_source_codes(source_text)))
    rows = parse_table(doc_text)
    doc_codes = [str(row['code']) for row in rows]
    problems: List[str] = []

    if not source_codes:
        problems.append('SOURCE: 未找到 _err 错误码')
    for code in sorted(set(source_codes) - set(doc_codes)):
        problems.append('MISSING: %s' % code)
    for code in sorted(set(doc_codes) - set(source_codes)):
        problems.append('EXTRA: %s' % code)

    counts = Counter(doc_codes)
    for code, count in sorted(counts.items()):
        if count > 1:
            problems.append('DUPLICATE_TABLE: %s (%d)' % (code, count))

    for row in rows:
        code = str(row['code'])
        if not str(row['trigger']).strip():
            problems.append('EMPTY_TRIGGER: %s (line %s)' % (code, row['line']))
        if row['status'] not in STATUSES:
            problems.append('BAD_STATUS: %s=%s' % (code, row['status']))
        if not str(row['shape']).strip():
            problems.append('EMPTY_SHAPE: %s (line %s)' % (code, row['line']))

    for code in sorted(set(source_codes) & set(doc_codes)):
        text_count = len(re.findall(r'\b%s\b' % re.escape(code), doc_text))
        if text_count > counts[code]:
            problems.append('DUPLICATE_TEXT: %s (%d 次，表内 %d 次)'
                            % (code, text_count, counts[code]))
    return problems


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='检查错误码目录与源码 _err 调用是否一致')
    parser.add_argument('--source', default=str(DEFAULT_SOURCE), help='源码文件路径')
    parser.add_argument('--doc', default=str(DEFAULT_DOC), help='错误码目录路径')
    args = parser.parse_args(argv)

    try:
        source_text = Path(args.source).read_text(encoding='utf-8')
        doc_text = Path(args.doc).read_text(encoding='utf-8')
    except OSError as exc:
        print('FAIL 读取文件失败: %s' % exc)
        return 1

    problems = check(source_text, doc_text)
    if problems:
        print('FAIL 错误码目录与源码不一致: %d 个问题' % len(problems))
        for problem in problems:
            print('  ' + problem)
        return 1

    print('PASS 错误码目录: 源码 %d 个码 / 文档 %d 个码，无缺失、重复或多余'
          % (len(set(extract_source_codes(source_text))), len(parse_table(doc_text))))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
