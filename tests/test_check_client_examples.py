# -*- coding: utf-8 -*-
"""MCP 客户端配置示例检查器的回归测试。"""
import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'check_client_examples', ROOT / 'scripts' / 'check_client_examples.py')
check_client_examples = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check_client_examples)


def claude_config(command='fin-evidence', args=None, **overrides):
    config = {
        'command': command,
        'args': args if args is not None else ['--data', 'data', 'serve'],
    }
    config.update(overrides)
    return {'mcpServers': {'cn-fin-evidence': config}}


def vscode_config(command='fin-evidence', args=None, **overrides):
    config = {
        'type': 'stdio',
        'command': command,
        'args': args if args is not None else ['--data', '${workspaceFolder}/data', 'serve'],
    }
    config.update(overrides)
    return {'servers': {'cn-fin-evidence': config}}


def cursor_config(command='fin-evidence', args=None, **overrides):
    config = {
        'command': command,
        'args': args if args is not None else [
            '--data', '/absolute/path/to/cn-fin-evidence-mcp/data', 'serve'],
    }
    config.update(overrides)
    return {'mcpServers': {'cn-fin-evidence': config}}


def write_json(path, value):
    path.write_text(json.dumps(value, ensure_ascii=False), encoding='utf-8')


def run_main(claude_path, vscode_path, cursor_path):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = check_client_examples.main([
            '--claude', str(claude_path),
            '--vscode', str(vscode_path),
            '--cursor', str(cursor_path),
        ])
    return code, json.loads(output.getvalue())


def write_trio(directory, claude=None, vscode=None, cursor=None):
    claude_path = directory / 'claude-desktop.json'
    vscode_path = directory / 'mcp.json'
    cursor_path = directory / 'cursor-mcp.json'
    write_json(claude_path, claude if claude is not None else claude_config())
    write_json(vscode_path, vscode if vscode is not None else vscode_config())
    write_json(cursor_path, cursor if cursor is not None else cursor_config())
    return claude_path, vscode_path, cursor_path


