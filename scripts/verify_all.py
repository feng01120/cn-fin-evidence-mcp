# -*- coding: utf-8 -*-
"""完整验收入口：门禁清单一致性 → 版本一致性 → 编译 → 单元测试 → 数据审计 → 20 条证据验收 → 证据原文全量复核 → 核心证据基准 → 审计日志哈希链 → 报告一致性 → 工具 schema 快照 → MCP stdio 冒烟 → 文档检查 → 错误码目录。

任一步失败立即停止，返回该步退出码；全部通过时打印每一步 PASS 与总耗时。
"""
import os
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / 'src'


def step_env():
    env = os.environ.copy()
    current = env.get('PYTHONPATH')
    env['PYTHONPATH'] = str(SRC) if not current else str(SRC) + os.pathsep + current
    return env


STEPS = [
    ('gate_commands', '门禁命令清单', [sys.executable, 'scripts/check_gate_commands.py']),
    ('version_consistency', '版本一致性', [sys.executable, 'scripts/check_version_consistency.py']),
    ('compile', '编译检查', [sys.executable, '-m', 'compileall', '-q', 'src', 'scripts', 'tests']),
    ('test', '单元测试', [sys.executable, '-m', 'unittest', 'discover', '-s', 'tests', '-v']),
    ('audit', '数据审计', [sys.executable, 'scripts/audit_data.py', '--baseline',
                           'data/audit_warning_baseline.json']),
    ('acceptance', '20 条证据验收', [sys.executable, 'scripts/accept_20.py']),
    ('evidence_sources', '证据原文全量复核', [sys.executable, 'scripts/check_evidence_sources.py']),
    ('benchmark', '核心证据基准', [sys.executable, 'scripts/run_evidence_benchmark.py']),
    ('audit_chain', '审计日志哈希链', [sys.executable, 'scripts/verify_audit_log.py',
                                      '--allow-legacy']),
    ('reports', '报告一致性', [sys.executable, 'scripts/check_reports.py']),
    ('schema', '工具 schema 快照', [sys.executable, 'scripts/check_tool_schema.py']),
    ('mcp_smoke', 'MCP stdio 冒烟', [sys.executable, 'scripts/smoke_mcp.py']),
    ('docs', '文档一致性', [sys.executable, 'scripts/check_docs.py']),
    ('error_codes', '错误码目录', [sys.executable, 'scripts/check_error_codes.py']),
]


def tail(text, limit=3000):
    text = (text or '').strip()
    return text[-limit:] if len(text) > limit else text


def main():
    total_start = time.time()
    print('repo: %s' % ROOT)
    for index, (name, label, command) in enumerate(STEPS, 1):
        print('[%d/%d] %s: %s ... ' % (index, len(STEPS), name, label), end='', flush=True)
        start = time.time()
        proc = subprocess.run(
            command,
            cwd=str(ROOT),
            env=step_env(),
            text=True,
            capture_output=True,
        )
        elapsed = time.time() - start
        if proc.returncode != 0:
            print('FAIL (%.1fs, exit=%d)' % (elapsed, proc.returncode))
            output = tail((proc.stdout or '') + '\n' + (proc.stderr or ''))
            if output:
                print(output)
            print('FAILED at %s; total %.1fs' % (name, time.time() - total_start))
            return proc.returncode or 1
        print('PASS (%.1fs)' % elapsed)
    print('ALL PASS in %.1fs' % (time.time() - total_start))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
