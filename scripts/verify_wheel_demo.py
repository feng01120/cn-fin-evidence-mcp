# -*- coding: utf-8 -*-
"""构建 wheel，并在没有仓库 data 目录的临时 venv 中验证内置 demo。

检查六件事：
1. wheel 包含 demo_data/material_review.json 与 6 个 demo 数据集；
2. 临时 venv 只装 wheel 及其依赖，pip check 通过；
3. fin-evidence demo 不依赖仓库 data/，仍能跑出重述演示；
4. 安装后的 verify_fact 能识别已复核的后发重述；
5. 通过标准输入输出启动 `fin-evidence serve`，initialize 返回包版本，tools/list
   恰好 8 个工具，verify_fact 返回 restatement_match；
6. 全程不得读取仓库 data/raw，并用 sitecustomize 审计钩子记录违规读取。

该脚本只使用临时目录，不写入仓库构建产物。
"""
import importlib.util
import os
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEDGER = 'fin_evidence/demo_data/material_review.json'
EXPECTED_TOOLS = (
    'list_companies', 'get_statement', 'get_ratio', 'get_evidence',
    'verify_fact', 'get_source_comparison', 'get_quality_report',
    'get_chain_status',
)
RAW_ROOT = ROOT / 'data' / 'raw'

RAW_GUARD = '''\
import os
import sys

_RAW = os.environ.get('FIN_EVIDENCE_GUARD_RAW', '')
_LOG = os.environ.get('FIN_EVIDENCE_GUARD_LOG', '')
if _RAW and _LOG:
    _raw = os.path.realpath(_RAW)

    def _audit(event, args):
        if event != 'open' or not args:
            return
        try:
            path = os.path.realpath(os.fspath(args[0]))
        except (TypeError, ValueError):
            return
        if path == _raw or path.startswith(_raw + os.sep):
            with open(_LOG, 'a', encoding='utf-8') as handle:
                handle.write(path + '\\n')
            raise RuntimeError('wheel smoke 读取了仓库 data/raw: %s' % path)

    sys.addaudithook(_audit)
'''


class WheelCheckError(RuntimeError):
    pass


def _is_within(path, root):
    try:
        Path(path).resolve().relative_to(Path(root).resolve())
    except ValueError:
        return False
    return True


def check_server_info(info, expected_version):
    if not isinstance(info, dict):
        raise WheelCheckError('serverInfo 不是对象: %r' % info)
    if info.get('name') != 'cn-fin-evidence':
        raise WheelCheckError('serverInfo.name 不是 cn-fin-evidence: %r' % info.get('name'))
    if info.get('version') != expected_version:
        raise WheelCheckError('serverInfo.version=%r，应为包版本 %r'
                              % (info.get('version'), expected_version))
    return expected_version


def check_tools(tools):
    if not isinstance(tools, list):
        raise WheelCheckError('tools 不是数组: %r' % tools)
    names = [item.get('name') if isinstance(item, dict) else None for item in tools]
    if any(not name for name in names):
        raise WheelCheckError('tools/list 含无名工具: %r' % tools)
    if len(names) != len(set(names)):
        raise WheelCheckError('tools/list 返回重复工具: %s' % names)
    missing = sorted(set(EXPECTED_TOOLS) - set(names))
    extra = sorted(set(names) - set(EXPECTED_TOOLS))
    if missing or extra:
        raise WheelCheckError('工具集合不是 7 个：missing=%s extra=%s'
                              % (missing or '[]', extra or '[]'))
    return names


def check_restatement(payload):
    data = payload.get('data') if isinstance(payload, dict) else None
    if not isinstance(data, dict) or data.get('verdict') != 'restatement_match':
        raise WheelCheckError('verify_fact 未返回 restatement_match: %r' % (data,))
    meta = payload.get('meta') or {}
    if meta.get('reviewed_restatement') is not True:
        raise WheelCheckError('verify_fact 未标记 reviewed_restatement')
    quality = payload.get('quality') or {}
    if quality.get('status') != 'warning':
        raise WheelCheckError('重述核对 quality.status 应为 warning: %r' % quality)
    evidence = payload.get('evidence') or []
    if not evidence or evidence[0].get('page') != 148:
        raise WheelCheckError('重述核对证据页码不是 148: %r' % evidence[:1])
    return data


def check_demo_dataset_path(value, demo_root, raw_root):
    if not isinstance(value, (str, os.PathLike)):
        raise WheelCheckError('数据集路径不是字符串: %r' % (value,))
    path = Path(value).resolve()
    if _is_within(path, raw_root):
        raise WheelCheckError('数据集路径落在仓库 data/raw: %s' % path)
    if not _is_within(path, demo_root):
        raise WheelCheckError('数据集路径不在 wheel 内置 demo_data: %s' % path)
    return path


