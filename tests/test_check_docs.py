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
