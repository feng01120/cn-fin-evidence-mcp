# -*- coding: utf-8 -*-
"""文档一致性检查：README 中的 JSON、相对链接与可执行命令。

默认只做静态检查，适合放进 CI 的快速 job 或 AUTO-DEV gate：
1. README.md / README.en.md 的所有 ```json 代码块能被 json.loads 解析；
2. 仓库内 Markdown 的相对链接和图片路径都能落到真实文件；
3. bash 代码块中的脚本路径存在，没有明显的占位符或未知命令。

加 --execute 后，把仓库复制到临时目录，用独立的 `.venv` 按 README 的
安装命令重新安装依赖，并逐块执行 README 中的 bash 命令。这样不会污染
工作区，也不会依赖当前 shell 已经安装的包。Docker 命令默认只做静态
检查；传 --require-docker 时要求本机有 Docker 并实际 build/run。
"""
import argparse
import json
import os
import re
import shlex
import shutil
import subprocess
import sys
import tempfile
import time
import urllib.parse
from dataclasses import dataclass
from pathlib import Path
from typing import List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[1]
README_NAMES = ('README.md', 'README.en.md')
EXEC_LANGS = {'bash', 'sh', 'shell'}
JSON_LANGS = {'json'}
SKIP_DIRS = {'.git', 'build', 'dist', '.venv', '__pycache__', '.pytest_cache', 'node_modules', 'data'}
SOURCE_COMMANDS = {'.', 'source'}
KNOWN_COMMANDS = {
    'python', 'python3', 'pip', 'pip3', 'fin-evidence', 'docker',
    'bash', 'sh', 'cd', 'set', 'export',
}
INIT_REQUEST = json.dumps({
    'jsonrpc': '2.0',
    'id': 1,
    'method': 'initialize',
    'params': {
        'protocolVersion': '2024-11-05',
        'capabilities': {},
        'clientInfo': {'name': 'docs-check', 'version': '0.0.1'},
    },
}, ensure_ascii=False) + '\n'


@dataclass(frozen=True)
class Block:
    path: Path
    index: int
    line: int
    lang: str
    body: str


@dataclass(frozen=True)
class Command:
    path: Path
    line: int
    text: str
    tokens: Tuple[str, ...]


def read_text(path: Path) -> str:
    return path.read_text(encoding='utf-8')


def parse_blocks(path: Path) -> List[Block]:
    """按行解析 Markdown 代码块，保留起始行号。"""
    lines = read_text(path).splitlines()
    blocks: List[Block] = []
    start_line = 0
    lang = ''
    body: List[str] = []
    for line_no, line in enumerate(lines, 1):
        if not body and not lang and line.startswith('```'):
            info = line[3:].strip().lower()
            lang = info.split()[0] if info else ''
            start_line = line_no
            body = []
            continue
        if lang and line.strip() == '```':
            blocks.append(Block(path=path, index=len(blocks) + 1,
                                line=start_line, lang=lang, body='\n'.join(body)))
            lang = ''
            start_line = 0
            body = []
            continue
        if lang:
            body.append(line)
    if lang:
        raise ValueError('%s:%d 代码块没有闭合' % (path, start_line))
    return blocks


def relative_link_failures(path: Path, root: Optional[Path] = None) -> List[str]:
    """检查 Markdown 中的相对链接与图片，不检查 http(s)/mailto/#锚点。"""
    root = (root or path.parent).resolve()
    text = read_text(path)
    failures: List[str] = []
    pattern = re.compile(r'!?\[[^\]]*\]\(([^)\n]+)\)')
    for match in pattern.finditer(text):
        raw = match.group(1).strip()
        line = text.count('\n', 0, match.start()) + 1
        if raw.startswith('<') and raw.endswith('>'):
            raw = raw[1:-1]
        target = re.split(r'\s+', raw, maxsplit=1)[0]
        if not target or target.startswith('#'):
            continue
        if target.startswith(('//', 'http://', 'https://', 'mailto:', 'data:')):
            continue
        if re.match(r'^[A-Za-z][A-Za-z0-9+.-]*:', target):
            continue
        target = target.split('#', 1)[0]
        if not target:
            continue
        target = urllib.parse.unquote(target)
        resolved = (path.parent / target).resolve()
        try:
            resolved.relative_to(root)
        except ValueError:
            failures.append('%s:%d 链接指向仓库外: %s' % (path.name, line, raw))
            continue
        if not resolved.exists():
            failures.append('%s:%d 链接不存在: %s' % (path.name, line, raw))
    return failures


def markdown_files() -> List[Path]:
    files = []
    for dirpath, dirnames, filenames in os.walk(ROOT):
        dirnames[:] = [name for name in dirnames if name not in SKIP_DIRS]
        for name in filenames:
            if name.endswith('.md'):
                files.append(Path(dirpath) / name)
    return sorted(files)


