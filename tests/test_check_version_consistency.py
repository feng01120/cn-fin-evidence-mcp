# -*- coding: utf-8 -*-
"""版本一致性检查器的回归测试。"""
import contextlib
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'check_version_consistency', ROOT / 'scripts' / 'check_version_consistency.py')
check_version_consistency = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check_version_consistency)

DEFAULT_VERSION = '0.2.4'


def write_fixture(root: Path, *, pyproject: str = DEFAULT_VERSION,
                  package: str = DEFAULT_VERSION,
                  changelog: str = DEFAULT_VERSION,
                  release_notes: str = DEFAULT_VERSION,
                  readme: str = DEFAULT_VERSION,
                  changelog_heading=None) -> None:
    """写出五处版本来源的最小可检查文件。"""
    (root / 'src' / 'fin_evidence').mkdir(parents=True, exist_ok=True)
    (root / 'docs').mkdir(parents=True, exist_ok=True)
    (root / 'pyproject.toml').write_text(
        '[project]\nname = "cn-fin-evidence"\nversion = "%s"\n' % pyproject,
        encoding='utf-8')
    (root / 'src' / 'fin_evidence' / '__init__.py').write_text(
        "__version__ = '%s'\n" % package, encoding='utf-8')

    first_heading = changelog_heading or '## v%s - 2026-11-24' % changelog
    (root / 'CHANGELOG.md').write_text(
        '# Changelog\n\n%s\n\n- test release\n\n## v0.1.0 - 2026-11-24\n\n- older\n'
        % first_heading, encoding='utf-8')
    (root / 'docs' / 'RELEASE_NOTES.md').write_text(
        '# v%s Release Notes\n\n- test release\n' % release_notes, encoding='utf-8')
    (root / 'README.md').write_text(
        '## 发布\n\n- [v%s Release Notes](docs/RELEASE_NOTES.md)\n' % readme,
        encoding='utf-8')


def run_main(root: Path):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = check_version_consistency.main(['--root', str(root)])
    return code, output.getvalue()


class TestCheckVersionConsistency(unittest.TestCase):
    def test_repository_versions_are_consistent(self):
        result = check_version_consistency.check_repository(ROOT)
        self.assertEqual(result['status'], 'pass', result['problems'])
        code, output = run_main(ROOT)
        self.assertEqual(code, 0, output)
        self.assertIn('PASS 版本一致性', output)

    def test_pyproject_drift_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_fixture(root, pyproject='9.9.9')
            code, output = run_main(root)
        self.assertEqual(code, 1, output)
        self.assertIn('PYPROJECT_DRIFT', output)

    def test_changelog_drift_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_fixture(root, changelog='9.9.9')
            code, output = run_main(root)
        self.assertEqual(code, 1, output)
        self.assertIn('CHANGELOG_DRIFT', output)

    def test_release_notes_drift_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_fixture(root, release_notes='9.9.9')
            code, output = run_main(root)
        self.assertEqual(code, 1, output)
        self.assertIn('RELEASE_NOTES_DRIFT', output)

    def test_readme_release_link_drift_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_fixture(root, readme='9.9.9')
            code, output = run_main(root)
        self.assertEqual(code, 1, output)
        self.assertIn('README_RELEASE_DRIFT', output)

    def test_package_version_drift_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_fixture(root, package='9.9.9')
            code, output = run_main(root)
        self.assertEqual(code, 1, output)
        self.assertIn('PACKAGE_DRIFT', output)

    def test_changelog_heading_format_is_enforced(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_fixture(root, changelog_heading='## v0.2.4')
            code, output = run_main(root)
        self.assertEqual(code, 1, output)
        self.assertIn('CHANGELOG_HEADING_FORMAT', output)


if __name__ == '__main__':
    unittest.main()
