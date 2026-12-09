# -*- coding: utf-8 -*-
"""命令行入口：构建数据集、检查结果、启动 MCP Server。"""

import argparse
import json
import os
from pathlib import Path

from .audit import verify as verify_audit
from .doctor import build_report
from .extract import build_dataset, snippet_hit_rate
from .mapping import METRICS, REQUIRED_METRICS
from .models import Company
from .paths import data_dir_error, resolve_data_dir
from .ratios import compute_ratios, run_checks
from .store import list_datasets, load_dataset, save_dataset


def _data_dir(args):
    return resolve_data_dir(getattr(args, 'data', None))


def _print_data_error(path):
    print(json.dumps(data_dir_error(path), ensure_ascii=False, indent=2))
    return 2


def cmd_build(args):
    company = Company(code=args.code, name=args.name, short_name=args.short_name or args.name)
    facts, rows, meta = build_dataset(
        args.pdf, company, args.period,
        report_date=args.report_date or ('%s-12-31' % args.period),
        announce_date=args.announce_date or '',
        source_url=args.source_url or None,
    )
    ratios = compute_ratios(company, args.period, facts)
    checks = run_checks(facts)
    passed = sum(1 for c in checks if c.status == 'pass')
    failed = sum(1 for c in checks if c.status == 'fail')
    expected = [m.key for m in METRICS if m.key in REQUIRED_METRICS]
    present = [f.metric for f in facts if f.value is not None]
    metric_cov = round(len(set(present) & set(expected)) / max(1, len(expected)), 4)
    snippet_rate = snippet_hit_rate(args.pdf, facts)
    meta.coverage = {
        'metric_coverage': metric_cov,
        'fact_count': len(facts),
        'expected_metrics': len(expected),
        'snippet_hit_rate': snippet_rate,
        'check_pass_rate': round(passed / len(checks), 4) if checks else 0.0,
        'check_fail': failed,
        'missing_required': sorted(set(expected) - set(present)),
    }
    meta.coverage['score'] = round((metric_cov + snippet_rate + meta.coverage['check_pass_rate']) / 3, 4)
    meta.coverage_score = meta.coverage['score']
    if failed or metric_cov < 0.8 or snippet_rate < 0.95:
        meta.quality_gate = 'fail'
    elif metric_cov < 0.95:
        meta.quality_gate = 'warning'
    else:
        meta.quality_gate = 'pass'
    out = save_dataset(_data_dir(args), facts, rows, meta, ratios, checks)
    fails = [c for c in checks if c.status == 'fail']
    print(json.dumps({
        'dataset': str(out), 'facts': len(facts), 'rows': len(rows), 'ratios': len(ratios),
        'checks': {'pass': sum(1 for c in checks if c.status == 'pass'),
                   'warning': sum(1 for c in checks if c.status == 'warning'),
                   'fail': len(fails)},
        'coverage': meta.coverage,
        'missing_metrics': [m.name for m in METRICS if m.key not in set(present)],
        'quality_gate': meta.quality_gate,
        'failed_checks': [{'check': c.check, 'detail': c.detail, 'diff': c.diff} for c in fails],
    }, ensure_ascii=False, indent=2))
    return 0 if meta.quality_gate in ('pass', 'warning') and not fails else 1


def cmd_inspect(args):
    data_dir = _data_dir(args)
    if not data_dir.is_dir():
        return _print_data_error(data_dir)
    ds = load_dataset(data_dir, args.code, args.period)
    for f in ds['facts']:
        print('%-28s %-22s %18s  第%s页  %s' % (
            f['metric'], f['metric_name'],
            ('%.2f' % f['value']) if f['value'] is not None else '缺失',
            f['page'], f['snippet'][:60]))
    print('\n--- 比率 ---')
    for r in ds['ratios']:
        print('%-22s %10s %s' % (r['name'], ('%.2f' % r['value']) if r['value'] is not None else '缺失', r['unit']))
    print('\n--- 校验 ---')
    for c in ds['checks']:
        print('[%s] %s: %s' % (c['status'], c['check'], c['detail']))


