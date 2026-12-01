# -*- coding: utf-8 -*-
"""本地数据集读写与审计日志。"""

import hashlib
import json
import os
import re
import threading
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional

from .models import CheckResult, DatasetMeta, Evidence, Ratio, RawRow
from . import review

DATE_RE = re.compile(r'^\d{4}-\d{2}-\d{2}$')


def normalize_report_date(period: str) -> str:
    period = str(period)
    return period if DATE_RE.match(period) else '%s-12-31' % period


def _candidates(base: Path, code: str, period: str, announce_date: str = '') -> List[Path]:
    base = Path(base)
    report_date = normalize_report_date(period)
    out: List[Path] = []
    if announce_date:
        out += [base / code / report_date / announce_date, base / code / str(period) / announce_date]
    out += [base / code / report_date, base / code / str(period)]
    return out


def dataset_dir(base: Path, code: str, period: str, announce_date: str = '') -> Path:
    """优先按 (report_date, announce_date) 定位；兼容旧的 code/period 目录。"""
    base = Path(base)
    report_date = normalize_report_date(period)
    new_parent = base / code / report_date
    old = base / code / str(period)
    if announce_date:
        for exact in (new_parent / announce_date, old / announce_date):
            if (exact / 'meta.json').exists():
                return exact
    if new_parent.exists():
        subs = [p for p in new_parent.iterdir() if p.is_dir() and (p / 'meta.json').exists()]
        if subs:
            if announce_date:
                for p in subs:
                    if p.name == announce_date:
                        return p
            return sorted(subs, key=lambda p: p.name)[-1]
    if (old / 'meta.json').exists():
        return old
    return new_parent / announce_date if announce_date else old

def save_dataset(base: Path, facts: List[Evidence], rows: List[RawRow],
                 meta: DatasetMeta, ratios: List[Ratio], checks: List[CheckResult]) -> Path:
    base = Path(base)
    if meta.report_date and meta.announce_date:
        d = base / meta.company.code / meta.report_date / meta.announce_date
    else:
        d = base / meta.company.code / meta.period
    d.mkdir(parents=True, exist_ok=True)
    (d / 'facts.json').write_text(json.dumps([f.model_dump(mode='json') for f in facts],
                                             ensure_ascii=False, indent=2), encoding='utf-8')
    (d / 'rows.json').write_text(json.dumps([r.model_dump(mode='json') for r in rows],
                                            ensure_ascii=False, indent=2), encoding='utf-8')
    (d / 'ratios.json').write_text(json.dumps([r.model_dump(mode='json') for r in ratios],
                                              ensure_ascii=False, indent=2), encoding='utf-8')
    (d / 'checks.json').write_text(json.dumps([c.model_dump(mode='json') for c in checks],
                                              ensure_ascii=False, indent=2), encoding='utf-8')
    (d / 'meta.json').write_text(json.dumps(meta.model_dump(mode='json'), ensure_ascii=False, indent=2),
                                 encoding='utf-8')
    return d


class DatasetInvalidError(ValueError):
    """数据集 JSON 存在但无法解析，或根节点类型不符合约定。"""

    def __init__(self, path: Path, reason: str):
        self.file = Path(path).name
        super().__init__('%s %s' % (self.file, reason))


_TYPE_LABELS = {dict: '对象', list: '数组'}


def _read(path: Path, default, expected_type=None):
    if not path.exists():
        return default
    try:
        payload = json.loads(path.read_text(encoding='utf-8'))
    except json.JSONDecodeError as exc:
        raise DatasetInvalidError(path, '不是合法 JSON（第 %d 行）' % exc.lineno) from exc
    except UnicodeDecodeError as exc:
        raise DatasetInvalidError(path, '不是 UTF-8 编码') from exc
    if expected_type is not None and not isinstance(payload, expected_type):
        label = _TYPE_LABELS.get(expected_type, expected_type.__name__)
        raise DatasetInvalidError(path, 'JSON 根节点必须是%s' % label)
    return payload


