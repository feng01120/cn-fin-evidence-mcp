# -*- coding: utf-8 -*-
"""发布前的静态仓库审计：只读检查，不执行数据审计/测试。

输出 dist/release_audit.json 与 dist/RELEASE_AUDIT.md，并同步两份
SHA-256 清单中的快照哈希；用于人工发布报告和 CI 之外的发布清单。
"""
import hashlib
import importlib.util
import json
import re
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DATA = ROOT / 'data'
OUT = ROOT / 'dist' / 'release_audit.json'
OUT_MARKDOWN = ROOT / 'dist' / 'RELEASE_AUDIT.md'
MANIFESTS = (ROOT / 'dist' / 'SHA256SUMS', ROOT / 'dist' / 'SHA256SUMS.github')
DEMO_DATA = Path('src/fin_evidence/demo_data')
SDIST_GUARD = Path('scripts/verify_sdist_demo.py')
EVIDENCE_SOURCE_REPORT = DATA / 'evidence_source_report.json'
EXPECTED_DEMO_DATASETS = 6


def sh(*args):
    return subprocess.run(args, cwd=str(ROOT), text=True, capture_output=True)


def read_project_version(root=ROOT):
    """从 pyproject.toml 的 [project] 段读取版本。"""
    path = root / 'pyproject.toml'
    if not path.is_file():
        return None
    text = path.read_text(encoding='utf-8')
    project = text.split('[project]', 1)[-1].split('\n[', 1)[0]
    match = re.search(r'^version\s*=\s*"([^"]+)"', project, flags=re.MULTILINE)
    return match.group(1) if match else None


def read_package_version(root=ROOT):
    """加载 fin_evidence/__init__.py 并读取 __version__。"""
    path = root / 'src' / 'fin_evidence' / '__init__.py'
    if not path.is_file():
        return None
    try:
        spec = importlib.util.spec_from_file_location(
            'fin_evidence_release_audit_probe', path)
        if spec is None or spec.loader is None:
            return None
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        return getattr(module, '__version__', None)
    except (ImportError, OSError, AttributeError):
        return None


def check_versions(root=ROOT):
    """检查包版本与 pyproject 版本可读取且一致。"""
    package_version = read_package_version(root)
    project_version = read_project_version(root)
    problems = []
    if not package_version:
        problems.append('MISSING_PACKAGE_VERSION: src/fin_evidence/__init__.py')
    if not project_version:
        problems.append('MISSING_PROJECT_VERSION: pyproject.toml')
    if package_version and project_version and package_version != project_version:
        problems.append('VERSION_MISMATCH: fin_evidence.__version__=%s != pyproject.toml=%s' % (
            package_version, project_version))
    return {
        'status': 'pass' if not problems else 'fail',
        'package_version': package_version,
        'project_version': project_version,
        'problems': problems,
    }


def check_sdist_demo_data(root=ROOT):
    """检查 sdist 守卫脚本与 6 个内置 demo 数据集同时存在。"""
    guard = root / SDIST_GUARD
    facts = []
    demo_root = root / DEMO_DATA
    if demo_root.is_dir():
        facts = sorted(demo_root.glob('*/*/*/facts.json'))
    datasets = [str(item.parent.relative_to(demo_root)).replace('\\', '/')
                for item in facts]
    problems = []
    if not guard.is_file():
        problems.append('MISSING_SDIST_GUARD: %s' % SDIST_GUARD)
    if len(facts) != EXPECTED_DEMO_DATASETS:
        problems.append('DEMO_DATASET_COUNT: 期望 %d，实际 %d' % (
            EXPECTED_DEMO_DATASETS, len(facts)))
    return {
        'status': 'pass' if not problems else 'fail',
        'guard': str(SDIST_GUARD),
        'demo_datasets': len(facts),
        'expected_demo_datasets': EXPECTED_DEMO_DATASETS,
        'datasets': datasets,
        'problems': problems,
    }


def count_evidence_data(data_dir=DATA):
    """按当前数据集统计证据复核报告应覆盖的 datasets/facts/rows。"""
    data_dir = Path(data_dir)
    src_dir = ROOT / 'src'
    if str(src_dir) not in sys.path:
        sys.path.insert(0, str(src_dir))
    from fin_evidence.store import list_datasets

    datasets = list_datasets(data_dir)
    facts_checked = 0
    rows_checked = 0
    for dataset in datasets:
        base = Path(dataset['path'])
        facts = json.loads((base / 'facts.json').read_text(encoding='utf-8'))
        rows = json.loads((base / 'rows.json').read_text(encoding='utf-8'))
        if not isinstance(facts, list) or not isinstance(rows, list):
            raise ValueError('facts.json/rows.json 根节点不是数组: %s' % base)
        facts_checked += len(facts)
        rows_checked += len(rows)
    return {
        'datasets': len(datasets),
        'facts_checked': facts_checked,
        'rows_checked': rows_checked,
    }


