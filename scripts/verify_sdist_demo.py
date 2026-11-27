# -*- coding: utf-8 -*-
"""构建 sdist，并在没有仓库 data 目录的临时 venv 中验证内置 demo。

检查五件事：
1. sdist 包含 pyproject.toml、LICENSE、README.md、material_review.json；
2. sdist 恰好带 6 个 demo 数据集，每个数据集含 7 个 JSON，且不夹带仓库 data/；
3. 临时 venv 只从 sdist 安装，pip check 通过；
4. fin-evidence demo 不依赖仓库 data/，输出 datasets=6、companies=2 与重述演示；
5. 安装后的 verify_fact 能识别已复核的后发重述。

构建使用临时源码副本，不写入仓库构建产物。
"""
import io
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import time
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DEMO_PREFIX = 'src/fin_evidence/demo_data/'
DEMO_LEDGER = DEMO_PREFIX + 'material_review.json'
REQUIRED_FILES = (
    'pyproject.toml',
    'LICENSE',
    'README.md',
    DEMO_LEDGER,
)
DEMO_DATASETS = 6
DEMO_FILES = (
    'facts.json',
    'meta.json',
    'ratios.json',
    'checks.json',
    'rows.json',
    'sina.json',
    'structured.json',
)
DEMO_JSON_COUNT = 1 + DEMO_DATASETS * len(DEMO_FILES)
STAGE_IGNORE = shutil.ignore_patterns(
    '.git', 'data', 'dist', 'build', '.venv', '.pytest_cache',
    '__pycache__', '*.pyc', '*.egg-info',
)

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


def relative_members(members):
    """去掉 sdist 顶层目录，返回相对路径与路径安全问题。"""
    names = []
    problems = []
    for raw in members:
        name = str(raw).replace('\\', '/')
        if name.startswith('./'):
            name = name[2:]
        if not name:
            continue
        if name.startswith('/') or any(part == '..' for part in name.split('/')):
            problems.append('UNSAFE_MEMBER: %s' % raw)
            continue
        names.append(name)
    if not names:
        return [], problems + ['EMPTY_MEMBER_LIST']
    roots = sorted({name.split('/', 1)[0] for name in names})
    if len(roots) != 1:
        return [], problems + ['ROOT_MIXED: %s' % ', '.join(roots)]
    root = roots[0]
    relative = []
    for name in names:
        if not name.startswith(root + '/'):
            problems.append('ROOT_MIXED: %s' % name)
            continue
        tail = name[len(root) + 1:]
        if tail:
            relative.append(tail)
    return relative, problems


def check_members(members):
    """检查 sdist 成员清单，返回 (问题列表, 统计信息)。"""
    relative, problems = relative_members(members)
    if not relative:
        return problems or ['EMPTY_MEMBER_LIST'], {
            'files': 0, 'demo_datasets': 0, 'demo_json': 0, 'companies': 0,
        }

    for required in REQUIRED_FILES:
        if required not in relative:
            problems.append('MISSING: %s' % required)
    if any(name.startswith('data/') for name in relative):
        problems.append('REPO_DATA_INCLUDED: sdist 不应包含仓库 data/')

    demo_json = sorted(
        name for name in relative
        if name.startswith(DEMO_PREFIX) and name.endswith('.json')
    )
    facts = sorted(name for name in demo_json if name.endswith('/facts.json'))
    if len(facts) != DEMO_DATASETS:
        problems.append('DEMO_DATASET_COUNT: 期望 %d，实际 %d' % (DEMO_DATASETS, len(facts)))

    datasets = sorted({name[:-len('/facts.json')] for name in facts})
    for dataset in datasets:
        for filename in DEMO_FILES:
            member = dataset + '/' + filename
            if member not in relative:
                problems.append('MISSING_DEMO_FILE: %s' % member)

    if len(demo_json) != DEMO_JSON_COUNT:
        problems.append('DEMO_JSON_COUNT: 期望 %d，实际 %d' % (DEMO_JSON_COUNT, len(demo_json)))

    codes = sorted({dataset[len(DEMO_PREFIX):].split('/', 1)[0] for dataset in datasets})
    stats = {
        'files': len(relative),
        'demo_datasets': len(datasets),
        'demo_json': len(demo_json),
        'companies': len(codes),
    }
    return problems, stats


def inspect_sdist(path):
    with tarfile.open(path, 'r:*') as archive:
        members = [item.name for item in archive.getmembers() if item.isfile()]
    return check_members(members)


def build_sdist(root, outdir):
    """从临时源码副本构建 sdist，避免改动仓库与依赖仓库 data/。"""
    stage = outdir.parent / 'source'
    shutil.copytree(root, stage, ignore=STAGE_IGNORE)
    log = io.StringIO()
    previous = Path.cwd()
    try:
        os.chdir(stage)
        try:
            from setuptools import build_meta
        except ImportError:
            install = subprocess.run(
                [sys.executable, '-m', 'pip', 'install', '--quiet',
                 '--disable-pip-version-check', 'setuptools>=68'],
                cwd=str(stage), env=clean_env(), text=True, capture_output=True,
            )
            if install.returncode != 0:
                output = ((install.stdout or '') + '\n' + (install.stderr or '')).strip()
                raise RuntimeError('缺少 setuptools 构建后端，自动安装失败\n%s' % output[-3000:])
            import importlib
            importlib.invalidate_caches()
            from setuptools import build_meta
        with redirect_stdout(log):
            filename = build_meta.build_sdist(str(outdir))
    except Exception as exc:
        raise RuntimeError('sdist 构建失败: %s\n%s' % (exc, log.getvalue()[-3000:])) from exc
    finally:
        os.chdir(previous)
    sdist = outdir / filename
    if not sdist.is_file():
        raise RuntimeError('构建结束但未找到 sdist: %s\n%s' % (sdist, log.getvalue()[-3000:]))
    return sdist


def main():
    started = time.time()
    with tempfile.TemporaryDirectory(prefix='fin-evidence-sdist-') as td:
        tmp = Path(td)
        outdir = tmp / 'dist'
        outdir.mkdir()

        print('[1/5] build sdist ... ', end='', flush=True)
        try:
            sdist = build_sdist(ROOT, outdir)
        except Exception as exc:
            print('FAIL %s' % exc)
            return 1
        print('PASS (%s, %.1f KB)' % (sdist.name, sdist.stat().st_size / 1024))

        print('[2/5] inspect sdist members ... ', end='', flush=True)
        try:
            problems, stats = inspect_sdist(sdist)
        except Exception as exc:
            print('FAIL 无法读取 sdist: %s' % exc)
            return 1
        if problems:
            print('FAIL')
            for problem in problems:
                print('  - %s' % problem)
            return 1
        print('PASS (%d JSON / %d 数据集 / %d 公司 / %d 文件)' % (
            stats['demo_json'], stats['demo_datasets'], stats['companies'], stats['files']))

        venv = tmp / 'venv'
        print('[3/5] create isolated venv ... ', end='', flush=True)
        run('create venv', [sys.executable, '-m', 'venv', str(venv)], tmp)
        print('PASS')

        pip = venv / 'bin' / 'pip'
        python = venv / 'bin' / 'python'
        fin_evidence = venv / 'bin' / 'fin-evidence'

        print('[4/5] install sdist + pip check ... ', end='', flush=True)
        run('install sdist', [str(pip), 'install', '--quiet', '--disable-pip-version-check',
                              str(sdist)], tmp)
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