def structured_fact(meta: Dict[str, Any], entry: Dict[str, Any],
                    reviewed: bool = False) -> Dict[str, Any]:
    """把结构化指标转成事实对象；页码/片段显式为空，quality=warning。"""
    company = meta.get('company', {})
    code = company.get('code', '')
    period = meta.get('period', '')
    metric = entry.get('metric', '')
    quality = entry.get('quality') or {
        'status': 'warning', 'checks': ['no_page_evidence'],
        'messages': ['结构化接口数据，无年报页码证据'],
    }
    if reviewed and (entry.get('cross_check') or {}).get('status') == 'restatement_material':
        quality = {
            'status': 'warning',
            'checks': ['no_page_evidence', 'reviewed_restatement'],
            'messages': [
                '结构化接口数据，无年报页码证据；不得冒充 verified',
                '该后发披露差异已逐项复核为真实追溯，按 pass_with_restatement 处理；原始 quality=fail 保留在 structured.json 中作为审计信号',
            ],
        }
    return {
        'evidence_id': '%s-%s-%s-structured' % (code, period, metric),
        'company': company,
        'report_date': meta.get('report_date', ''),
        'announce_date': meta.get('announce_date', ''),
        'evidence_level': 'structured',
        'source_type': 'structured_api',
        'source_url': entry.get('source_url'),
        'period': period,
        'metric': metric,
        'metric_name': entry.get('metric_name', metric),
        'value': entry.get('value'),
        'prior_value': None,
        'unit': entry.get('unit', '元'),
        'page': None,
        'printed_page': None,
        'snippet': '',
        'bbox': None,
        'source_file': 'eastmoney:%s' % entry.get('report_name', ''),
        'statement': entry.get('statement', ''),
        'item_raw': entry.get('api_field', ''),
        'note': ((entry.get('quality') or {}).get('messages') or [''])[0],
        'value_type': 'disclosed',
        'zero_type': None,
        'formula': None,
        'inputs': None,
        'quality': quality,
        'subject_check': {
            'status': 'pass', 'checks': ['api_field_mapped'], 'messages': [],
        },
        'cross_check': entry.get('cross_check'),
    }


def sina_fact(meta: Dict[str, Any], entry: Dict[str, Any],
              comparison: Optional[Dict[str, Any]] = None,
              reviewed: bool = False) -> Dict[str, Any]:
    """把新浪第二源转成事实对象；只在东方财富 structured 缺值后兜底。

    新浪同样没有年报页码，`evidence=[]`、`quality` 至少为 warning。若三源比对
    把它判为重大差异/隔离，quality 直接 fail；已复核的真实追溯除外。
    """
    company = meta.get('company', {})
    code = company.get('code', '')
    period = meta.get('period', '')
    metric = entry.get('metric', '')
    status = (comparison or {}).get('status', 'unverified')
    failed = status in ('restatement_material', 'verified_isolated', 'warning')
    if reviewed and status == 'restatement_material':
        failed = False
    qstatus = 'fail' if failed else 'warning'
    messages = ['第二结构化源（新浪）数据；无年报页码证据，不能替代 verified']
    checks = ['no_page_evidence']
    if failed:
        messages.append('三源比对状态为 %s；该兜底值不可直接采用' % status)
        checks.append('cross_source_fail')
    if reviewed and status == 'restatement_material':
        messages.append('该后发披露差异已逐项复核为真实追溯，按 pass_with_restatement 处理')
        checks.append('reviewed_restatement')
    return {
        'evidence_id': '%s-%s-%s-sina' % (code, period, metric),
        'company': company,
        'report_date': meta.get('report_date', ''),
        'announce_date': meta.get('announce_date', ''),
        'evidence_level': 'structured',
        'source_type': 'structured_api',
        'source_provider': 'sina',
        'source_url': entry.get('source_url'),
        'period': period,
        'metric': metric,
        'metric_name': entry.get('metric_name', metric),
        'value': entry.get('value'),
        'prior_value': None,
        'unit': entry.get('unit', '元'),
        'page': None,
        'printed_page': None,
        'snippet': '',
        'bbox': None,
        'source_file': 'sina:%s' % entry.get('statement', ''),
        'statement': entry.get('statement', ''),
        'item_raw': entry.get('source_label', ''),
        'note': messages[-1],
        'value_type': 'disclosed',
        'zero_type': None,
        'formula': None,
        'inputs': None,
        'quality': {
            'status': qstatus,
            'checks': ['no_page_evidence'] + (['cross_source_fail'] if failed else []),
            'messages': messages,
        },
        'subject_check': {'status': 'pass', 'checks': ['api_field_mapped'], 'messages': []},
        'cross_check': {'status': status, **(comparison or {})},
    }