def check_evidence_source_report(report_path=EVIDENCE_SOURCE_REPORT, data_dir=DATA):
    """核对证据源复核报告的通过状态与当前数据计数。

    只读取报告和数据条数，不重新扫描 PDF；PDF 原文是否真的支撑数字仍由
    check_evidence_sources.py 负责。
    """
    report_path = Path(report_path)
    data_dir = Path(data_dir)
    problems = []
    actual = None
    try:
        actual = count_evidence_data(data_dir)
    except (OSError, ValueError, json.JSONDecodeError) as exc:
        problems.append('EVIDENCE_DATA_COUNT_FAILED: %s' % exc)

    report = None
    if not report_path.is_file():
        problems.append('MISSING_EVIDENCE_SOURCE_REPORT: %s' % (
            report_path.relative_to(ROOT) if report_path.is_relative_to(ROOT)
            else report_path.name))
    else:
        try:
            report = json.loads(report_path.read_text(encoding='utf-8'))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            problems.append('INVALID_EVIDENCE_SOURCE_REPORT: %s' % exc)
        if report is not None and not isinstance(report, dict):
            problems.append('INVALID_EVIDENCE_SOURCE_REPORT: 根节点不是对象')
            report = None

    report_counts = {}
    if report is not None:
        if report.get('status') != 'pass':
            problems.append('EVIDENCE_SOURCE_STATUS: 期望 pass，实际 %r' % (
                report.get('status')))
        failure_count = report.get('failure_count')
        if not isinstance(failure_count, int) or isinstance(failure_count, bool):
            problems.append('EVIDENCE_SOURCE_FAILURE_COUNT: 期望整数 0，实际 %r' % (
                failure_count))
        elif failure_count != 0:
            problems.append('EVIDENCE_SOURCE_FAILURE_COUNT: 期望 0，实际 %d' % (
                failure_count))
        if actual is not None:
            for key in ('datasets', 'facts_checked', 'rows_checked'):
                value = report.get(key)
                report_counts[key] = value
                if not isinstance(value, int) or isinstance(value, bool):
                    problems.append('EVIDENCE_SOURCE_%s: 期望整数，实际 %r' % (
                        key.upper(), value))
                elif value != actual[key]:
                    problems.append('EVIDENCE_SOURCE_%s_MISMATCH: 报告=%d 实际=%d' % (
                        key.upper(), value, actual[key]))

    return {
        'status': 'pass' if not problems else 'fail',
        'report': 'data/evidence_source_report.json',
        'report_counts': report_counts,
        'actual_counts': actual or {},
        'problems': problems,
    }


def contains(path, pattern):
    if not path.exists():
        return False
    try:
        return re.search(pattern, path.read_text(encoding='utf-8', errors='ignore')) is not None
    except OSError:
        return False


def _flatten_summary(prefix, value, pairs):
    """把检查结果压平成稳定的 key=value 摘要；列表只保留条数。"""
    if isinstance(value, dict):
        for key in sorted(value):
            if key == 'status':
                continue
            child = '%s.%s' % (prefix, key) if prefix else key
            _flatten_summary(child, value[key], pairs)
        return
    if isinstance(value, (list, tuple)):
        pairs.append((prefix, str(len(value))))
        return
    if isinstance(value, bool):
        pairs.append((prefix, 'true' if value else 'false'))
        return
    if isinstance(value, (int, float)):
        pairs.append((prefix, str(value)))
        return
    if value is None:
        pairs.append((prefix, 'null'))
        return
    text = str(value)
    if (len(text) <= 80 and '\n' not in text
            and not text.startswith(('http://', 'https://', '/'))
            and not re.match(r'^[A-Za-z]:[\\/]', text)):
        pairs.append((prefix, text))
    else:
        pairs.append((prefix + '_len', str(len(text))))


def summarize_check(check):
    """生成单个发布检查的 Markdown 摘要，避免输出绝对路径和长原文。"""
    if not isinstance(check, dict):
        return str(check).replace('|', '/')
    pairs = []
    _flatten_summary('', check, pairs)
    total = len(pairs)
    text = '; '.join('%s=%s' % pair for pair in pairs[:8])
    if total > 8:
        text += '; ...'
    return text.replace('|', '/').replace('\n', ' ') or '-'


