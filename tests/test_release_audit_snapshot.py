# -*- coding: utf-8 -*-
"""发布审计 JSON/Markdown 快照与清单同步的回归测试。"""
import hashlib
import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
AUDIT_SPEC = importlib.util.spec_from_file_location(
    'release_audit', ROOT / 'scripts' / 'release_audit.py')
release_audit = importlib.util.module_from_spec(AUDIT_SPEC)
AUDIT_SPEC.loader.exec_module(release_audit)

ASSETS_SPEC = importlib.util.spec_from_file_location(
    'check_release_assets', ROOT / 'scripts' / 'check_release_assets.py')
check_release_assets = importlib.util.module_from_spec(ASSETS_SPEC)
ASSETS_SPEC.loader.exec_module(check_release_assets)


def make_report():
    return {
        'release': 'v0.2.4',
        'generated_at': '2026-12-03T15:29:10.416009+00:00',
        'checks': {
            'required_files': {'status': 'pass', 'missing': []},
            'data_audit': {
                'status': 'pass',
                'error_count': 0,
                'warning_count': 75,
                'pass': True,
            },
            'version_consistency': {
                'status': 'pass',
                'package_version': '0.2.4',
                'project_version': '0.2.4',
                'problems': [],
            },
        },
        'github_publish_blocked': False,
        'local_release_ready': True,
    }


class TestReleaseAuditSnapshot(unittest.TestCase):
    def test_generated_markdown_matches_json(self):
        with tempfile.TemporaryDirectory() as td:
            report = make_report()
            paths = release_audit.write_release_audit_snapshot(
                report,
                out=Path(td) / 'release_audit.json',
                markdown_out=Path(td) / 'RELEASE_AUDIT.md',
                manifests=(),
            )
            text = Path(paths['markdown']).read_text(encoding='utf-8')
            result = check_release_assets.check_release_audit_snapshot(td)
        self.assertIn('- release: `v0.2.4`', text)
        self.assertIn('- generated_at: `2026-12-03T15:29:10.416009+00:00`', text)
        self.assertIn('- local_release_ready: `true`', text)
        self.assertIn('- checks: 3', text)
        self.assertEqual(result['status'], 'pass')
        self.assertEqual(result['fields'], [])
        self.assertEqual(result['checks'], 3)

    def test_missing_markdown_is_reported(self):
        with tempfile.TemporaryDirectory() as td:
            report = make_report()
            json_path = Path(td) / 'release_audit.json'
            json_path.write_text(json.dumps(report, ensure_ascii=False), encoding='utf-8')
            result = check_release_assets.check_release_audit_snapshot(td)
        self.assertEqual(result['status'], 'fail')
        self.assertIn('RELEASE_AUDIT_MD_MISSING', [e['code'] for e in result['errors']])
        self.assertIn('markdown', result['fields'])

    def test_check_status_drift_is_reported(self):
        with tempfile.TemporaryDirectory() as td:
            report = make_report()
            release_audit.write_release_audit_snapshot(
                report,
                out=Path(td) / 'release_audit.json',
                markdown_out=Path(td) / 'RELEASE_AUDIT.md',
                manifests=(),
            )
            markdown = Path(td) / 'RELEASE_AUDIT.md'
            text = markdown.read_text(encoding='utf-8').replace(
                '| data_audit | pass |', '| data_audit | fail |')
            markdown.write_text(text, encoding='utf-8')
            result = check_release_assets.check_release_audit_snapshot(td)
        self.assertEqual(result['status'], 'fail')
        self.assertIn('checks.data_audit.status', result['fields'])
        self.assertIn('RELEASE_AUDIT_STATUS_MISMATCH',
                      [e['code'] for e in result['errors']])

    def test_checks_count_drift_is_reported(self):
        with tempfile.TemporaryDirectory() as td:
            report = make_report()
            release_audit.write_release_audit_snapshot(
                report,
                out=Path(td) / 'release_audit.json',
                markdown_out=Path(td) / 'RELEASE_AUDIT.md',
                manifests=(),
            )
            markdown = Path(td) / 'RELEASE_AUDIT.md'
            text = markdown.read_text(encoding='utf-8').replace(
                '- checks: 3', '- checks: 2')
            markdown.write_text(text, encoding='utf-8')
            result = check_release_assets.check_release_audit_snapshot(td)
        self.assertEqual(result['status'], 'fail')
        self.assertIn('checks', result['fields'])
        self.assertIn('RELEASE_AUDIT_CHECKS_COUNT_MISMATCH',
                      [e['code'] for e in result['errors']])

    def test_snapshot_hashes_are_synced_to_both_manifests(self):
        with tempfile.TemporaryDirectory() as td:
            report = make_report()
            json_path = Path(td) / 'release_audit.json'
            markdown_path = Path(td) / 'RELEASE_AUDIT.md'
            stale = '0' * 64
            first = Path(td) / 'SHA256SUMS'
            second = Path(td) / 'SHA256SUMS.github'
            for manifest in (first, second):
                manifest.write_text(
                    '%s  cn-fin-evidence-mcp-v0.2.4-source.zip\n' % stale
                    + '%s  RELEASE_AUDIT.md\n' % stale
                    + '%s  release_audit.json\n' % stale,
                    encoding='utf-8')
            release_audit.write_release_audit_snapshot(
                report,
                out=json_path,
                markdown_out=markdown_path,
                manifests=(first, second),
            )
            actual_json = hashlib.sha256(json_path.read_bytes()).hexdigest()
            actual_markdown = hashlib.sha256(markdown_path.read_bytes()).hexdigest()
            first_lines = first.read_text(encoding='utf-8').splitlines()
            second_lines = second.read_text(encoding='utf-8').splitlines()
        self.assertIn('%s  RELEASE_AUDIT.md' % actual_markdown, first_lines)
        self.assertIn('%s  release_audit.json' % actual_json, first_lines)
        self.assertIn('%s  RELEASE_AUDIT.md' % actual_markdown, second_lines)
        self.assertIn('%s  release_audit.json' % actual_json, second_lines)
        self.assertIn('%s  cn-fin-evidence-mcp-v0.2.4-source.zip' % stale,
                      first_lines)


if __name__ == '__main__':
    unittest.main()
