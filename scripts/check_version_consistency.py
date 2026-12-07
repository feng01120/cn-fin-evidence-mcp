#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""检查发布版本号在五个位置是否一致。

核对：
1. pyproject.toml 的 [project].version；
2. fin_evidence.__version__；
3. CHANGELOG.md 的最新版本，且所有版本标题格式统一、按降序排列；
4. docs/RELEASE_NOTES.md 的标题；
5. README.md 的发布链接文字。

任一文件缺失、格式漂移或版本不一致都退出 1。只读检查，不修改任何文件。
"""
import argparse
import importlib.util
import re
from collections import Counter
from datetime import date
from pathlib import Path
from typing import Dict, List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
PYPROJECT = Path('pyproject.toml')
PACKAGE_INIT = Path('src/fin_evidence/__init__.py')
CHANGELOG = Path('CHANGELOG.md')
RELEASE_NOTES = Path('docs/RELEASE_NOTES.md')
README = Path('README.md')

PROJECT_VERSION_RE = re.compile(r'^version\s*=\s*["\']([^"\']+)["\']', re.MULTILINE)
CHANGELOG_HEADING_RE = re.compile(
    r'^## v(\d+\.\d+\.\d+) - (\d{4}-\d{2}-\d{2})$')
RELEASE_NOTES_HEADING_RE = re.compile(r'^# v(\d+\.\d+\.\d+) Release Notes$')
README_RELEASE_LINK_RE = re.compile(
    r'\[v(\d+\.\d+\.\d+) Release Notes\]\(docs/RELEASE_NOTES\.md\)')

SOURCE_LABELS = (
    ('pyproject', 'pyproject.toml'),
    ('package', 'fin_evidence.__version__'),
    ('changelog', 'CHANGELOG.md'),
    ('release_notes', 'docs/RELEASE_NOTES.md'),
    ('readme', 'README.md'),
)
DRIFT_CODES = {
    'pyproject': 'PYPROJECT_DRIFT',
    'package': 'PACKAGE_DRIFT',
    'changelog': 'CHANGELOG_DRIFT',
    'release_notes': 'RELEASE_NOTES_DRIFT',
    'readme': 'README_RELEASE_DRIFT',
}


def read_text(path: Path) -> Optional[str]:
    try:
        return path.read_text(encoding='utf-8')
    except OSError:
        return None


def read_project_version(root: Path) -> Tuple[Optional[str], List[str]]:
    path = root / PYPROJECT
    text = read_text(path)
    if text is None:
        return None, ['PYPROJECT_MISSING: %s' % PYPROJECT]
    parts = text.split('[project]', 1)
    if len(parts) != 2:
        return None, ['PYPROJECT_SECTION_MISSING: [project]']
    section = parts[1].split('\n[', 1)[0]
    match = PROJECT_VERSION_RE.search(section)
    if not match:
        return None, ['PYPROJECT_VERSION_MISSING: [project].version']
    return match.group(1).strip(), []


def read_package_version(root: Path) -> Tuple[Optional[str], List[str]]:
    path = root / PACKAGE_INIT
    if not path.is_file():
        return None, ['PACKAGE_INIT_MISSING: %s' % PACKAGE_INIT]
    try:
        spec = importlib.util.spec_from_file_location(
            'fin_evidence_version_consistency_probe', path)
        if spec is None or spec.loader is None:
            return None, ['PACKAGE_INIT_INVALID: %s' % PACKAGE_INIT]
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
    except (ImportError, OSError, SyntaxError) as exc:
        return None, ['PACKAGE_INIT_INVALID: %s' % exc]
    version = getattr(module, '__version__', None)
    if not isinstance(version, str) or not version.strip():
        return None, ['PACKAGE_VERSION_MISSING: __version__']
    return version.strip(), []


def parse_changelog(text: str) -> Tuple[Optional[List[str]], List[str]]:
    """解析所有二级标题版本，返回 (versions, problems)。"""
    versions: List[str] = []
    problems: List[str] = []
    for line_no, line in enumerate(text.splitlines(), 1):
        stripped = line.strip()
        if not stripped.startswith('## '):
            continue
        match = CHANGELOG_HEADING_RE.fullmatch(stripped)
        if not match:
            problems.append('CHANGELOG_HEADING_FORMAT: line %d: %s'
                            % (line_no, stripped))
            continue
        version, released_at = match.groups()
        try:
            date.fromisoformat(released_at)
        except ValueError:
            problems.append('CHANGELOG_DATE_INVALID: line %d: %s'
                            % (line_no, released_at))
            continue
        versions.append(version)

    if not versions:
        problems.append('CHANGELOG_VERSION_MISSING: 未找到 ## vX.Y.Z - YYYY-MM-DD 标题')
        return None, problems

    counts = Counter(versions)
    for version, count in sorted(counts.items()):
        if count > 1:
            problems.append('CHANGELOG_VERSION_DUPLICATE: %s (%d)' % (version, count))

    parsed = [tuple(int(part) for part in version.split('.')) for version in versions]
    if parsed != sorted(parsed, reverse=True):
        problems.append('CHANGELOG_VERSION_ORDER: 版本标题必须按降序排列')
    return versions, problems


def read_changelog_version(root: Path) -> Tuple[Optional[str], List[str]]:
    path = root / CHANGELOG
    text = read_text(path)
    if text is None:
        return None, ['CHANGELOG_MISSING: %s' % CHANGELOG]
    versions, problems = parse_changelog(text)
    if not versions:
        return None, problems
    return versions[0], problems


def read_release_notes_version(root: Path) -> Tuple[Optional[str], List[str]]:
    path = root / RELEASE_NOTES
    text = read_text(path)
    if text is None:
        return None, ['RELEASE_NOTES_MISSING: %s' % RELEASE_NOTES]
    first_line = next((line.strip().lstrip('\ufeff') for line in text.splitlines()
                       if line.strip()), '')
    match = RELEASE_NOTES_HEADING_RE.fullmatch(first_line)
    if not match:
        return None, ['RELEASE_NOTES_TITLE_INVALID: 期望 "# vX.Y.Z Release Notes"']
    return match.group(1), []


def read_readme_release_version(root: Path) -> Tuple[Optional[str], List[str]]:
    path = root / README
    text = read_text(path)
    if text is None:
        return None, ['README_MISSING: %s' % README]
    matches = README_RELEASE_LINK_RE.findall(text)
    if not matches:
        return None, ['README_RELEASE_LINK_MISSING: 未找到 vX.Y.Z Release Notes 链接']
    if len(matches) > 1:
        return None, ['README_RELEASE_LINK_DUPLICATE: 找到 %d 个发布链接' % len(matches)]
    return matches[0], []


def compare_versions(versions: Dict[str, str]) -> List[str]:
    """多数版本作为基准，只有单个来源漂移时给出精确诊断。"""
    counts = Counter(versions.values())
    if len(counts) == 1:
        return []
    if len(counts) == 2:
        ordered = counts.most_common()
        majority, majority_count = ordered[0]
        minority, minority_count = ordered[1]
        if majority_count >= 4 and minority_count == 1:
            outliers = [key for key, value in versions.items() if value == minority]
            if len(outliers) == 1:
                key = outliers[0]
                return ['%s: %s=%s != 其他来源 %s'
                        % (DRIFT_CODES[key], key, minority, majority)]
    return ['VERSION_MISMATCH: ' + ', '.join(
        '%s=%s' % (label, versions[key]) for key, label in SOURCE_LABELS
        if key in versions)]


def check_repository(root: Path = ROOT) -> dict:
    root = Path(root).expanduser().resolve()
    problems: List[str] = []
    sources: Dict[str, Optional[str]] = {}

    readers = (
        ('pyproject', read_project_version),
        ('package', read_package_version),
        ('changelog', read_changelog_version),
        ('release_notes', read_release_notes_version),
        ('readme', read_readme_release_version),
    )
    for key, reader in readers:
        version, reader_problems = reader(root)
        sources[key] = version
        problems.extend(reader_problems)

    complete = {key: value for key, value in sources.items() if value}
    if len(complete) == len(readers):
        problems.extend(compare_versions(complete))

    return {
        'status': 'pass' if not problems else 'fail',
        'versions': sources,
        'problems': problems,
    }


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(
        description='检查 pyproject、包版本、CHANGELOG、Release Notes 与 README 发布链接')
    parser.add_argument('--root', default=str(ROOT), help='仓库根目录')
    args = parser.parse_args(argv)

    result = check_repository(Path(args.root))
    if result['status'] == 'pass':
        print('PASS 版本一致性: ' + ', '.join(
            '%s=%s' % (label, result['versions'][key])
            for key, label in SOURCE_LABELS))
        return 0

    print('FAIL 版本一致性: %d 个问题' % len(result['problems']))
    for problem in result['problems']:
        print('  ' + problem)
    print('  versions: ' + ', '.join(
        '%s=%s' % (label, result['versions'].get(key))
        for key, label in SOURCE_LABELS))
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
