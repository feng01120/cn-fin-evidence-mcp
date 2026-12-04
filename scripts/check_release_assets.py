#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Release 资产 SHA-256 清单守卫。

默认读取 ``dist/SHA256SUMS``（GNU ``sha256sum`` 格式），以清单所在目录为
资产根目录，逐个核对相对路径与 SHA-256。缺失、哈希漂移或出现当前版本
未列入清单的资产时退出 1，并在输出中指出相对文件名。

清单包含 ``release_audit.json`` 或 ``RELEASE_AUDIT.md`` 时，还会核对两者
的 release、generated_at、local_release_ready、github_publish_blocked、
检查项数量与逐项状态；Markdown 缺失或与 JSON 漂移时退出 1 并指出字段。

清单只能保存相对路径；绝对路径、``..`` 越界和重复条目会被拒绝。脚本
只读资产，不会改写被校验的文件或清单。

用法：
    python3 scripts/check_release_assets.py
    python3 scripts/check_release_assets.py --manifest dist/SHA256SUMS.github --assets-dir /tmp/release
    python3 scripts/check_release_assets.py --strict-extra
"""
import argparse
import hashlib
import json
import re
from pathlib import Path, PurePosixPath

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_MANIFEST = ROOT / 'dist' / 'SHA256SUMS'
MANIFEST_NAMES = frozenset(('SHA256SUMS', 'SHA256SUMS.github'))
AUDIT_JSON_NAME = 'release_audit.json'
AUDIT_MARKDOWN_NAME = 'RELEASE_AUDIT.md'
DIGEST_RE = re.compile(r'^[0-9a-fA-F]{64}$')
VERSION_RE = re.compile(r'(?<![\d.])(\d+\.\d+(?:\.\d+)?)(?![\d.])')


class ManifestError(ValueError):
    """清单格式错误；code 用于稳定定位失败类型。"""

    def __init__(self, code, filename, detail=''):
        super().__init__(detail or code)
        self.code = code
        self.filename = filename
        self.detail = detail


def label(path):
    """输出使用仓库内相对路径；仓库外路径只显示文件名，避免泄露绝对路径。"""
    path = Path(path)
    try:
        return path.resolve().relative_to(ROOT).as_posix()
    except (OSError, ValueError):
        return path.name


def version_tuple(value):
    parts = [int(part) for part in value.split('.')]
    return tuple(parts + [0] * (3 - len(parts)))


def filename_version(relative_path):
    """从文件名提取 2 段或 3 段版本号；没有则返回 None。"""
    match = VERSION_RE.search(PurePosixPath(relative_path).name)
    return version_tuple(match.group(1)) if match else None


def format_version(value):
    if value is None:
        return None
    parts = list(value)
    while len(parts) > 2 and parts[-1] == 0:
        parts.pop()
    return '.'.join(str(part) for part in parts) or '0'


def normalize_manifest_path(raw, line_number):
    """把清单路径规范化为 POSIX 相对路径，并拒绝越界或绝对路径。"""
    if not isinstance(raw, str) or not raw.strip():
        raise ManifestError('EMPTY_PATH', 'line %d' % line_number)
    normalized_input = raw.replace('\\', '/')
    if normalized_input.startswith('/') or re.match(r'^[A-Za-z]:/', normalized_input):
        raise ManifestError('ABSOLUTE_PATH', raw, '清单只能保存相对路径')
    parts = PurePosixPath(normalized_input).parts
    if any(part == '..' for part in parts):
        raise ManifestError('PATH_TRAVERSAL', raw, '清单路径不能包含 ..')
    normalized = PurePosixPath(*parts).as_posix()
    if normalized in ('.', '..'):
        raise ManifestError('INVALID_PATH', raw)
    return normalized


def parse_manifest(path):
    """读取并校验清单，返回 (entries, version)。

    entries 为 ``{'path': ..., 'digest': ...}``，version 为清单文件名中唯一
    出现的版本号。若无法推断版本，version 为 None。
    """
    path = Path(path)
    if not path.is_file():
        raise ManifestError('MANIFEST_MISSING', label(path))
    try:
        lines = path.read_text(encoding='utf-8').splitlines()
    except (OSError, UnicodeDecodeError) as exc:
        raise ManifestError('MANIFEST_UNREADABLE', label(path), str(exc))

    entries = []
    seen = set()
    for line_number, line in enumerate(lines, 1):
        if not line.strip():
            continue
        if line.startswith('#'):
            raise ManifestError('MANIFEST_COMMENT', label(path),
                                'line %d: 清单不支持注释' % line_number)
        parts = line.split(None, 1)
        if len(parts) != 2 or not DIGEST_RE.fullmatch(parts[0]):
            raise ManifestError('MANIFEST_LINE_INVALID', label(path),
                                'line %d: 需要 64 位 SHA-256 和文件名' % line_number)
        digest = parts[0].lower()
        relative = parts[1].strip()
        if relative.startswith('*'):
            relative = relative[1:]
        relative = normalize_manifest_path(relative, line_number)
        if relative in seen:
            raise ManifestError('DUPLICATE_PATH', relative, '清单条目重复')
        seen.add(relative)
        entries.append({'path': relative, 'digest': digest})

    if not entries:
        raise ManifestError('MANIFEST_EMPTY', label(path))

    versions = set()
    for entry in entries:
        version = filename_version(entry['path'])
        if version is not None:
            versions.add(version)
    if len(versions) > 1:
        raise ManifestError(
            'RELEASE_VERSION_AMBIGUOUS', label(path),
            '清单同时包含版本 %s' % ', '.join(sorted(format_version(v) for v in versions)))
    return entries, (next(iter(versions)) if versions else None)


def sha256_file(path, chunk_size=1024 * 1024):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        while True:
            chunk = stream.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def is_historical(path, release_version):
    """历史版本文件不计为当前 Release 的多余资产。"""
    if release_version is None:
        return False
    found = filename_version(path)
    return found is not None and found < release_version


def find_extra_assets(assets_dir, expected_paths, release_version, strict_extra=False):
    """返回当前资产目录中未列入清单的文件（不含两个清单文件本身）。"""
    assets_dir = Path(assets_dir)
    extra = []
    if not assets_dir.is_dir():
        return extra
    for path in sorted(assets_dir.rglob('*')):
        if not path.is_file():
            continue
        relative = path.relative_to(assets_dir).as_posix()
        if relative in expected_paths:
            continue
        if path.name in MANIFEST_NAMES:
            continue
        if relative.endswith('.sha256') and relative[:-len('.sha256')] in expected_paths:
            # 允许为已列出的资产保留同名 .sha256 旁注，不把旁注冒充新的发布资产。
            continue
        if not strict_extra and is_historical(relative, release_version):
            continue
        extra.append(relative)
    return extra


def parse_release_audit_markdown(text):
    """解析自动生成的发布审计快照；返回头部字段与逐项状态。"""
    snapshot = {
        'release': None,
        'generated_at': None,
        'local_release_ready': None,
        'github_publish_blocked': None,
        'checks_count': None,
        'checks': {},
    }
    for line in text.splitlines():
        stripped = line.strip()
        for key in ('release', 'generated_at', 'local_release_ready',
                    'github_publish_blocked', 'checks'):
            match = re.match(
                r'^-\s+%s:\s*(?:`([^`]*)`|(.+?))\s*$' % key, stripped)
            if not match:
                continue
            raw = (match.group(1) if match.group(1) is not None
                   else match.group(2)).strip()
            if key == 'checks':
                try:
                    snapshot['checks_count'] = int(raw)
                except ValueError:
                    snapshot['checks_count'] = None
            elif key in ('local_release_ready', 'github_publish_blocked'):
                lowered = raw.lower()
                if lowered in ('true', 'false'):
                    snapshot[key] = lowered == 'true'
            else:
                snapshot[key] = raw
            break
        if not (stripped.startswith('|') and stripped.endswith('|')):
            continue
        cells = [cell.strip() for cell in stripped.strip('|').split('|')]
        if len(cells) != 3:
            continue
        name, status = cells[0], cells[1]
        if not re.match(r'^[a-z][a-z0-9_]*$', name):
            continue
        if name == 'check' or set(name) <= set('-: '):
            continue
        snapshot['checks'].setdefault(name, status)
    return snapshot


def check_release_audit_snapshot(assets_dir):
    """核对 release_audit.json 与同次生成的 RELEASE_AUDIT.md 是否一致。"""
    assets_dir = Path(assets_dir)
    json_path = assets_dir / AUDIT_JSON_NAME
    markdown_path = assets_dir / AUDIT_MARKDOWN_NAME
    result = {
        'status': 'fail',
        'json': label(json_path),
        'markdown': label(markdown_path),
        'release': None,
        'checks': 0,
        'fields': [],
        'errors': [],
    }

    def add_error(code, field, detail, expected=None, actual=None, path=None):
        result['fields'].append(field)
        error = {
            'code': code,
            'file': label(path or markdown_path),
            'field': field,
            'detail': detail,
        }
        if expected is not None:
            error['expected'] = expected
        if actual is not None:
            error['actual'] = actual
        result['errors'].append(error)

    report = None
    if not json_path.is_file():
        add_error('RELEASE_AUDIT_JSON_MISSING', 'json',
                  '缺少机器可读审计结果', path=json_path)
    else:
        try:
            report = json.loads(json_path.read_text(encoding='utf-8'))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            add_error('RELEASE_AUDIT_JSON_INVALID', 'json',
                      '无法解析 JSON: %s' % exc, path=json_path)
        if report is not None and not isinstance(report, dict):
            add_error('RELEASE_AUDIT_JSON_ROOT', 'json',
                      'JSON 根节点不是对象', path=json_path)
            report = None

    if not markdown_path.is_file():
        add_error('RELEASE_AUDIT_MD_MISSING', 'markdown',
                  '缺少 Markdown 快照')
        return result

    try:
        markdown = markdown_path.read_text(encoding='utf-8')
    except (OSError, UnicodeDecodeError) as exc:
        add_error('RELEASE_AUDIT_MD_INVALID', 'markdown',
                  '无法读取 Markdown: %s' % exc)
        return result

    snapshot = parse_release_audit_markdown(markdown)
    for key, field in (('release', 'release'),
                       ('generated_at', 'generated_at'),
                       ('local_release_ready', 'local_release_ready'),
                       ('github_publish_blocked', 'github_publish_blocked'),
                       ('checks_count', 'checks')):
        if snapshot[key] is None:
            add_error('RELEASE_AUDIT_MARKDOWN_FIELD_MISSING', field,
                      'Markdown 缺少 %s 字段' % field)

    if report is None:
        return result

    result['release'] = report.get('release')
    checks = report.get('checks')
    if not isinstance(checks, dict):
        add_error('RELEASE_AUDIT_JSON_CHECKS', 'checks',
                  'JSON checks 不是对象', path=json_path)
        checks = {}
    result['checks'] = len(checks)

    if (snapshot['release'] is not None
            and snapshot['release'] != report.get('release')):
        add_error('RELEASE_AUDIT_RELEASE_MISMATCH', 'release',
                  'Markdown 与 JSON 的 release 不一致',
                  expected=report.get('release'), actual=snapshot['release'])
    if (snapshot['generated_at'] is not None
            and snapshot['generated_at'] != report.get('generated_at')):
        add_error('RELEASE_AUDIT_GENERATED_AT_MISMATCH', 'generated_at',
                  'Markdown 与 JSON 的 generated_at 不一致',
                  expected=report.get('generated_at'),
                  actual=snapshot['generated_at'])
    expected_local = bool(report.get('local_release_ready'))
    if (snapshot['local_release_ready'] is not None
            and snapshot['local_release_ready'] != expected_local):
        add_error('RELEASE_AUDIT_LOCAL_READY_MISMATCH', 'local_release_ready',
                  'Markdown 与 JSON 的 local_release_ready 不一致',
                  expected=expected_local,
                  actual=snapshot['local_release_ready'])
    expected_blocked = bool(report.get('github_publish_blocked'))
    if (snapshot['github_publish_blocked'] is not None
            and snapshot['github_publish_blocked'] != expected_blocked):
        add_error('RELEASE_AUDIT_PUBLISH_BLOCKED_MISMATCH',
                  'github_publish_blocked',
                  'Markdown 与 JSON 的 github_publish_blocked 不一致',
                  expected=expected_blocked,
                  actual=snapshot['github_publish_blocked'])
    if (snapshot['checks_count'] is not None
            and snapshot['checks_count'] != len(checks)):
        add_error('RELEASE_AUDIT_CHECKS_COUNT_MISMATCH', 'checks',
                  'Markdown 与 JSON 的 checks 数量不一致',
                  expected=len(checks), actual=snapshot['checks_count'])

    expected_names = set(checks)
    actual_names = set(snapshot['checks'])
    for name in sorted(expected_names - actual_names):
        add_error('RELEASE_AUDIT_CHECK_MISSING', 'checks.%s' % name,
                  'Markdown 缺少检查项')
    for name in sorted(actual_names - expected_names):
        add_error('RELEASE_AUDIT_CHECK_EXTRA', 'checks.%s' % name,
                  'Markdown 多出检查项')
    for name in sorted(expected_names & actual_names):
        value = checks[name]
        expected_status = value.get('status') if isinstance(value, dict) else None
        if snapshot['checks'][name] != expected_status:
            add_error('RELEASE_AUDIT_STATUS_MISMATCH', 'checks.%s.status' % name,
                      '检查项状态不一致',
                      expected=expected_status, actual=snapshot['checks'][name])

    if not result['errors']:
        result['status'] = 'pass'
    return result


def check_release_assets(manifest_path=DEFAULT_MANIFEST, assets_dir=None,
                         strict_extra=False):
    """核对清单与资产，返回可序列化结果；不修改任何资产。"""
    manifest_path = Path(manifest_path)
    assets_dir = Path(assets_dir) if assets_dir is not None else manifest_path.parent
    result = {
        'status': 'fail',
        'manifest': label(manifest_path),
        'assets_dir': label(assets_dir),
        'release_version': None,
        'entries': 0,
        'checked': 0,
        'missing': [],
        'mismatches': [],
        'extra': [],
        'errors': [],
    }
    try:
        entries, release_version = parse_manifest(manifest_path)
    except ManifestError as exc:
        result['errors'].append({
            'code': exc.code,
            'file': exc.filename,
            'detail': exc.detail,
        })
        return result

    result['release_version'] = format_version(release_version)
    result['entries'] = len(entries)
    expected_paths = {entry['path'] for entry in entries}
    for entry in entries:
        path = assets_dir / entry['path']
        if not path.is_file():
            result['missing'].append(entry['path'])
            continue
        try:
            actual = sha256_file(path)
        except OSError as exc:
            result['errors'].append({
                'code': 'ASSET_UNREADABLE',
                'file': entry['path'],
                'detail': str(exc),
            })
            continue
        if actual != entry['digest']:
            result['mismatches'].append({
                'file': entry['path'],
                'expected': entry['digest'],
                'actual': actual,
            })
        else:
            result['checked'] += 1

    if assets_dir.is_dir():
        result['extra'] = find_extra_assets(
            assets_dir, expected_paths, release_version, strict_extra)
    else:
        result['errors'].append({
            'code': 'ASSETS_DIR_MISSING',
            'file': label(assets_dir),
            'detail': '资产目录不存在',
        })

    if AUDIT_JSON_NAME in expected_paths or AUDIT_MARKDOWN_NAME in expected_paths:
        snapshot = check_release_audit_snapshot(assets_dir)
        result['audit_snapshot'] = snapshot
        result['errors'].extend(snapshot['errors'])
    else:
        result['audit_snapshot'] = {'status': 'skipped'}

    result['status'] = 'pass' if not (
        result['missing'] or result['mismatches'] or result['extra'] or result['errors']
    ) else 'fail'
    return result


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--manifest', default=str(DEFAULT_MANIFEST),
                        help='SHA-256 清单路径，默认 dist/SHA256SUMS')
    parser.add_argument('--assets-dir', default=None,
                        help='资产根目录，默认清单所在目录')
    parser.add_argument('--strict-extra', action='store_true',
                        help='把历史版本文件也算作多出资产')
    args = parser.parse_args(argv)
    result = check_release_assets(args.manifest, args.assets_dir, args.strict_extra)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result['status'] == 'pass' else 1


if __name__ == '__main__':
    raise SystemExit(main())
