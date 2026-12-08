# -*- coding: utf-8 -*-
"""依赖—许可证一致性检查器的回归测试。"""
import contextlib
import importlib.util
import io
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'check_dependency_licenses', ROOT / 'scripts' / 'check_dependency_licenses.py')
check_dependency_licenses = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check_dependency_licenses)

DEFAULT_DEPENDENCIES = [
    'pymupdf>=1.24',
    'pydantic>=2',
    'mcp>=1.0,<2',
    'requests>=2.28',
]
DEFAULT_ROWS = [
    ('PyMuPDF (`pymupdf`)', 'AGPL-3.0 或商业许可'),
    ('pydantic', 'MIT'),
    ('mcp', 'MIT'),
    ('requests', 'Apache-2.0'),
]


def write_fixture(root: Path, dependencies=None, rows=None) -> None:
    dependencies = list(dependencies or DEFAULT_DEPENDENCIES)
    rows = list(rows or DEFAULT_ROWS)
    deps_text = ', '.join('"%s"' % value for value in dependencies)
    (root / 'pyproject.toml').write_text(
        '[project]\nname = "cn-fin-evidence"\nversion = "0.0.0"\n'
        'dependencies = [%s]\n' % deps_text,
        encoding='utf-8',
    )
    lines = [
        '# 第三方许可证',
        '',
        '| 组件 | 许可证 | 说明 |',
        '|---|---|---|',
    ]
    lines.extend('| %s | %s | fixture |' % (component, license_name)
                 for component, license_name in rows)
    (root / 'THIRD_PARTY_LICENSES.md').write_text(
        '\n'.join(lines) + '\n', encoding='utf-8')


def run_main(root: Path):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = check_dependency_licenses.main(['--root', str(root)])
    return code, output.getvalue()


class TestCheckDependencyLicenses(unittest.TestCase):
    def test_repository_licenses_cover_runtime_dependencies(self):
        result = check_dependency_licenses.check_repository(ROOT)
        self.assertEqual(result['status'], 'pass', result['problems'])
        self.assertEqual(result['missing'], [])
        self.assertEqual(result['extra'], [])
        code, output = run_main(ROOT)
        self.assertEqual(code, 0, output)
        self.assertIn('PASS 依赖许可证', output)

    def test_missing_license_row_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_fixture(root, rows=[row for row in DEFAULT_ROWS
                                      if row[0] != 'requests'])
            code, output = run_main(root)
        self.assertEqual(code, 1, output)
        self.assertIn('LICENSE_MISSING: requests', output)

    def test_extra_license_row_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_fixture(root, rows=DEFAULT_ROWS + [('numpy', 'BSD-3-Clause')])
            code, output = run_main(root)
        self.assertEqual(code, 1, output)
        self.assertIn('LICENSE_EXTRA: numpy', output)

    def test_duplicate_license_row_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_fixture(root, rows=DEFAULT_ROWS + [('pydantic', 'MIT')])
            code, output = run_main(root)
        self.assertEqual(code, 1, output)
        self.assertIn('LICENSES_DUPLICATE: pydantic', output)

    def test_dependency_names_and_extras_are_canonicalized(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_fixture(
                root,
                dependencies=['PyMuPDF>=1.24', 'pydantic[email]>=2',
                              'mcp>=1.0,<2', 'requests>=2.28'],
                rows=[('PyMuPDF', 'AGPL-3.0'), ('pydantic', 'MIT'),
                      ('mcp', 'MIT'), ('requests', 'Apache-2.0')],
            )
            result = check_dependency_licenses.check_repository(root)
        self.assertEqual(result['status'], 'pass', result['problems'])
        self.assertEqual(result['dependencies'],
                         ['mcp', 'pydantic', 'pymupdf', 'requests'])

    def test_python310_fallback_parser_handles_comments_and_trailing_comma(self):
        values = check_dependency_licenses._parse_array_fallback(
            '[\n  "pymupdf>=1.24", # PDF parser\n'
            '  "pydantic>=2",\n]'
        )
        self.assertEqual(values, ['pymupdf>=1.24', 'pydantic>=2'])

    def test_missing_project_dependencies_fails(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            write_fixture(root)
            (root / 'pyproject.toml').write_text(
                '[project]\nname = "cn-fin-evidence"\nversion = "0.0.0"\n',
                encoding='utf-8',
            )
            code, output = run_main(root)
        self.assertEqual(code, 1, output)
        self.assertIn('PYPROJECT_DEPENDENCIES_MISSING', output)


if __name__ == '__main__':
    unittest.main()
