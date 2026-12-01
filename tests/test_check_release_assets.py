# -*- coding: utf-8 -*-
"""Release 资产清单守卫的回归测试。"""
import contextlib
import hashlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'check_release_assets', ROOT / 'scripts' / 'check_release_assets.py')
check_release_assets = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check_release_assets)


def write_asset(assets, relative, data):
    path = assets / relative
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return hashlib.sha256(data).hexdigest()


def make_release(directory):
    """构造与 dist/SHA256SUMS 同形的 6 项发布资产和清单。"""
    assets = directory / 'dist'
    files = {
        'pybuild/cn_fin_evidence-0.2.4-py3-none-any.whl': b'wheel-data',
        'pybuild/cn_fin_evidence-0.2.4.tar.gz': b'sdist-data',
        'cn-fin-evidence-mcp-v0.2.4-60datasets-with-pdf.zip': b'offline-data',
        'cn-fin-evidence-mcp-v0.2.4-source.zip': b'source-data',
        'RELEASE_AUDIT.md': b'# release audit\n',
        'release_audit.json': b'{"release":"v0.2.4"}\n',
    }
    lines = []
    for relative, data in files.items():
        digest = write_asset(assets, relative, data)
        lines.append('%s  %s' % (digest, relative))
    manifest = assets / 'SHA256SUMS'
    manifest.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    (assets / 'SHA256SUMS.github').write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return assets, manifest


def run_main(manifest, assets_dir, strict_extra=False):
    output = io.StringIO()
    args = ['--manifest', str(manifest), '--assets-dir', str(assets_dir)]
    if strict_extra:
        args.append('--strict-extra')
    with contextlib.redirect_stdout(output):
        code = check_release_assets.main(args)
    return code, json.loads(output.getvalue())


class TestCheckReleaseAssets(unittest.TestCase):
    def test_consistent_manifest_passes(self):
        with tempfile.TemporaryDirectory() as td:
            assets, manifest = make_release(Path(td))
            code, result = run_main(manifest, assets)
        self.assertEqual(code, 0)
        self.assertEqual(result['status'], 'pass')
        self.assertEqual(result['entries'], 6)
        self.assertEqual(result['checked'], 6)
        self.assertEqual(result['missing'], [])
        self.assertEqual(result['mismatches'], [])
        self.assertEqual(result['extra'], [])
        self.assertEqual(result['errors'], [])

    def test_hash_drift_reports_file(self):
        with tempfile.TemporaryDirectory() as td:
            assets, manifest = make_release(Path(td))
            (assets / 'pybuild' / 'cn_fin_evidence-0.2.4.tar.gz').write_bytes(b'changed')
            code, result = run_main(manifest, assets)
        self.assertEqual(code, 1)
        self.assertEqual(result['status'], 'fail')
        self.assertIn('pybuild/cn_fin_evidence-0.2.4.tar.gz',
                      [item['file'] for item in result['mismatches']])

    def test_missing_asset_reports_file(self):
        with tempfile.TemporaryDirectory() as td:
            assets, manifest = make_release(Path(td))
            (assets / 'cn-fin-evidence-mcp-v0.2.4-source.zip').unlink()
            code, result = run_main(manifest, assets)
        self.assertEqual(code, 1)
        self.assertEqual(result['status'], 'fail')
        self.assertIn('cn-fin-evidence-mcp-v0.2.4-source.zip', result['missing'])

    def test_extra_release_asset_reports_file(self):
        with tempfile.TemporaryDirectory() as td:
            assets, manifest = make_release(Path(td))
            write_asset(assets, 'cn_fin_evidence-0.2.4-extra.whl', b'extra')
            code, result = run_main(manifest, assets)
        self.assertEqual(code, 1)
        self.assertEqual(result['status'], 'fail')
        self.assertIn('cn_fin_evidence-0.2.4-extra.whl', result['extra'])

    def test_absolute_manifest_path_is_rejected(self):
        with tempfile.TemporaryDirectory() as td:
            manifest = Path(td) / 'SHA256SUMS'
            manifest.write_text(
                '0' * 64 + '  /tmp/absolute-wheel.whl\n', encoding='utf-8')
            code, result = run_main(manifest, Path(td))
        self.assertEqual(code, 1)
        self.assertEqual(result['errors'][0]['code'], 'ABSOLUTE_PATH')
        self.assertIn('/tmp/absolute-wheel.whl', result['errors'][0]['file'])

    def test_check_does_not_modify_assets(self):
        with tempfile.TemporaryDirectory() as td:
            assets, manifest = make_release(Path(td))
            before = {
                path.relative_to(assets).as_posix(): hashlib.sha256(
                    path.read_bytes()).hexdigest()
                for path in assets.rglob('*') if path.is_file()
            }
            code, result = run_main(manifest, assets)
            after = {
                path.relative_to(assets).as_posix(): hashlib.sha256(
                    path.read_bytes()).hexdigest()
                for path in assets.rglob('*') if path.is_file()
            }
        self.assertEqual(code, 0, result)
        self.assertEqual(before, after)


if __name__ == '__main__':
    unittest.main()
