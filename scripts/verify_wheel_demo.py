# -*- coding: utf-8 -*-
"""构建 wheel，并在没有仓库 data 目录的临时 venv 中验证内置 demo。

检查四件事：
1. wheel 包含 demo_data/material_review.json 与 6 个 demo 数据集；
2. 临时 venv 只装 wheel 及其依赖，pip check 通过；
3. fin-evidence demo 不依赖仓库 data/，仍能跑出重述演示；
4. 安装后的 verify_fact 能识别已复核的后发重述。

该脚本只使用临时目录，不写入仓库构建产物。
"""
import os
import subprocess
import sys
import tempfile
import time
import zipfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEDGER = 'fin_evidence/demo_data/material_review.json'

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

        print('[1/5] build wheel ... ', end='', flush=True)
        run('build wheel', [sys.executable, '-m', 'pip', 'wheel',
                            '--no-deps', '--wheel-dir', str(wheelhouse), '.'], ROOT)
        wheels = sorted(wheelhouse.glob('*.whl'))
        if len(wheels) != 1:
            print('FAIL 期望恰好 1 个 wheel，实际 %d 个' % len(wheels))
            return 1
        wheel = wheels[0]
        print('PASS (%s, %.1f KB)' % (wheel.name, wheel.stat().st_size / 1024))

        print('[2/5] inspect wheel demo data ... ', end='', flush=True)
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
        print('[3/5] create isolated venv ... ', end='', flush=True)
        run('create venv', [sys.executable, '-m', 'venv', str(venv)], tmp)
        print('PASS')

        pip = venv / 'bin' / 'pip'
        python = venv / 'bin' / 'python'
        fin_evidence = venv / 'bin' / 'fin-evidence'

        print('[4/5] install wheel + pip check ... ', end='', flush=True)
        run('install wheel', [str(pip), 'install', '--quiet', str(wheel)], tmp)
        check = run('pip check', [str(pip), 'check'], tmp)
        print('PASS (%s)' % ((check.stdout or '').strip() or 'no broken requirements'))

        print('[5/5] demo + verify_fact without repo data ... ', end='', flush=True)
        demo = run('fin-evidence demo', [str(fin_evidence), 'demo'], tmp)
        demo_out = (demo.stdout or '') + (demo.stderr or '')
        for token in ('datasets=6', 'companies=2', 'restatement_match', 'pass_with_restatement'):
            if token not in demo_out:
                print('FAIL demo 输出缺少 %r' % token)
                print(demo_out[-3000:])
                return 1
        verify = run('verify_fact', [str(python), '-c', VERIFY_CODE], tmp)
        print('PASS (%s -> %s)' % ('demo', (verify.stdout or '').strip()))

    print('ALL PASS in %.1fs' % (time.time() - started))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
