# -*- coding: utf-8 -*-
"""仓库脚本入口：复用 fin_evidence.audit 校验本地审计日志哈希链。

默认读取仓库 data/audit.jsonl；T21 之前写入的旧格式记录没有哈希，使用
--allow-legacy 时只把它们当作链前遗留前缀。成功输出 status=pass 并退出 0；
任一断链、字段篡改或格式错误退出 1，并给出具体的 1-based 行号与字段路径。
"""
import argparse
import os
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / 'src'))

from fin_evidence.audit import display_path, verify  # noqa: E402,F401


def default_path() -> Path:
    data_dir = os.environ.get('FIN_EVIDENCE_DATA')
    return (Path(data_dir) if data_dir else ROOT / 'data') / 'audit.jsonl'


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='校验 data/audit.jsonl 的 SHA-256 哈希链')
    parser.add_argument('--path', default=str(default_path()), help='审计日志路径')
    parser.add_argument('--allow-legacy', action='store_true',
                        help='允许 T21 前无哈希的旧记录作为未校验前缀')
    args = parser.parse_args(argv)
    return verify(Path(args.path), allow_legacy=args.allow_legacy)


if __name__ == '__main__':
    raise SystemExit(main())