class TestCheckClientExamples(unittest.TestCase):
    def test_repository_examples_pass(self):
        code, result = run_main(
            ROOT / 'examples' / 'claude-desktop.json',
            ROOT / '.vscode' / 'mcp.json',
            ROOT / 'examples' / 'cursor-mcp.json',
        )
        self.assertEqual(code, 0)
        self.assertEqual(result['status'], 'pass')
        self.assertEqual(len(result['examples']), 3)
        self.assertEqual([item['label'] for item in result['examples']],
                         ['Claude Desktop', 'VS Code', 'Cursor'])
        self.assertEqual(result['examples'][0]['data_arg'],
                         '/absolute/path/to/cn-fin-evidence-mcp/data')
        self.assertEqual(result['examples'][1]['data_arg'], '${workspaceFolder}/data')
        self.assertEqual(result['examples'][2]['data_arg'],
                         '/absolute/path/to/cn-fin-evidence-mcp/data')

    def test_cursor_example_passes(self):
        with tempfile.TemporaryDirectory() as td:
            claude_path, vscode_path, cursor_path = write_trio(Path(td))
            code, result = run_main(claude_path, vscode_path, cursor_path)
        self.assertEqual(code, 0)
        self.assertEqual(result['status'], 'pass')
        cursor_summary = result['examples'][2]
        self.assertEqual(cursor_summary['label'], 'Cursor')
        self.assertEqual(cursor_summary['path'], str(cursor_path))
        self.assertEqual(cursor_summary['status'], 'pass')
        self.assertEqual(cursor_summary['data_arg'],
                         '/absolute/path/to/cn-fin-evidence-mcp/data')

    def test_cursor_missing_file_fails(self):
        with tempfile.TemporaryDirectory() as td:
            claude_path, vscode_path, cursor_path = write_trio(Path(td))
            cursor_path.unlink()
            code, result = run_main(claude_path, vscode_path, cursor_path)
        self.assertEqual(code, 1)
        self.assertEqual(result['status'], 'fail')
        missing = [e for e in result['errors'] if e['code'] == 'FILE_MISSING']
        self.assertEqual(len(missing), 1)
        self.assertEqual(missing[0]['example'], 'Cursor')

    def test_cursor_container_error_fails(self):
        cursor = cursor_config()
        cursor['servers'] = cursor.pop('mcpServers')
        with tempfile.TemporaryDirectory() as td:
            claude_path, vscode_path, cursor_path = write_trio(Path(td), cursor=cursor)
            code, result = run_main(claude_path, vscode_path, cursor_path)
        self.assertEqual(code, 1)
        container = [e for e in result['errors'] if e['code'] == 'CONTAINER_MISSING']
        self.assertEqual(len(container), 1)
        self.assertEqual(container[0]['example'], 'Cursor')
        self.assertEqual(container[0]['detail'], 'mcpServers')

    def test_cursor_command_drift_fails(self):
        with tempfile.TemporaryDirectory() as td:
            claude_path, vscode_path, cursor_path = write_trio(
                Path(td), cursor=cursor_config(command='python3'))
            code, result = run_main(claude_path, vscode_path, cursor_path)
        self.assertEqual(code, 1)
        command = [e for e in result['errors']
                   if e['code'] == 'COMMAND_NOT_FIN_EVIDENCE']
        self.assertEqual(len(command), 1)
        self.assertEqual(command[0]['example'], 'Cursor')

    def test_missing_serve_fails(self):
        with tempfile.TemporaryDirectory() as td:
            claude_path, vscode_path, cursor_path = write_trio(
                Path(td), claude=claude_config(args=['--data', 'data']))
            code, result = run_main(claude_path, vscode_path, cursor_path)
        self.assertEqual(code, 1)
        self.assertEqual(result['status'], 'fail')
        self.assertIn('ARGS_END_NOT_SERVE', [e['code'] for e in result['errors']])

    def test_wrong_command_fails(self):
        with tempfile.TemporaryDirectory() as td:
            claude_path, vscode_path, cursor_path = write_trio(
                Path(td), claude=claude_config(command='python3'))
            code, result = run_main(claude_path, vscode_path, cursor_path)
        self.assertEqual(code, 1)
        self.assertIn('COMMAND_NOT_FIN_EVIDENCE', [e['code'] for e in result['errors']])

    def test_wrong_vscode_transport_fails(self):
        with tempfile.TemporaryDirectory() as td:
            claude_path, vscode_path, cursor_path = write_trio(
                Path(td), vscode=vscode_config(type='sse'))
            code, result = run_main(claude_path, vscode_path, cursor_path)
        self.assertEqual(code, 1)
        self.assertIn('TYPE_INVALID', [e['code'] for e in result['errors']])

    def test_secret_material_fails(self):
        secret = 'sk-' + ('a' * 24)
        with tempfile.TemporaryDirectory() as td:
            claude = claude_config(env={'OPENAI_API_KEY': secret})
            claude_path, vscode_path, cursor_path = write_trio(
                Path(td), claude=claude)
            code, result = run_main(claude_path, vscode_path, cursor_path)
        self.assertEqual(code, 1)
        self.assertTrue(any(e['code'].startswith('SECRET') for e in result['errors']))
        self.assertNotIn(secret, json.dumps(result, ensure_ascii=False))

    def test_missing_data_argument_fails(self):
        with tempfile.TemporaryDirectory() as td:
            claude_path, vscode_path, cursor_path = write_trio(
                Path(td), claude=claude_config(args=['serve']))
            code, result = run_main(claude_path, vscode_path, cursor_path)
        self.assertEqual(code, 1)
        self.assertIn('DATA_ARG_MISSING', [e['code'] for e in result['errors']])


if __name__ == '__main__':
    unittest.main()
