# -*- coding: utf-8 -*-
"""GitHub Issue 与 PR 模板守卫的回归测试。"""

import importlib.util
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location('check_templates', ROOT / 'scripts' / 'check_templates.py')
check_templates = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check_templates)


class TestCheckTemplates(unittest.TestCase):
    def _copy_github(self, root: Path) -> None:
        shutil.copytree(ROOT / '.github', root / '.github', dirs_exist_ok=True)

    def _replace(self, path: Path, old: str, new: str) -> None:
        text = path.read_text(encoding='utf-8')
        self.assertIn(old, text)
        path.write_text(text.replace(old, new), encoding='utf-8')

    def test_repository_templates_are_complete(self):
        self.assertEqual(check_templates.check_repository(ROOT), [])

    def test_missing_template_file_is_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_github(root)
            (root / '.github' / 'ISSUE_TEMPLATE' / 'installation.yml').unlink()
            errors = check_templates.check_repository(root)
        self.assertTrue(any('installation.yml: FILE_MISSING' in error for error in errors), errors)

    def test_required_field_missing_is_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_github(root)
            path = root / '.github' / 'ISSUE_TEMPLATE' / 'evidence-dispute.yml'
            self._replace(path, 'id: evidence_locator', 'id: evidence_reference')
            errors = check_templates.check_repository(root)
        self.assertTrue(any('FIELD_MISSING: evidence_locator' in error for error in errors), errors)
        self.assertTrue(any('evidence-dispute.yml' in error for error in errors), errors)

    def test_label_drift_is_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_github(root)
            path = root / '.github' / 'ISSUE_TEMPLATE' / 'evidence-dispute.yml'
            self._replace(path, 'labels: ["bug"]', 'labels: ["docs"]')
            errors = check_templates.check_repository(root)
        self.assertTrue(any('LABEL_MISSING: bug' in error for error in errors), errors)

    def test_sensitive_warning_missing_is_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_github(root)
            path = root / '.github' / 'ISSUE_TEMPLATE' / 'evidence-dispute.yml'
            self._replace(path, '完整 PDF', '完整文件')
            errors = check_templates.check_repository(root)
        self.assertTrue(any('SENSITIVE_WARNING_MISSING: 完整 PDF' in error for error in errors), errors)

    def test_pr_heading_and_checklist_are_checked(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_github(root)
            path = root / '.github' / 'PULL_REQUEST_TEMPLATE.md'
            self._replace(path, '## 安全检查', '## 安全说明')
            errors = check_templates.check_repository(root)
        self.assertTrue(any('PR_HEADING_MISSING: ## 安全检查' in error for error in errors), errors)

    def test_config_and_shell_field_drift_are_reported(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            self._copy_github(root)
            config = root / '.github' / 'ISSUE_TEMPLATE' / 'config.yml'
            self._replace(config, 'blank_issues_enabled: false', 'blank_issues_enabled: true')
            form = root / '.github' / 'ISSUE_TEMPLATE' / 'evidence-dispute.yml'
            self._replace(form, 'render: shell', 'render: text')
            errors = check_templates.check_repository(root)
        self.assertTrue(any('BLANK_ISSUES_NOT_DISABLED' in error for error in errors), errors)
        self.assertTrue(any('FIELD_RENDER_SHELL: reproduction_command' in error for error in errors), errors)


if __name__ == '__main__':
    unittest.main()
