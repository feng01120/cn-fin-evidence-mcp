# -*- coding: utf-8 -*-
"""环境自检：数据目录、数据集、PDF 与关键依赖版本。"""

import importlib.metadata
import platform
from pathlib import Path
from typing import Any, Dict

from . import __version__
from .paths import data_dir_error, repo_root
from .store import DatasetInvalidError, count_datasets

_DEPENDENCIES = ('mcp', 'pymupdf', 'pydantic', 'requests')
_PACKAGE_DEMO = (Path(__file__).resolve().parent / 'demo_data').resolve()


def _data_source(path: Path) -> str:
    resolved = path.resolve()
    if resolved == _PACKAGE_DEMO:
        return 'package_demo'
    if resolved == (repo_root() / 'data').resolve():
        return 'repo'
    return 'custom'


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


def _dataset_invalid_error(exc: DatasetInvalidError) -> Dict[str, Any]:
    return {
        'data': None,
        'evidence': [],
        'meta': {},
        'quality': {'status': 'fail'},
        'error': {
            'code': 'DATASET_INVALID',
            'message': str(exc),
            'file': exc.file,
        },
    }


def build_report(data_dir) -> Dict[str, Any]:
    """返回 doctor 的四区块信封；数据目录不存在时返回 DATA_DIR_NOT_FOUND。"""
    path = Path(data_dir)
    if not path.is_dir():
        return data_dir_error(path)
    try:
        dataset_count = count_datasets(path)
    except DatasetInvalidError as exc:
        return _dataset_invalid_error(exc)
    raw_dir = path / 'raw'
    pdfs = sum(1 for item in raw_dir.glob('*.pdf') if item.is_file()) if raw_dir.is_dir() else 0
    return {
        'data': {
            'data_dir': str(path.resolve()),
            'data_source': _data_source(path),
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