def cmd_list(args):
    data_dir = _data_dir(args)
    if not data_dir.is_dir():
        return _print_data_error(data_dir)
    print(json.dumps(list_datasets(data_dir), ensure_ascii=False, indent=2))


def cmd_doctor(args):
    report = build_report(_data_dir(args))
    print(json.dumps(report, ensure_ascii=False, indent=2))
    code = (report.get('error') or {}).get('code')
    return 2 if code == 'DATA_DIR_NOT_FOUND' else (1 if code else 0)


def cmd_demo(args):
    from .demo import main as demo_main
    return demo_main()


def cmd_audit_verify(args):
    path = Path(args.path) if args.path else _data_dir(args) / 'audit.jsonl'
    return verify_audit(path, allow_legacy=args.allow_legacy)


def cmd_chain(args):
    """审计链：查看/校验当前状态，或把当前状态封印下来。"""
    from . import hashchain

    base = Path(args.data)
    if args.action == 'seal':
        doc = hashchain.seal(base)
        print(json.dumps({'sealed': True, 'entries': doc['entries'], 'head': doc['head'],
                          'datasets': len(doc['datasets']), 'keyed': doc['keyed'],
                          'sealed_at': doc['sealed_at']}, ensure_ascii=False, indent=2))
        return 0
    report = hashchain.status(base)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['overall'] in ('pass', 'unsealed', 'empty') else 1


def cmd_serve(args):
    data_path = _data_dir(args)
    if not data_path.is_dir():
        return _print_data_error(data_path)
    os.environ['FIN_EVIDENCE_DATA'] = str(data_path)
    from .server import main
    main()


def main():
    ap = argparse.ArgumentParser(prog='fin-evidence', description='A 股财报证据链 MCP')
    ap.add_argument('--data', default=None,
                    help='数据集目录；默认仓库 data/，也可用 FIN_EVIDENCE_DATA 指定')
    sub = ap.add_subparsers(dest='cmd', required=True)

    b = sub.add_parser('build', help='从年报 PDF 构建数据集')
    b.add_argument('--pdf', required=True)
    b.add_argument('--code', required=True)
    b.add_argument('--name', required=True)
    b.add_argument('--short-name', default='')
    b.add_argument('--period', required=True)
    b.add_argument('--report-date', default='', help='报告期末，如 2025-12-31；默认 <period>-12-31')
    b.add_argument('--announce-date', default='', help='公告披露日，如 2026-04-17')
    b.add_argument('--source-url', default='', help='年报原始链接')
    b.set_defaults(func=cmd_build)

    i = sub.add_parser('inspect', help='查看已构建的数据')
    i.add_argument('--code', required=True)
    i.add_argument('--period', required=True)
    i.set_defaults(func=cmd_inspect)

    l = sub.add_parser('list', help='列出数据集')
    l.set_defaults(func=cmd_list)

    doc = sub.add_parser('doctor', help='环境自检：数据目录、数据集、PDF 与依赖版本')
    doc.set_defaults(func=cmd_doctor)

    d = sub.add_parser('demo', help='30 秒证据链演示（无需 PDF）')
    d.set_defaults(func=cmd_demo)

    audit = sub.add_parser('audit', help='审计日志维护')
    audit_sub = audit.add_subparsers(dest='audit_cmd', required=True)
    audit_verify = audit_sub.add_parser('verify', help='校验审计日志 SHA-256 哈希链')
    audit_verify.add_argument('--path', default=None,
                              help='审计日志路径；默认 <data>/audit.jsonl')
    audit_verify.add_argument('--allow-legacy', action='store_true',
                              help='允许 T21 前无哈希的旧记录作为未校验前缀')
    audit_verify.set_defaults(func=cmd_audit_verify)

    c = sub.add_parser('chain', help='审计链：status 查看/校验，seal 封印当前状态')
    c.add_argument('action', choices=['status', 'seal'], nargs='?', default='status')
    c.set_defaults(func=cmd_chain)

    s = sub.add_parser('serve', help='启动 MCP Server（stdio）')
    s.set_defaults(func=cmd_serve)

    args = ap.parse_args()
    return args.func(args) or 0


if __name__ == '__main__':
    raise SystemExit(main())
