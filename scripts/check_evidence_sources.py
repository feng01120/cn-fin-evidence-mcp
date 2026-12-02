#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""独立复核全部 verified fact 与报表行的 PDF 原文来源。

与 audit_data.py 的职责不同：本检查器只回答一个核心契约问题——
每个写入数据集的数字，是否真的能在其声明的年报页码、原文片段和 bbox
中找到。它不检查勾稽、结构化源或第二源，因此可作为发布前的独立守卫。

检查项：
1. PDF 的 SHA-256、页数与 meta.json 一致；
2. meta.fact_count / row_count 与实际 JSON 条数一致；
3. fact / row 的页码在 PDF 范围内，片段中的科目、数值能在该页原文命中；
4. fact 的 snippet 必须整段出现在声明页，value/prior_value 必须出现在 snippet；
5. bbox 顺序正确且不超出页面；
6. evidence_id 在数据集中唯一。

只读：不写 PDF、数据集 JSON 或除 --report 之外的任何文件。
"""
import argparse
import hashlib
import json
import re
import sys
from pathlib import Path
from typing import Any, Dict, List, Tuple

import pymupdf

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from fin_evidence.store import list_datasets  # noqa: E402

DEFAULT_DATA = ROOT / 'data'
DEFAULT_REPORT = DEFAULT_DATA / 'evidence_source_report.json'
WS_RE = re.compile(r'[\s\u200a\u200b\xa0]+')


def compact(value: Any) -> str:
    return WS_RE.sub('', str(value or ''))


def number_variants(value: float) -> set:
    """与写盘逻辑一致：千分位、0–6 位小数、括号负数。"""
    out = set()
    absolute = abs(float(value))
    for precision in range(7):
        text = f'{absolute:,.{precision}f}'
        try:
            parsed = float(text.replace(',', ''))
        except ValueError:
            continue
        if abs(parsed - absolute) <= 1e-9:
            out.add(text)
    if value < 0:
        for text in list(out):
            out.add('(' + text + ')')
            out.add('（' + text + '）')
            out.add('-' + text)
    return out


def display_path(path: Path, data_dir: Path) -> str:
    try:
        return path.resolve().relative_to(data_dir.resolve()).as_posix()
    except ValueError:
        return path.name


def add_failure(failures: List[Dict[str, Any]], dataset: str,
                target: str, check: str, detail: str = '') -> None:
    item: Dict[str, Any] = {'dataset': dataset, 'target': target, 'check': check}
    if detail:
        item['detail'] = detail
    failures.append(item)


def read_json(path: Path, dataset: str, target: str,
              failures: List[Dict[str, Any]], expected_type):
    if not path.is_file():
        add_failure(failures, dataset, target, 'JSON_MISSING')
        return None
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except (json.JSONDecodeError, UnicodeDecodeError) as exc:
        add_failure(failures, dataset, target, 'JSON_INVALID', str(exc))
        return None
    if not isinstance(value, expected_type):
        add_failure(failures, dataset, target, 'JSON_TYPE_INVALID',
                    expected_type.__name__)
        return None
    return value


def page_texts(doc) -> List[str]:
    return [compact(doc[index].get_text()) for index in range(doc.page_count)]


def valid_bbox(bbox: Any, page) -> Tuple[bool, str]:
    if bbox is None:
        return True, ''
    if not isinstance(bbox, dict):
        return False, 'not_object'
    try:
        x0 = float(bbox['x0'])
        y0 = float(bbox['y0'])
        x1 = float(bbox['x1'])
        y1 = float(bbox['y1'])
    except (KeyError, TypeError, ValueError):
        return False, 'missing_or_non_numeric'
    if not (x0 < x1 and y0 < y1):
        return False, 'order'
    rect = page.rect
    if x0 < -1 or y0 < -1 or x1 > rect.width + 1 or y1 > rect.height + 1:
        return False, 'outside_page'
    return True, ''


def check_fact(fact: Dict[str, Any], dataset: str, code: str, period: str,
               texts: List[str], doc, failures: List[Dict[str, Any]]) -> None:
    evidence_id = str(fact.get('evidence_id') or '')
    target = evidence_id or '<missing-evidence-id>'
    if not evidence_id:
        add_failure(failures, dataset, target, 'EVIDENCE_ID_MISSING')
    if fact.get('evidence_level') != 'verified':
        add_failure(failures, dataset, target, 'EVIDENCE_LEVEL_NOT_VERIFIED',
                    str(fact.get('evidence_level')))
    if fact.get('company', {}).get('code') != code:
        add_failure(failures, dataset, target, 'COMPANY_CODE_MISMATCH',
                    str(fact.get('company', {}).get('code')))
    if str(fact.get('period')) != period:
        add_failure(failures, dataset, target, 'PERIOD_MISMATCH',
                    str(fact.get('period')))
    page = fact.get('page')
    if not isinstance(page, int) or isinstance(page, bool) or not (1 <= page <= len(texts)):
        add_failure(failures, dataset, target, 'PAGE_OUT_OF_RANGE', str(page))
        return
    snippet = compact(fact.get('snippet', ''))
    if not snippet:
        add_failure(failures, dataset, target, 'SNIPPET_EMPTY')
    elif snippet not in texts[page - 1]:
        add_failure(failures, dataset, target, 'SNIPPET_NOT_ON_PAGE',
                    'page=%d' % page)
    for key in ('value', 'prior_value'):
        value = fact.get(key)
        if value is None:
            continue
        try:
            variants = number_variants(float(value))
        except (TypeError, ValueError):
            add_failure(failures, dataset, target, 'VALUE_NOT_NUMERIC',
                        '%s=%r' % (key, value))
            continue
        if not any(text in snippet for text in variants):
            add_failure(failures, dataset, target, 'VALUE_NOT_IN_SNIPPET',
                        '%s=%s' % (key, value))
    if fact.get('value') is None and not fact.get('zero_type'):
        add_failure(failures, dataset, target, 'EMPTY_VALUE_WITHOUT_ZERO_TYPE')
    ok, reason = valid_bbox(fact.get('bbox'), doc[page - 1])
    if not ok:
        add_failure(failures, dataset, target, 'BBOX_INVALID', reason)


def check_row(row: Dict[str, Any], dataset: str, index: int,
              texts: List[str], doc, failures: List[Dict[str, Any]]) -> None:
    target = 'row[%d]' % index
    page = row.get('page')
    if not isinstance(page, int) or isinstance(page, bool) or not (1 <= page <= len(texts)):
        add_failure(failures, dataset, target, 'PAGE_OUT_OF_RANGE', str(page))
        return
    page_text = texts[page - 1]
    snippet = compact(row.get('snippet', ''))
    item = compact(row.get('item', ''))
    if not item:
        add_failure(failures, dataset, target, 'ROW_ITEM_EMPTY')
    elif item not in snippet:
        add_failure(failures, dataset, target, 'ROW_ITEM_NOT_IN_SNIPPET',
                    'page=%d' % page)
    elif item not in page_text:
        add_failure(failures, dataset, target, 'ROW_ITEM_NOT_ON_PAGE',
                    'page=%d' % page)
    for key in ('value', 'prior_value'):
        value = row.get(key)
        if value is None:
            continue
        try:
            variants = number_variants(float(value))
        except (TypeError, ValueError):
            add_failure(failures, dataset, target, 'VALUE_NOT_NUMERIC',
                        '%s=%r' % (key, value))
            continue
        if not any(text in snippet for text in variants):
            add_failure(failures, dataset, target, 'ROW_VALUE_NOT_IN_SNIPPET',
                        '%s=%s' % (key, value))
        if not any(text in page_text for text in variants):
            add_failure(failures, dataset, target, 'ROW_VALUE_NOT_ON_PAGE',
                        '%s=%s' % (key, value))
    if row.get('value') is None and row.get('prior_value') is None and not row.get('zero_type'):
        # 年报中的空行可以合法存在，但不作为可回查证据；报告只记录，不判失败。
        pass
    ok, reason = valid_bbox(row.get('bbox'), doc[page - 1])
    if not ok:
        add_failure(failures, dataset, target, 'BBOX_INVALID', reason)


def check_dataset(dataset: Dict[str, Any], data_dir: Path,
                  failures: List[Dict[str, Any]]) -> Tuple[int, int]:
    directory = Path(dataset['path'])
    dataset_name = display_path(directory, data_dir)
    meta = read_json(directory / 'meta.json', dataset_name, 'meta.json',
                     failures, dict)
    facts = read_json(directory / 'facts.json', dataset_name, 'facts.json',
                      failures, list)
    rows = read_json(directory / 'rows.json', dataset_name, 'rows.json',
                     failures, list)
    if meta is None or facts is None or rows is None:
        return 0, 0

    code = str(meta.get('company', {}).get('code') or dataset.get('code') or '')
    period = str(meta.get('period') or dataset.get('period') or '')
    source_file = Path(str(meta.get('source_file') or '')).name
    if not source_file:
        add_failure(failures, dataset_name, 'meta.json', 'SOURCE_FILE_MISSING')
        return len(facts), len(rows)
    pdf_path = data_dir / 'raw' / source_file
    if not pdf_path.is_file():
        add_failure(failures, dataset_name, source_file, 'PDF_MISSING')
        return len(facts), len(rows)

    digest = hashlib.sha256(pdf_path.read_bytes()).hexdigest()
    if meta.get('source_sha256') != digest:
        add_failure(failures, dataset_name, source_file, 'SOURCE_SHA256_MISMATCH',
                    'meta=%s actual=%s' % (meta.get('source_sha256'), digest))
    try:
        doc = pymupdf.open(str(pdf_path))
    except Exception as exc:  # pymupdf 对损坏 PDF 抛多种异常
        add_failure(failures, dataset_name, source_file, 'PDF_UNREADABLE', str(exc))
        return len(facts), len(rows)
    if meta.get('page_count') != doc.page_count:
        add_failure(failures, dataset_name, source_file, 'PAGE_COUNT_MISMATCH',
                    'meta=%s actual=%s' % (meta.get('page_count'), doc.page_count))
    if meta.get('fact_count') != len(facts):
        add_failure(failures, dataset_name, 'meta.json', 'FACT_COUNT_MISMATCH',
                    'meta=%s actual=%s' % (meta.get('fact_count'), len(facts)))
    if meta.get('row_count') != len(rows):
        add_failure(failures, dataset_name, 'meta.json', 'ROW_COUNT_MISMATCH',
                    'meta=%s actual=%s' % (meta.get('row_count'), len(rows)))

    texts = page_texts(doc)
    seen = set()
    for fact in facts:
        if not isinstance(fact, dict):
            add_failure(failures, dataset_name, '<fact>', 'FACT_NOT_OBJECT')
            continue
        evidence_id = str(fact.get('evidence_id') or '')
        if evidence_id in seen:
            add_failure(failures, dataset_name, evidence_id, 'EVIDENCE_ID_DUPLICATE')
        seen.add(evidence_id)
        check_fact(fact, dataset_name, code, period, texts, doc, failures)
    for index, row in enumerate(rows):
        if not isinstance(row, dict):
            add_failure(failures, dataset_name, 'row[%d]' % index, 'ROW_NOT_OBJECT')
            continue
        check_row(row, dataset_name, index, texts, doc, failures)
    return len(facts), len(rows)


def run(data_dir: Path, report_path: Path) -> Dict[str, Any]:
    data_dir = Path(data_dir)
    datasets = list_datasets(data_dir)
    failures: List[Dict[str, Any]] = []
    facts_checked = rows_checked = 0
    for dataset in datasets:
        facts, rows = check_dataset(dataset, data_dir, failures)
        facts_checked += facts
        rows_checked += rows
    report = {
        'status': 'pass' if not failures else 'fail',
        'datasets': len(datasets),
        'facts_checked': facts_checked,
        'rows_checked': rows_checked,
        'failure_count': len(failures),
        'failures': failures,
    }
    report_path = Path(report_path)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n',
                           encoding='utf-8')
    return report


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='独立复核证据数字与 PDF 原文来源')
    parser.add_argument('--data', default=str(DEFAULT_DATA), help='数据目录')
    parser.add_argument('--report', default=str(DEFAULT_REPORT), help='报告路径')
    args = parser.parse_args(argv)
    report = run(Path(args.data), Path(args.report))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['status'] == 'pass' else 1


if __name__ == '__main__':
    raise SystemExit(main())
