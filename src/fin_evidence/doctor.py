# -*- coding: utf-8 -*-
"""环境自检：数据目录、数据集、PDF 与关键依赖版本。"""

import importlib.metadata
import platform
from pathlib import Path
from typing import Any, Dict

from . import __version__
from .store import count_datasets

_DEPENDENCIES = ('mcp', 'pymupdf', 'pydantic', 'requests')


def _error(code: str, message: str, **extra) -> Dict[str, Any]:
    return {
        'data': None,
        'evidence': [],
        'meta': {},
        'quality': {'status': 'fail'},
        'error': {'code': code, 'message': message, **extra},
    }


def _package_version() -> str:
    try:
        return importlib.metadata.version('cn-fin-evidence')
    except importlib.metadata.PackageNotFoundError:
        return __version__


def _dependency_versions() -> Dict[str, str]:
    versions = {}
    for name in _DEPENDENCIES:
        try:
            versions[name] = importlib.metadata.version(name)
        except importlib.metadata.PackageNotFoundError:
            versions[name] = 'not-installed'
    return versions


def build_report(data_dir) -> Dict[str, Any]:
    """返回 doctor 的四区块信封；数据目录不存在时返回 DATA_DIR_NOT_FOUND。"""
    path = Path(data_dir)
    if not path.is_dir():
        return _error('DATA_DIR_NOT_FOUND', '数据目录不存在或不是目录',
                      data_dir=str(path))
    dataset_count = count_datasets(path)
    raw_dir = path / 'raw'
    pdfs = sum(1 for item in raw_dir.glob('*.pdf') if item.is_file()) if raw_dir.is_dir() else 0
    return {
        'data': {
            'data_dir': str(path.resolve()),
            'python_version': platform.python_version(),
            'package_version': _package_version(),
            'datasets': dataset_count,
            'pdfs': pdfs,
            'dependencies': _dependency_versions(),
        },
        'evidence': [],
        'meta': {},
        'quality': {'status': 'pass'},
    }