def read_raw_reads(log_path, raw_root):
    """读取审计钩子日志，只返回确实落在 data/raw 的路径。"""
    log = Path(log_path)
    if not log.is_file():
        return []
    violations = []
    for line in log.read_text(encoding='utf-8').splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            path = Path(line).resolve()
        except (OSError, RuntimeError):
            violations.append(line)
            continue
        if _is_within(path, raw_root):
            violations.append(str(path))
    return violations


def _smoke_module():
    spec = importlib.util.spec_from_file_location(
        'smoke_mcp_for_wheel', ROOT / 'scripts' / 'smoke_mcp.py')
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def check_mcp_stdio(fin_evidence, cwd, expected_version, demo_root,
                    raw_root, guard_log):
    smoke = _smoke_module()
    guard_dir = Path(guard_log).parent / 'guardsite'
    env = clean_env()
    env['PYTHONPATH'] = str(guard_dir)
    env['FIN_EVIDENCE_GUARD_RAW'] = str(Path(raw_root).resolve())
    env['FIN_EVIDENCE_GUARD_LOG'] = str(Path(guard_log).resolve())
    proc = subprocess.Popen(
        [str(fin_evidence), 'serve'],
        cwd=str(cwd), env=env, stdin=subprocess.PIPE, stdout=subprocess.PIPE,
        stderr=subprocess.PIPE, text=True, bufsize=1,
    )
    try:
        init = smoke.call(proc, 1, 'initialize', {
            'protocolVersion': '2024-11-05',
            'capabilities': {},
            'clientInfo': {'name': 'wheel-smoke', 'version': '0.0.1'},
        }, tool='initialize')
        check_server_info(init.get('serverInfo') or {}, expected_version)
        smoke.send(proc, {'jsonrpc': '2.0', 'method': 'notifications/initialized'})

        listed = smoke.call(proc, 2, 'tools/list', tool='tools/list')
        names = check_tools(listed.get('tools') or [])

        response = smoke.call(proc, 3, 'tools/call', {
            'name': 'verify_fact',
            'arguments': {'stock_code': '601088', 'period': '2025',
                          'metric': 'total_assets', 'claimed_value': 903830},
        }, tool='verify_fact')
        payload = smoke.success_payload('verify_fact', response)
        data = check_restatement(payload)
        actual = payload.get('data', {}).get('actual_value')
        if actual != 627761:
            raise WheelCheckError('verify_fact 原披露值不是 627761: %r' % actual)

        statement = smoke.call(proc, 4, 'tools/call', {
            'name': 'get_statement',
            'arguments': {'stock_code': '601088', 'period': '2025', 'limit': 1},
        }, tool='get_statement')
        statement_payload = smoke.success_payload('get_statement', statement)
        dataset_path = check_demo_dataset_path(
            statement_payload.get('meta', {}).get('dataset_path'), demo_root, raw_root)
    finally:
        smoke.stop_server(proc)

    if proc.returncode != 0:
        raise WheelCheckError('MCP server 退出码 %r，应为 0' % proc.returncode)
    violations = read_raw_reads(guard_log, raw_root)
    if violations:
        raise WheelCheckError('读取了仓库 data/raw: %s' % violations[:3])
    return {
        'version': expected_version,
        'tools': len(names),
        'verdict': data['verdict'],
        'dataset_path': str(dataset_path),
        'raw_reads': 0,
    }


VERIFY_CODE = '''\
import json
from fin_evidence.server import verify_fact
result = verify_fact("601088", "2025", "total_assets", 903830)
assert result["data"]["verdict"] == "restatement_match", result
assert result["meta"]["reviewed_restatement"] is True, result
assert result["quality"]["status"] == "warning", result
print(json.dumps({
    "verdict": result["data"]["verdict"],
    "reviewed_restatement": result["meta"]["reviewed_restatement"],
    "quality": result["quality"]["status"],
}, ensure_ascii=False))
'''


def clean_env():
    env = os.environ.copy()
    for key in ('FIN_EVIDENCE_DATA', 'PYTHONPATH'):
        env.pop(key, None)
    return env


def run(label, command, cwd):
    proc = subprocess.run(
        command,
        cwd=str(cwd),
        env=clean_env(),
        text=True,
        capture_output=True,
    )
    if proc.returncode != 0:
        print('FAIL %s (exit=%d)' % (label, proc.returncode))
        output = ((proc.stdout or '') + '\n' + (proc.stderr or '')).strip()
        if output:
            print(output[-3000:])
        raise SystemExit(proc.returncode or 1)
    return proc


