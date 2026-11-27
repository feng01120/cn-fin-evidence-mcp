# -*- coding: utf-8 -*-
"""错误码目录一致性检查器的回归测试。"""

import importlib.util
import tempfile
import unittest
from contextlib import redirect_stdout
from io import StringIO
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'check_error_codes', ROOT / 'scripts' / 'check_error_codes.py')
check_error_codes = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check_error_codes)

SOURCE = ROOT / 'src' / 'fin_evidence' / 'server.py'
DOC = ROOT / 'docs' / 'ERROR_CODES.md'
SOURCE_ONE = "_err('ONLY_CODE', 'x')\n"
SOURCE_TWO = "_err('ONLY_CODE', 'x')\n_err(\"NEEDED_CODE\", 'y')\n"


def render_doc(rows):
    lines = [
        '# 错误码目录',
        '',
        '| 错误码 | 触发条件 | `quality.status` | 返回形状（`error` 附加字段） |',
        '|---|---|---|---|',
    ]
    for code, trigger, status, shape in rows:
        lines.append('| `%s` | %s | `%s` | %s |' % (code, trigger, status, shape))
    return '\n'.join(lines) + '\n'


class TestCheckErrorCodes(unittest.TestCase):
    def test_current_catalog_covers_source_with_nineteen_codes(self):
        source_text = SOURCE.read_text(encoding='utf-8')
        codes = check_error_codes.extract_source_codes(source_text)
        self.assertEqual(len(set(codes)), 19)
        self.assertEqual(len(set(codes)), 19)
        self.assertEqual(
            check_error_codes.check(source_text, DOC.read_text(encoding='utf-8')), [])

    def test_missing_code_is_reported(self):
        text = render_doc([('ONLY_CODE', '触发', 'fail', '—')])
        problems = check_error_codes.check(SOURCE_TWO, text)
        self.assertIn('MISSING: NEEDED_CODE', problems)

    def test_extra_code_is_reported(self):
        text = render_doc([
            ('ONLY_CODE', '触发', 'fail', '—'),
            ('EXTRA_CODE', '文档多出的码', 'fail', '—'),
        ])
        problems = check_error_codes.check(SOURCE_ONE, text)
        self.assertIn('EXTRA: EXTRA_CODE', problems)

    def test_duplicate_table_code_is_reported(self):
        text = render_doc([
            ('ONLY_CODE', '触发一', 'fail', '—'),
            ('ONLY_CODE', '触发二', 'fail', '—'),
        ])
        problems = check_error_codes.check(SOURCE_ONE, text)
        self.assertIn('DUPLICATE_TABLE: ONLY_CODE (2)', problems)

    def test_empty_trigger_or_shape_is_reported(self):
        text = render_doc([('ONLY_CODE', '', 'fail', '')])
        problems = check_error_codes.check(SOURCE_ONE, text)
        self.assertTrue(any(p.startswith('EMPTY_TRIGGER: ONLY_CODE') for p in problems))
        self.assertTrue(any(p.startswith('EMPTY_SHAPE: ONLY_CODE') for p in problems))

    def test_duplicate_prose_mention_is_reported(self):
        text = render_doc([('ONLY_CODE', '触发', 'fail', '—')]) + '\nONLY_CODE\n'
        problems = check_error_codes.check(SOURCE_ONE, text)
        self.assertIn('DUPLICATE_TEXT: ONLY_CODE (2 次，表内 1 次)', problems)

    def test_cli_returns_one_on_mismatch(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            source = root / 'server.py'
            doc = root / 'ERROR_CODES.md'
            source.write_text(SOURCE_TWO, encoding='utf-8')
            doc.write_text(render_doc([('ONLY_CODE', '触发', 'fail', '—')]), encoding='utf-8')
            with redirect_stdout(StringIO()):
                self.assertEqual(check_error_codes.main(
                    ['--source', str(source), '--doc', str(doc)]), 1)


if __name__ == '__main__':
    unittest.main()