def render_release_audit_markdown(report):
    """从同一次审计的 report 对象生成稳定的 Markdown 快照。"""
    checks = report.get('checks')
    if not isinstance(checks, dict):
        checks = {}
    local = report.get('local_release_ready')
    blocked = report.get('github_publish_blocked')

    def flag(value):
        if isinstance(value, bool):
            return 'true' if value else 'false'
        return 'unknown' if value is None else str(value)

    release = report.get('release') or 'unknown'
    lines = [
        '# cn-fin-evidence-mcp %s 发布审计报告' % release,
        '',
        '> 由 `scripts/release_audit.py` 从同一次审计结果自动生成；请勿手工编辑。',
        '',
        '- release: `%s`' % release,
        '- generated_at: `%s`' % (report.get('generated_at') or 'unknown'),
        '- local_release_ready: `%s`' % flag(local),
        '- github_publish_blocked: `%s`' % flag(blocked),
        '- checks: %d' % len(checks),
        '',
        '## 检查明细',
        '',
        '| check | status | summary |',
        '|---|---|---|',
    ]
    for name in sorted(checks):
        value = checks[name]
        status = value.get('status', 'unknown') if isinstance(value, dict) else 'unknown'
        lines.append('| %s | %s | %s |' % (name, status, summarize_check(value)))
    return '\n'.join(lines) + '\n'


def sha256_file(path):
    digest = hashlib.sha256()
    with Path(path).open('rb') as stream:
        for chunk in iter(lambda: stream.read(1024 * 1024), b''):
            digest.update(chunk)
    return digest.hexdigest()


def sync_release_manifests(manifests, hashes):
    """只更新清单中的快照条目；缺失条目追加，其余资产哈希不动。"""
    updated = []
    for manifest in manifests:
        manifest = Path(manifest)
        if not manifest.is_file():
            continue
        try:
            lines = manifest.read_text(encoding='utf-8').splitlines()
        except (OSError, UnicodeDecodeError):
            continue
        entries = set()
        changed = False
        for index, line in enumerate(lines):
            parts = line.strip().split(None, 1)
            if len(parts) != 2:
                continue
            relative = parts[1].strip()
            if relative.startswith('*'):
                relative = relative[1:]
            entries.add(relative)
            if relative in hashes:
                replacement = '%s  %s' % (hashes[relative], relative)
                if line != replacement:
                    lines[index] = replacement
                    changed = True
        for relative in sorted(hashes):
            if relative not in entries:
                lines.append('%s  %s' % (hashes[relative], relative))
                changed = True
        if changed:
            manifest.write_text(
                '\n'.join(lines).rstrip('\n') + '\n', encoding='utf-8')
        updated.append(str(manifest))
    return updated


def write_release_audit_snapshot(report, out=OUT, markdown_out=OUT_MARKDOWN,
                                 manifests=MANIFESTS):
    """把 JSON 与 Markdown 一起落盘，并同步两份 SHA-256 清单。"""
    out = Path(out)
    markdown_out = Path(markdown_out)
    out.parent.mkdir(parents=True, exist_ok=True)
    markdown_out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + '\n',
                   encoding='utf-8')
    markdown_out.write_text(render_release_audit_markdown(report), encoding='utf-8')
    hashes = {
        out.name: sha256_file(out),
        markdown_out.name: sha256_file(markdown_out),
    }
    return {
        'json': str(out),
        'markdown': str(markdown_out),
        'manifests': sync_release_manifests(manifests, hashes),
        'hashes': hashes,
    }


