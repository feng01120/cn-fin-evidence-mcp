# -*- coding: utf-8 -*-
"""门禁命令清单一致性检查器的回归测试。"""
import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'check_gate_commands', ROOT / 'scripts' / 'check_gate_commands.py')
check_gate_commands = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check_gate_commands)


def write_project(directory: Path, required):
    path = directory / 'project.json'
    path.write_text(json.dumps({'repo': str(ROOT), 'required': required},
                               ensure_ascii=False, indent=2), encoding='utf-8')
    return path


def write_verify_all(directory: Path, steps):
    """写出可被 AST 解析的 STEPS；命令故意指向写文件，用于证明不会被调用。"""
    sentinel = directory / 'sentinel.txt'
    lines = ['import sys', '', 'STEPS = [']
    for index, name in enumerate(steps, 1):
        command = 'open(r"%s", "a").write("%s")' % (sentinel, name)
        lines.append("    (%r, '步骤%d', [sys.executable, '-c', %r]),"
                     % (name, index, command))
    lines.append(']')
    path = directory / 'verify_all.py'
    path.write_text('\n'.join(lines) + '\n', encoding='utf-8')
    return path, sentinel


def run_main(project_path, verify_all_path):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = check_gate_commands.main([
            '--project-json', str(project_path),
            '--verify-all', str(verify_all_path),
        ])
    return code, output.getvalue()


class TestCheckGateCommands(unittest.TestCase):
    def test_consistent_lists_pass_and_commands_are_not_executed(self):
        with tempfile.TemporaryDirectory() as td:
            directory = Path(td)
            steps = ['compile', 'test', 'audit', 'schema']
            project = write_project(directory, steps)
            verify_all, sentinel = write_verify_all(directory, steps)
            code, output = run_main(project, verify_all)
            self.assertFalse(sentinel.exists(), '检查器不应执行 STEPS 中的命令')
        self.assertEqual(code, 0, output)
        result = json.loads(output[output.index('{'):])
        self.assertEqual(result['status'], 'pass')
        self.assertEqual(result['required_count'], 4)
        self.assertEqual(result['steps_count'], 4)

    def test_missing_required_step_fails_with_name(self):
        with tempfile.TemporaryDirectory() as td:
            directory = Path(td)
            required = ['compile', 'test', 'audit']
            steps = ['compile', 'test', 'audit', 'code_gate']
            project = write_project(directory, required)
            verify_all, _ = write_verify_all(directory, steps)
            code, output = run_main(project, verify_all)
        self.assertEqual(code, 1)
        self.assertIn('MISSING_FROM_REQUIRED: code_gate', output)

    def test_order_mismatch_fails(self):
        with tempfile.TemporaryDirectory() as td:
            directory = Path(td)
            required = ['compile', 'test', 'audit']
            steps = ['compile', 'audit', 'test']
            project = write_project(directory, required)
            verify_all, _ = write_verify_all(directory, steps)
            code, output = run_main(project, verify_all)
        self.assertEqual(code, 1)
        self.assertIn('ORDER_MISMATCH', output)
        result = json.loads(output[output.index('{'):])
        self.assertEqual(result['order_mismatch'][0]['required'], 'test')
        self.assertEqual(result['order_mismatch'][0]['steps'], 'audit')

    def test_extra_required_step_fails_with_name(self):
        with tempfile.TemporaryDirectory() as td:
            directory = Path(td)
            required = ['compile', 'test', 'ghost']
            steps = ['compile', 'test']
            project = write_project(directory, required)
            verify_all, _ = write_verify_all(directory, steps)
            code, output = run_main(project, verify_all)
        self.assertEqual(code, 1)
        self.assertIn('EXTRA_IN_REQUIRED: ghost', output)


if __name__ == '__main__':
    unittest.main()