def json_block_errors(blocks: Sequence[Block]) -> List[str]:
    errors: List[str] = []
    for block in blocks:
        if block.lang not in JSON_LANGS:
            continue
        try:
            json.loads(block.body)
        except json.JSONDecodeError as exc:
            errors.append('%s:%d JSON 解析失败: %s' % (block.path.name, block.line + 1 + exc.lineno, exc.msg))
    return errors


def bash_commands(blocks: Sequence[Block]) -> Tuple[List[Command], List[str]]:
    """提取 bash 块中的可执行行，去掉注释与空行。"""
    commands: List[Command] = []
    errors: List[str] = []
    for block in blocks:
        if block.lang not in EXEC_LANGS:
            continue
        for offset, line in enumerate(block.body.splitlines(), 1):
            stripped = line.strip()
            if not stripped or stripped.startswith('#'):
                continue
            try:
                tokens = tuple(shlex.split(line, comments=True, posix=True))
            except ValueError as exc:
                errors.append('%s:%d shell 引号不匹配: %s' % (block.path.name, block.line + offset, exc))
                continue
            if not tokens:
                continue
            commands.append(Command(path=block.path, line=block.line + offset,
                                    text=stripped, tokens=tokens))
    return commands, errors


def command_errors(commands: Sequence[Command], root: Optional[Path] = None) -> List[str]:
    """检查命令的脚本路径、占位符和可识别的非法命令。"""
    root = (root or ROOT).resolve()
    errors: List[str] = []
    for command in commands:
        tokens = list(command.tokens)
        while tokens and '=' in tokens[0] and not tokens[0].startswith('-'):
            tokens.pop(0)
        if not tokens:
            continue
        head = tokens[0]
        if head in SOURCE_COMMANDS:
            if len(tokens) < 2:
                errors.append('%s:%d source 命令缺少目标' % (command.path.name, command.line))
            continue
        if head not in KNOWN_COMMANDS:
            errors.append('%s:%d 未知可执行命令: %s' % (command.path.name, command.line, head))
            continue
        if '<' in command.text or '>' in command.text:
            errors.append('%s:%d 命令含尖括号占位符: %s' % (command.path.name, command.line, command.text))
        if head in ('python', 'python3'):
            if len(tokens) < 2:
                errors.append('%s:%d python 命令缺少参数' % (command.path.name, command.line))
                continue
            if tokens[1] in ('-m', '-c', '-'):
                continue
            script = Path(tokens[1])
            if not script.is_absolute():
                script = root / script
            if not script.exists():
                errors.append('%s:%d 脚本不存在: %s' % (command.path.name, command.line, tokens[1]))
        if head == 'docker':
            if len(tokens) < 2 or tokens[1] not in ('build', 'run'):
                errors.append('%s:%d 只支持文档中的 docker build/run' % (command.path.name, command.line))
    return errors


def _ignore(directory: str, names: Sequence[str]) -> List[str]:
    ignored = []
    for name in names:
        if name in {'.git', 'build', 'dist', '.venv', '__pycache__', '.pytest_cache'}:
            ignored.append(name)
        elif name.endswith('.egg-info'):
            ignored.append(name)
    return ignored


def _venv_bin(venv: Path) -> Path:
    return venv / ('Scripts' if os.name == 'nt' else 'bin')


def _run_block(work: Path, block: Block, env: dict, timeout: int, docker: bool,
               require_docker: bool, allow_missing_docker: bool) -> Tuple[bool, str]:
    if docker and not require_docker and allow_missing_docker and shutil.which('docker') is None:
        return True, 'SKIP (本机无 Docker，Docker 命令留给 CI)'
    command = ['bash', '-c', 'set -e\n' + block.body]
    input_text = INIT_REQUEST if docker else None
    proc = subprocess.run(
        command,
        cwd=str(work),
        env=env,
        text=True,
        input=input_text,
        capture_output=True,
        timeout=timeout,
    )
    output = ((proc.stdout or '') + '\n' + (proc.stderr or '')).strip()
    if proc.returncode != 0:
        return False, 'exit=%d\n%s' % (proc.returncode, output[-3000:])
    if docker:
        combined = (proc.stdout or '') + (proc.stderr or '')
        if '"result"' not in combined and '"error"' not in combined:
            return False, 'Docker 容器没有返回 MCP 响应\n%s' % combined[-2000:]
    return True, output[-3000:]


