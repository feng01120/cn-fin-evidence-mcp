# -*- coding: utf-8 -*-
"""文档一致性检查器自身的回归测试。"""

import importlib.util
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('check_docs', ROOT / 'scripts' / 'check_docs.py')
check_docs = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check_docs)


class TestCheckDocs(unittest.TestCase):
    def _write_tool_readme(self, path: Path, names, section: str = '工具') -> None:
        if section == '工具':
            header = '| 工具 | 作用 | 关键约束 |'
            cells = '| `%s` | 说明 | 约束 |'
        else:
            header = '| Tool | What it does | Key constraints |'
            cells = '| `%s` | Description | Constraint |'
        lines = ['# README', '', '## %s' % section, '', header, '|---|---|---|']
        lines.extend(cells % name for name in names)
        path.write_text('\n'.join(lines) + '\n', encoding='utf-8')

    def test_readme_tool_tables_match_schema_snapshot(self):
        errors = check_docs.tool_table_errors()
        self.assertEqual(errors, [])
        expected = check_docs.load_tool_schema_names()
        self.assertEqual(len(expected), 8)
        for name, section in check_docs.TOOL_TABLE_SECTIONS:
            self.assertEqual(check_docs.parse_tool_table(ROOT / name, section), expected)

    def test_missing_tool_in_readme_table_is_reported(self):
        expected = check_docs.load_tool_schema_names()
        actual = [name for name in expected if name != 'list_companies']
        with tempfile.TemporaryDirectory() as td:
            doc = Path(td) / 'README.md'
            self._write_tool_readme(doc, actual)
            errors = check_docs.tool_table_errors([(doc, '工具')])
        self.assertEqual(len(errors), 1)
        self.assertIn('TOOL_TABLE_MISSING_TOOL', errors[0])
        self.assertIn('list_companies', errors[0])

    def test_extra_tool_in_readme_table_is_reported(self):
        expected = check_docs.load_tool_schema_names()
        actual = expected + ['not_a_tool']
        with tempfile.TemporaryDirectory() as td:
            doc = Path(td) / 'README.md'
            self._write_tool_readme(doc, actual)
            errors = check_docs.tool_table_errors([(doc, '工具')])
        self.assertEqual(len(errors), 1)
        self.assertIn('TOOL_TABLE_EXTRA_TOOL', errors[0])
        self.assertIn('not_a_tool', errors[0])

    def test_duplicate_tool_in_readme_table_is_reported(self):
        expected = check_docs.load_tool_schema_names()
        actual = expected + ['get_evidence']
        with tempfile.TemporaryDirectory() as td:
            doc = Path(td) / 'README.md'
            self._write_tool_readme(doc, actual)
            errors = check_docs.tool_table_errors([(doc, '工具')])
        self.assertEqual(len(errors), 1)
        self.assertIn('TOOL_TABLE_DUPLICATE', errors[0])
        self.assertIn('get_evidence', errors[0])

    def test_tool_order_in_readme_table_is_reported(self):
        expected = check_docs.load_tool_schema_names()
        actual = list(reversed(expected))
        with tempfile.TemporaryDirectory() as td:
            doc = Path(td) / 'README.md'
            self._write_tool_readme(doc, actual)
            errors = check_docs.tool_table_errors([(doc, '工具')])
        self.assertEqual(len(errors), 1)
        self.assertIn('TOOL_TABLE_ORDER', errors[0])
        self.assertIn('第 1 个工具应为 `%s`' % expected[0], errors[0])

    def test_readme_json_blocks_parse(self):
        blocks = []
        for name in check_docs.README_NAMES:
            blocks.extend(check_docs.parse_blocks(ROOT / name))
        self.assertGreaterEqual(sum(1 for b in blocks if b.lang == 'json'), 4)
        self.assertEqual(check_docs.json_block_errors(blocks), [])

    def test_external_and_anchor_links_are_ignored(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            doc = root / 'README.md'
            doc.write_text(
                '[site](https://example.com)\n[anchor](#section)\n[mail](mailto:a@b.com)\n',
                encoding='utf-8',
            )
            self.assertEqual(check_docs.relative_link_failures(doc, root), [])

    def test_missing_relative_link_is_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            doc = root / 'README.md'
            doc.write_text('[missing](docs/nope.md)\n', encoding='utf-8')
            errors = check_docs.relative_link_failures(doc, root)
            self.assertEqual(len(errors), 1)
            self.assertIn('docs/nope.md', errors[0])

    def test_link_outside_repository_is_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / 'repo'
            root.mkdir()
            doc = root / 'README.md'
            doc.write_text('[outside](../outside.md)\n', encoding='utf-8')
            errors = check_docs.relative_link_failures(doc, root)
            self.assertEqual(len(errors), 1)
            self.assertIn('仓库外', errors[0])

    def test_command_script_paths_are_validated(self):
        block = check_docs.Block(
            path=Path('README.md'), index=1, line=10, lang='bash',
            body='python3 scripts/check_docs.py\npython scripts/does_not_exist.py',
        )
        commands, errors = check_docs.bash_commands([block])
        self.assertEqual(errors, [])
        found = check_docs.command_errors(commands, ROOT)
        self.assertEqual(len(found), 1)
        self.assertIn('does_not_exist.py', found[0])

    def test_unknown_command_and_placeholder_are_reported(self):
        block = check_docs.Block(
            path=Path('README.md'), index=1, line=20, lang='bash',
            body='frobnicate --all\npython3 -m <module>',
        )
        commands, errors = check_docs.bash_commands([block])
        self.assertEqual(errors, [])
        found = check_docs.command_errors(commands, ROOT)
        self.assertEqual(len(found), 2)
        self.assertIn('未知可执行命令', found[0])
        self.assertIn('占位符', found[1])


if __name__ == '__main__':
    unittest.main()