def main():
    started = time.time()
    with tempfile.TemporaryDirectory(prefix='fin-evidence-wheel-') as td:
        tmp = Path(td)
        wheelhouse = tmp / 'wheelhouse'
        wheelhouse.mkdir()

        print('[1/6] build wheel ... ', end='', flush=True)
        run('build wheel', [sys.executable, '-m', 'pip', 'wheel',
                            '--no-deps', '--wheel-dir', str(wheelhouse), '.'], ROOT)
        wheels = sorted(wheelhouse.glob('*.whl'))
        if len(wheels) != 1:
            print('FAIL 期望恰好 1 个 wheel，实际 %d 个' % len(wheels))
            return 1
        wheel = wheels[0]
        print('PASS (%s, %.1f KB)' % (wheel.name, wheel.stat().st_size / 1024))

        print('[2/6] inspect wheel demo data ... ', end='', flush=True)
        with zipfile.ZipFile(wheel) as archive:
            names = archive.namelist()
        if LEDGER not in names:
            print('FAIL wheel 缺少 %s' % LEDGER)
            return 1
        demo_json = [n for n in names if n.startswith('fin_evidence/demo_data/') and n.endswith('.json')]
        facts = [n for n in demo_json if n.endswith('/facts.json')]
        if len(facts) != 6:
            print('FAIL 期望 6 个 demo facts.json，实际 %d 个' % len(facts))
            return 1
        print('PASS (material_review.json + %d JSON / %d 数据集)' % (len(demo_json), len(facts)))

        venv = tmp / 'venv'
        print('[3/6] create isolated venv ... ', end='', flush=True)
        run('create venv', [sys.executable, '-m', 'venv', str(venv)], tmp)
        print('PASS')

        pip = venv / 'bin' / 'pip'
        python = venv / 'bin' / 'python'
        fin_evidence = venv / 'bin' / 'fin-evidence'

        print('[4/6] install wheel + pip check ... ', end='', flush=True)
        run('install wheel', [str(pip), 'install', '--quiet', str(wheel)], tmp)
        check = run('pip check', [str(pip), 'check'], tmp)
        print('PASS (%s)' % ((check.stdout or '').strip() or 'no broken requirements'))

        print('[5/6] demo + verify_fact without repo data ... ', end='', flush=True)
        demo = run('fin-evidence demo', [str(fin_evidence), 'demo'], tmp)
        demo_out = (demo.stdout or '') + (demo.stderr or '')
        for token in ('datasets=6', 'companies=2', 'restatement_match', 'pass_with_restatement'):
            if token not in demo_out:
                print('FAIL demo 输出缺少 %r' % token)
                print(demo_out[-3000:])
                return 1
        verify = run('verify_fact', [str(python), '-c', VERIFY_CODE], tmp)
        print('PASS (%s -> %s)' % ('demo', (verify.stdout or '').strip()))

        print('[6/6] MCP stdio in isolated venv ... ', end='', flush=True)
        version = run('installed package version', [
            str(python), '-c',
            'from importlib.metadata import version; print(version("cn-fin-evidence"))',
        ], tmp)
        expected_version = (version.stdout or '').strip()
        demo_path = run('installed demo path', [
            str(python), '-c',
            'import pathlib, fin_evidence; '
            'print(pathlib.Path(fin_evidence.__file__).resolve().parent / "demo_data")',
        ], tmp)
        demo_root = Path((demo_path.stdout or '').strip())
        if not demo_root.is_dir():
            print('FAIL 安装后的 demo_data 不存在: %s' % demo_root)
            return 1

        guard_log = tmp / 'raw_reads.log'
        guard_dir = tmp / 'guardsite'
        guard_dir.mkdir()
        (guard_dir / 'sitecustomize.py').write_text(RAW_GUARD, encoding='utf-8')
        try:
            stdio = check_mcp_stdio(
                fin_evidence, tmp, expected_version, demo_root,
                RAW_ROOT, guard_log)
        except WheelCheckError as exc:
            print('FAIL %s' % exc)
            return 1
        print('PASS (%d tools, version=%s, verdict=%s, dataset=%s, raw_reads=%d)' % (
            stdio['tools'], stdio['version'], stdio['verdict'],
            stdio['dataset_path'], stdio['raw_reads']))

    print('ALL PASS in %.1fs' % (time.time() - started))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