def execute_documented_commands(blocks: Sequence[Block], timeout: int = 300,
                                require_docker: bool = False,
                                allow_missing_docker: bool = True) -> Tuple[int, int, List[str]]:
    """在临时仓库副本 + 独立 venv 中执行 README 的命令块。

    返回 (passed, skipped, errors)。只复制仓库，不写入工作区。
    """
    errors: List[str] = []
    docker_available = shutil.which('docker') is not None
    with tempfile.TemporaryDirectory(prefix='fin-evidence-docs-') as td:
        temp = Path(td)
        work = temp / 'repo'
        shutil.copytree(ROOT, work, ignore=_ignore)
        home = temp / 'home'
        home.mkdir()
        env = os.environ.copy()
        for key in ('FIN_EVIDENCE_DATA', 'PYTHONPATH', 'VIRTUAL_ENV'):
            env.pop(key, None)
        env['HOME'] = str(home)
        env['PIP_NO_INPUT'] = '1'
        env['PIP_DISABLE_PIP_VERSION_CHECK'] = '1'
        env['PATH'] = os.environ.get('PATH', '')

        # 按文档顺序执行；相同命令块只执行一次，避免重复构建 wheel。
        seen = set()
        passed = 0
        skipped = 0
        for block in blocks:
            if block.lang not in EXEC_LANGS:
                continue
            key = (block.lang, re.sub(r'\s+', ' ', block.body.strip()))
            if key in seen:
                continue
            seen.add(key)
            commands_in_block, _ = bash_commands([block])
            is_docker = any(
                command.tokens and command.tokens[0] == 'docker'
                for command in commands_in_block
            )
            ok, detail = _run_block(work, block, env, timeout, is_docker, require_docker,
                                   allow_missing_docker)
            label = '%s:%d %s' % (block.path.name, block.line, block.lang)
            if ok and detail.startswith('SKIP'):
                skipped += 1
                print('SKIP %s: %s' % (label, detail))
                continue
            if not ok:
                errors.append('%s 执行失败\n%s' % (label, detail))
                print('FAIL %s' % label)
                print(detail)
                continue
            passed += 1
            print('PASS %s' % label)
            # README 第一块创建并激活 .venv；后续块沿用同一个环境。
            venv = work / '.venv'
            if venv.is_dir():
                bin_dir = _venv_bin(venv)
                if bin_dir.is_dir():
                    env['PATH'] = str(bin_dir) + os.pathsep + os.environ.get('PATH', '')
                    env['VIRTUAL_ENV'] = str(venv)

        if docker_available is False and require_docker:
            errors.append('要求 --require-docker，但本机没有 docker 命令')
    return passed, skipped, errors


def main() -> int:
    parser = argparse.ArgumentParser(description='检查 README 的 JSON、链接与命令一致性')
    parser.add_argument('--execute', action='store_true',
                        help='在临时仓库副本和独立 venv 中执行 README 的 bash 命令')
    parser.add_argument('--require-docker', action='store_true',
                        help='要求实际执行 Docker build/run（CI 使用）')
    parser.add_argument('--timeout', type=int, default=300, help='单个命令块超时秒数')
    args = parser.parse_args()

    started = time.time()
    docs = [ROOT / name for name in README_NAMES]
    missing_docs = [str(path) for path in docs if not path.is_file()]
    if missing_docs:
        print('FAIL 缺少文档: %s' % ', '.join(missing_docs))
        return 1

    all_blocks: List[Block] = []
    parse_errors: List[str] = []
    for path in docs:
        try:
            all_blocks.extend(parse_blocks(path))
        except ValueError as exc:
            parse_errors.append(str(exc))
    if parse_errors:
        print('FAIL 代码块解析')
        for error in parse_errors:
            print('  ' + error)
        return 1
    print('PASS 代码块解析: %d 个块 / %d 个 README' % (len(all_blocks), len(docs)))

    json_errors = json_block_errors(all_blocks)
    if json_errors:
        print('FAIL JSON 示例')
        for error in json_errors:
            print('  ' + error)
        return 1
    print('PASS JSON 示例: %d 个块可被 json.loads 解析' %
          sum(1 for block in all_blocks if block.lang in JSON_LANGS))

    link_errors = []
    for path in markdown_files():
        link_errors.extend(relative_link_failures(path, ROOT))
    if link_errors:
        print('FAIL 相对链接')
        for error in link_errors:
            print('  ' + error)
        return 1
    print('PASS 相对链接: %d 个 Markdown 文件无失效路径' % len(markdown_files()))

    commands, command_parse_errors = bash_commands(all_blocks)
    if command_parse_errors:
        print('FAIL shell 命令解析')
        for error in command_parse_errors:
            print('  ' + error)
        return 1
    errors = command_errors(commands, ROOT)
    if errors:
        print('FAIL 命令静态检查')
        for error in errors:
            print('  ' + error)
        return 1
    print('PASS 命令静态检查: %d 条命令，脚本路径与占位符检查通过' % len(commands))

    if args.execute:
        passed, skipped, exec_errors = execute_documented_commands(
            all_blocks, timeout=args.timeout, require_docker=args.require_docker)
        if exec_errors:
            print('FAIL 干净环境执行: passed=%d skipped=%d' % (passed, skipped))
            for error in exec_errors:
                print('  ' + error)
            return 1
        print('PASS 干净环境执行: %d 个命令块通过，%d 个 Docker 块跳过' % (passed, skipped))

    print('ALL PASS in %.1fs' % (time.time() - started))
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