def load_dataset(base: Path, code: str, period: str, announce_date: str = '') -> Dict[str, Any]:
    d = dataset_dir(base, code, period, announce_date)
    if not (d / 'meta.json').exists():
        raise FileNotFoundError('%s/%s 数据集不存在' % (code, period))
    meta = _read(d / 'meta.json', None, dict)
    facts = _read(d / 'facts.json', [], list)
    # 先校验核心 meta/facts，损坏的附加文件也可能让下游工具拿到半成品。
    structured_doc = _read(d / 'structured.json', {}, dict)
    structured = structured_doc.get('metrics', {})
    structured_facts = [structured_fact(
        meta, e, review.is_confirmed(base, meta.get('company', {}).get('code', ''),
                                    meta.get('period', ''), metric))
        for metric, e in structured.items()]
    sina_doc = _read(d / 'sina.json', {}, dict)
    sina_metrics = sina_doc.get('metrics', {})
    sina_comparison = sina_doc.get('comparison', {})
    sina_facts = [sina_fact(
        meta, e, sina_comparison.get(metric),
        review.is_confirmed(base, meta.get('company', {}).get('code', ''),
                            meta.get('period', ''), metric))
        for metric, e in sina_metrics.items()]
    return {
        'meta': meta,
        'facts': facts,
        'rows': _read(d / 'rows.json', [], list),
        'ratios': _read(d / 'ratios.json', [], list),
        'checks': _read(d / 'checks.json', [], list),
        'structured': structured_doc,
        'structured_facts': structured_facts,
        'sina_facts': sina_facts,
        'sina': sina_doc,
        'second_source': sina_comparison,
        'dir': str(d),
    }


def count_datasets(base: Path) -> int:
    """只统计数据集的去重数量，不加载 structured/sina/review。"""
    base = Path(base)
    if not base.is_dir():
        return 0
    records = set()

    def add(meta_path: Path, fallback_code: str):
        meta = _read(meta_path, None, dict)
        if not meta:
            return
        code = meta.get('company', {}).get('code', fallback_code)
        report_date = meta.get('report_date') or normalize_report_date(meta.get('period', ''))
        records.add((code, report_date))

    for company in os.scandir(base):
        if (not company.is_dir() or company.name == 'raw'
                or company.name.startswith('_')):
            continue
        for report in os.scandir(company.path):
            if not report.is_dir():
                continue
            meta_path = Path(report.path) / 'meta.json'
            if meta_path.is_file():
                add(meta_path, company.name)
                continue
            for announce in os.scandir(report.path):
                if not announce.is_dir():
                    continue
                meta_path = Path(announce.path) / 'meta.json'
                if meta_path.is_file():
                    add(meta_path, company.name)
    return len(records)


