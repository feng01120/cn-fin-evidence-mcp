# -*- coding: utf-8 -*-
"""统一 CLI 与 MCP 的数据目录解析与错误信封。"""

import os
from pathlib import Path
from typing import Any, Dict, Optional

_PACKAGE_DIR = Path(__file__).resolve().parent
_DEMO_DATA = _PACKAGE_DIR / 'demo_data'
_REPO_CANDIDATE = _PACKAGE_DIR.parents[1]


def repo_root() -> Path:
    """开发仓库返回仓库根；安装包无法定位仓库时退回当前工作目录。"""
    candidate = _REPO_CANDIDATE
    if (candidate / 'pyproject.toml').is_file() and (candidate / 'src' / 'fin_evidence').is_dir():
        return candidate
    return Path.cwd()


def default_data_dir() -> Path:
    """优先用仓库 data/；安装包或缺少数据时退回包内 demo_data。"""
    candidate = _REPO_CANDIDATE
    if (candidate / 'pyproject.toml').is_file() and (candidate / 'data').is_dir():
        return candidate / 'data'
    return _DEMO_DATA


def resolve_data_dir(value: Optional[str] = None) -> Path:
    """显式值 > FIN_EVIDENCE_DATA > 默认目录；空字符串一律走默认。"""
    raw = value if value is not None else os.environ.get('FIN_EVIDENCE_DATA', '')
    raw = str(raw or '').strip()
    if not raw:
        return default_data_dir()
    path = Path(raw)
    if path.is_absolute():
        return path
    return (repo_root() / path).resolve()


def data_dir_error(path: Path) -> Dict[str, Any]:
    return {
        'data': None,
        'evidence': [],
        'meta': {},
        'quality': {'status': 'fail'},
        'error': {'code': 'DATA_DIR_NOT_FOUND', 'message': '数据目录不存在或不是目录',
                  'data_dir': str(path)},
    }