def main():
    required = [
        'README.md', 'README.en.md', 'LICENSE', 'SECURITY.md', 'CONTRIBUTING.md',
        'DATA_SOURCES.md', 'THIRD_PARTY_LICENSES.md', 'pyproject.toml', 'Dockerfile',
        '.github/workflows/ci.yml', '.github/workflows/release.yml', 'docs/demo.gif',
    ]
    missing = [p for p in required if not (ROOT / p).exists()]
    tracked = sh('git', 'ls-files').stdout.splitlines()
    remote = sh('git', 'remote', '-v').stdout.strip()
    tags = sh('git', 'tag', '-l').stdout.splitlines()
    status = sh('git', 'status', '--porcelain').stdout.strip()
    pdf_tracked = [p for p in tracked if p.endswith('.pdf')]
    audit_tracked = [p for p in tracked if p.endswith('audit.jsonl')]
    raw_tracked = [p for p in tracked if p.startswith('data/raw/')]
    audit_report = json.loads((DATA / 'audit_report.json').read_text(encoding='utf-8'))
    acceptance = json.loads((DATA / 'acceptance_report.json').read_text(encoding='utf-8'))
    versions = check_versions()
    sdist_demo = check_sdist_demo_data()
    evidence_source_report = check_evidence_source_report()
    readme_links = []
    for name in ('README.md', 'README.en.md'):
        text = (ROOT / name).read_text(encoding='utf-8')
        for link in re.findall(r'\]\(([^)]+)\)', text):
            if link.startswith(('http://', 'https://', '#', 'mailto:')):
                continue
            target = link.split('#')[0]
            if target and not (ROOT / target).exists():
                readme_links.append({'readme': name, 'link': link})
    absolute_paths = []
    for p in tracked:
        if p == 'scripts/release_audit.py':
            continue
        path = ROOT / p
        if path.suffix.lower() in ('.pdf', '.jsonl') or not path.is_file():
            continue
        try:
            text = path.read_text(encoding='utf-8', errors='ignore')
        except OSError:
            continue
        if re.search(r'(/home/user|C:\\Users|/Users/)', text):
            absolute_paths.append(p)
    sensitive = []
    for p in tracked:
        if p.startswith('data/') or p.endswith(('.md', '.txt', '.json')):
            continue
        path = ROOT / p
        if not path.is_file():
            continue
        try:
            text = path.read_text(encoding='utf-8', errors='ignore')
        except OSError:
            continue
        if re.search(r'ghp_[A-Za-z0-9]{20,}|sk-[A-Za-z0-9]{20,}|AKIA[0-9A-Z]{16}|BEGIN (RSA|OPENSSH) PRIVATE KEY', text):
            sensitive.append(p)
    checks = {
        'required_files': {'status': 'pass' if not missing else 'fail', 'missing': missing},
        'git_clean': {'status': 'pass' if not status else 'warn', 'detail': status[:500]},
        'remote': {'status': 'pass' if remote else 'warn', 'detail': remote or 'no git remote configured'},
        'tag': {'status': 'pass' if tags else 'warn', 'detail': tags or 'no git tag'},
        'tracked_pdf': {'status': 'pass' if not pdf_tracked else 'fail', 'count': len(pdf_tracked)},
        'tracked_audit_log': {'status': 'pass' if not audit_tracked else 'fail', 'count': len(audit_tracked)},
        'tracked_raw_dir': {'status': 'pass' if not raw_tracked else 'fail', 'count': len(raw_tracked)},
        'readme_links': {'status': 'pass' if not readme_links else 'fail', 'broken': readme_links},
        'absolute_paths': {'status': 'pass' if not absolute_paths else 'warn', 'files': absolute_paths},
        'secret_patterns': {'status': 'pass' if not sensitive else 'fail', 'files': sensitive},
        'data_audit': {
            'status': 'pass' if audit_report.get('pass') and audit_report.get('error_count') == 0 else 'fail',
            'error_count': audit_report.get('error_count'),
            'warning_count': audit_report.get('warning_count'),
            'reviewed_material_count': audit_report.get('reviewed_material_count'),
            'pass': audit_report.get('pass'),
        },
        'acceptance': {
            'status': 'pass' if acceptance.get('acceptance') else 'fail',
            'acceptance': acceptance.get('acceptance'),
            'cross_source_gates': acceptance.get('cross_source_gates'),
        },
        'wheel_demo_data': {
            'status': 'pass' if (ROOT / 'src/fin_evidence/demo_data/601088/2025-12-31/2026-03-31/facts.json').exists() else 'fail',
        },
        'sdist_demo_data': sdist_demo,
        'evidence_source_report': evidence_source_report,
        'version_consistency': versions,
    }
    report = {
        'release': ('v%s' % versions['package_version']) if versions['package_version'] else None,
        'generated_at': datetime.now(timezone.utc).isoformat(),
        'checks': checks,
        'github_publish_blocked': bool(not remote or not tags),
        'local_release_ready': all(c['status'] != 'fail' for c in checks.values()),
    }
    OUT.parent.mkdir(parents=True, exist_ok=True)
    write_release_audit_snapshot(report)
    print(json.dumps(report, ensure_ascii=False, indent=2))
    return 0 if report['local_release_ready'] else 1


if __name__ == '__main__':
    raise SystemExit(main())