def list_datasets(base: Path) -> List[Dict[str, Any]]:
    base = Path(base)
    if not base.exists():
        return []
    metas = list(base.glob('*/*/meta.json')) + list(base.glob('*/*/*/meta.json'))
    records: Dict[tuple, Dict[str, Any]] = {}
    for meta_path in sorted(set(metas)):
        rel = meta_path.relative_to(base)
        if any(part == 'raw' or part.startswith('_') for part in rel.parts):
            continue
        meta = _read(meta_path, None, dict)
        if not meta:
            continue
        d = meta_path.parent
        _read(d / 'facts.json', [], list)
        code = meta.get('company', {}).get('code', d.parent.name)
        report_date = meta.get('report_date') or normalize_report_date(meta.get('period', ''))
        structured_doc = _read(d / 'structured.json', {}, dict)
        structured_count = len(structured_doc.get('metrics', {}))
        sina_doc = _read(d / 'sina.json', {}, dict)
        sina_count = len(sina_doc.get('metrics', {}))
        sina_cross = sina_doc.get('cross_check', {})
        sina_comparison = sina_doc.get('comparison', {})
        structured_metrics = structured_doc.get('metrics', {})
        material = set()
        for metric, item in structured_metrics.items():
            if (item.get('cross_check') or {}).get('status') == 'restatement_material':
                material.add(metric)
        for metric, row in sina_comparison.items():
            if (row or {}).get('status') == 'restatement_material':
                material.add(metric)
        split = review.material_metrics(
            base, meta.get('company', {}).get('code', d.parent.name),
            meta.get('period', ''), material)
        if sina_cross.get('verified_isolated'):
            cross_source_gate = 'fail'
        elif split['unreviewed']:
            cross_source_gate = 'fail'
        elif split['reviewed']:
            cross_source_gate = 'pass_with_restatement'
        elif sina_cross.get('warning'):
            cross_source_gate = 'warning'
        else:
            cross_source_gate = 'pass'
        item = {
            'code': meta.get('company', {}).get('code', d.parent.name),
            'period': meta.get('period', ''),
            'report_date': meta.get('report_date', ''),
            'announce_date': meta.get('announce_date', ''),
            'dataset_id': meta.get('dataset_id', ''),
            'evidence_level': meta.get('evidence_level', 'verified'),
            'company': meta.get('company', {}),
            'fact_count': meta.get('fact_count'),
            'row_count': meta.get('row_count'),
            'coverage_score': meta.get('coverage_score', 0),
            'quality_gate': meta.get('quality_gate', ''),
            'structured_count': structured_count,
            'second_source_count': sina_count,
            'cross_source_gate': cross_source_gate,
            'cross_source_review': split,
            'path': str(d),
            'source_file': meta.get('source_file'),
        }
        # 同一 code + 报告期只保留新结构（带 announce_date）的一条，避免旧目录重复计数。
        key = (code, report_date)
        if key not in records or meta.get('announce_date'):
            records[key] = item
    return sorted(records.values(), key=lambda x: (x['code'], x['report_date']))


def find_fact(dataset: Dict[str, Any], evidence_id: str) -> Optional[Dict[str, Any]]:
    for f in dataset.get('facts', []):
        if f.get('evidence_id') == evidence_id:
            return f
    for f in dataset.get('structured_facts', []):
        if f.get('evidence_id') == evidence_id:
            return f
    for f in dataset.get('sina_facts', []):
        if f.get('evidence_id') == evidence_id:
            return f
    return None


def find_fact_by_metric(dataset: Dict[str, Any], metric: str) -> Optional[Dict[str, Any]]:
    for f in dataset.get('facts', []):
        if f.get('metric') == metric:
            return f
    return None


def find_structured_fact(dataset: Dict[str, Any], metric: str) -> Optional[Dict[str, Any]]:
    for f in dataset.get('structured_facts', []):
        if f.get('metric') == metric:
            return f
    return None


def find_sina_fact(dataset: Dict[str, Any], metric: str) -> Optional[Dict[str, Any]]:
    for f in dataset.get('sina_facts', []):
        if f.get('metric') == metric:
            return f
    return None


AUDIT_TEXT_LIMIT = 40
AUDIT_ARG_KEYS = frozenset({
    'stock_code', 'period', 'statement', 'items', 'cursor', 'limit',
    'announce_date', 'ratio', 'evidence_id', 'metric', 'claimed_value', 'tolerance',
})
_PATH_MARKERS = ('/', '\\', '~', '／', '＼')
AUDIT_GENESIS = '0' * 64
AUDIT_CHAIN_FIELDS = ('time', 'tool', 'args', 'status', 'prev_hash')
AUDIT_FIELDS = frozenset(AUDIT_CHAIN_FIELDS + ('record_hash',))
_AUDIT_LOCK = threading.Lock()


