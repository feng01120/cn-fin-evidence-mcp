# -*- coding: utf-8 -*-
"""环境自检：数据目录、数据集、PDF 与关键依赖版本。"""

import importlib.metadata
import platform
from pathlib import Path
from typing import Any, Dict

from . import __version__
from .paths import data_dir_error, repo_root
from .store import DatasetInvalidError, count_datasets, list_datasets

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


def _pdf_coverage(datasets, raw_dir: Path) -> Dict[str, int]:
    """统计数据集与 raw PDF 的对应关系，不解析 PDF 内容。

    datasets_with_pdf/missing 是数据集视角：source_file 存在且能在 raw/ 找到。
    pdf_meta_mismatch 是 PDF 视角：同一 PDF 被多个数据集引用，或 raw/ 中存在
    元数据未声明的 PDF；两者都说明 PDF 数量与数据集元数据不能一一对应。
    """
    raw_pdfs = {item.name for item in raw_dir.glob('*.pdf') if item.is_file()} if raw_dir.is_dir() else set()
    declared = set()
    with_pdf = 0
    missing = 0
    mismatch = 0
    for item in datasets:
        source_file = item.get('source_file')
        if (not isinstance(source_file, str) or not source_file
                or Path(source_file).name != source_file):
            missing += 1
            continue
        if not (raw_dir / source_file).is_file():
            missing += 1
            continue
        with_pdf += 1
        if source_file in declared:
            mismatch += 1
        else:
            declared.add(source_file)
    mismatch += len(raw_pdfs - declared)
    return {
        'pdfs': len(raw_pdfs),
        'datasets_with_pdf': with_pdf,
        'datasets_missing_pdf': missing,
        'pdf_meta_mismatch': mismatch,
    }


def build_report(data_dir) -> Dict[str, Any]:
    """返回 doctor 的四区块信封；数据目录不存在时返回 DATA_DIR_NOT_FOUND。"""
    path = Path(data_dir)
    if not path.is_dir():
        return data_dir_error(path)
    try:
        dataset_count = count_datasets(path)
        datasets = list_datasets(path)
    except DatasetInvalidError as exc:
        return _dataset_invalid_error(exc)
    data_source = _data_source(path)
    coverage = _pdf_coverage(datasets, path / 'raw')
    quality = 'pass'
    if data_source != 'package_demo' and (
            coverage['datasets_missing_pdf'] or coverage['pdf_meta_mismatch']):
        quality = 'warning'
    return {
        'data': {
            'data_dir': str(path.resolve()),
            'data_source': data_source,
            'python_version': platform.python_version(),
            'package_version': _package_version(),
            'datasets': dataset_count,
            'pdfs': coverage['pdfs'],
            'datasets_with_pdf': coverage['datasets_with_pdf'],
            'datasets_missing_pdf': coverage['datasets_missing_pdf'],
            'pdf_meta_mismatch': coverage['pdf_meta_mismatch'],
            'dependencies': _dependency_versions(),
        },
        'evidence': [],
        'meta': {},
        'quality': {'status': quality},
    }