def summarize_audit_args(args: Dict[str, Any]) -> Dict[str, Any]:
    """只保留可枚举的参数摘要；自由文本不落原文，路径一律替换。"""
    summary: Dict[str, Any] = {}
    for key in sorted(args or {}):
        if key not in AUDIT_ARG_KEYS:
            continue
        value = args[key]
        if key == 'items':
            text = str(value or '')
            summary['items'] = {'count': len([p for p in text.split(',') if p.strip()])}
        elif isinstance(value, bool) or value is None:
            summary[key] = value
        elif isinstance(value, (int, float)):
            summary[key] = value
        elif isinstance(value, str):
            text = ' '.join(value.split())
            if any(marker in text for marker in _PATH_MARKERS):
                summary[key] = '<path>'
            else:
                summary[key] = text[:AUDIT_TEXT_LIMIT] + ('...' if len(text) > AUDIT_TEXT_LIMIT else '')
        else:
            summary[key] = '<%s>' % type(value).__name__
    return summary


def audit_record_hash(record: Dict[str, Any]) -> str:
    """按固定字段和排序序列化后计算 SHA-256；不含 record_hash 自身。"""
    payload = {key: record.get(key) for key in AUDIT_CHAIN_FIELDS}
    text = json.dumps(payload, ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'))
    return hashlib.sha256(text.encode('utf-8')).hexdigest()


def _last_audit_hash(path: Path) -> str:
    """返回最后一条哈希记录的 record_hash；旧格式尾部则从新链首开始。"""
    if not path.exists():
        return AUDIT_GENESIS
    last = None
    last_hash = None
    with path.open('r', encoding='utf-8') as f:
        for line in f:
            if not line.strip():
                continue
            try:
                record = json.loads(line)
            except json.JSONDecodeError as exc:
                raise ValueError('audit log last record is not valid JSON: %s' % exc)
            if not isinstance(record, dict):
                raise ValueError('audit log record must be a JSON object')
            last = record
            if 'record_hash' in record:
                last_hash = record['record_hash']
    if last is None:
        return AUDIT_GENESIS
    if 'record_hash' in last:
        value = last.get('record_hash')
        if not isinstance(value, str) or not re.fullmatch(r'[0-9a-f]{64}', value):
            raise ValueError('audit log record_hash must be 64 lowercase hex characters')
        return value
    if 'prev_hash' in last:
        raise ValueError('audit log tail has prev_hash without record_hash')
    if last_hash is not None:
        raise ValueError('legacy audit record appears after a hashed chain')
    # T21 之前写入的旧记录没有哈希；新链从全零前驱重新开始。
    return AUDIT_GENESIS


def append_audit(base: Path, record: Dict[str, Any]) -> None:
    """写入固定字段审计记录，并串到上一条的 record_hash 上。"""
    unexpected = sorted(set(record) - {'tool', 'args', 'status'})
    if unexpected:
        raise ValueError('audit record fields not allowed: %s' % ', '.join(unexpected))
    base = Path(base)
    base.mkdir(parents=True, exist_ok=True)
    path = base / 'audit.jsonl'
    with _AUDIT_LOCK:
        item = {
            'time': datetime.now().astimezone().isoformat(timespec='seconds'),
            'tool': str(record.get('tool') or '')[:AUDIT_TEXT_LIMIT],
            'args': summarize_audit_args(record.get('args') or {}),
            'status': str(record.get('status') or '')[:AUDIT_TEXT_LIMIT],
            'prev_hash': _last_audit_hash(path),
        }
        item['record_hash'] = audit_record_hash(item)
        with path.open('a', encoding='utf-8') as f:
            f.write(json.dumps(item, ensure_ascii=False) + '\n')
