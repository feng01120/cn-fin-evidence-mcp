# -*- coding: utf-8 -*-
"""文档一致性检查：README 中的 JSON、相对链接、可执行命令与工具表。

默认只做静态检查，适合放进 CI 的快速 job 或 AUTO-DEV gate：
1. README.md / README.en.md 的所有 ```json 代码块能被 json.loads 解析；
2. 仓库内 Markdown 的相对链接和图片路径都能落到真实文件；
3. bash 代码块中的脚本路径存在，没有明显的占位符或未知命令；
4. README.md / README.en.md 的工具表与 docs/tool_schema.json 的 8 个工具
   名称、顺序、数量一致，无缺失、多出或重复；
5. .github/ISSUE_TEMPLATE 与 PULL_REQUEST_TEMPLATE.md 由
   scripts/check_templates.py 校验，避免模板漂移或泄露敏感信息；
6. pyproject.toml 的运行时直接依赖与 THIRD_PARTY_LICENSES.md 表格由
   scripts/check_dependency_licenses.py 核对，缺失、多出或重复都失败。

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
TOOL_SCHEMA = ROOT / 'docs' / 'tool_schema.json'
TOOL_TABLE_SECTIONS = (('README.md', '工具'), ('README.en.md', 'Tools'))
TEMPLATE_CHECKER = ROOT / 'scripts' / 'check_templates.py'
DEPENDENCY_LICENSE_CHECKER = ROOT / 'scripts' / 'check_dependency_licenses.py'
EXPECTED_TOOL_COUNT = 8
TOOL_NAME_RE = re.compile(r'`([a-z][a-z0-9_]*)`')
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


def load_tool_schema_names(path: Optional[Path] = None) -> List[str]:
    """读取 schema 快照中的工具名，保持快照顺序。"""
    path = Path(path or TOOL_SCHEMA)
    try:
        document = json.loads(read_text(path))
    except FileNotFoundError:
        raise ValueError('TOOL_SCHEMA_MISSING: %s' % path)
    except json.JSONDecodeError as exc:
        raise ValueError('TOOL_SCHEMA_INVALID: %s' % exc)
    if not isinstance(document, dict):
        raise ValueError('TOOL_SCHEMA_ROOT: 顶层必须是对象')
    tools = document.get('tools')
    if not isinstance(tools, list):
        raise ValueError('TOOL_SCHEMA_TOOLS: tools 必须是数组')
    if len(tools) != EXPECTED_TOOL_COUNT:
        raise ValueError('TOOL_SCHEMA_COUNT: 期望 %d 个工具，实际 %d'
                         % (EXPECTED_TOOL_COUNT, len(tools)))
    names: List[str] = []
    for index, item in enumerate(tools, 1):
        if not isinstance(item, dict):
            raise ValueError('TOOL_SCHEMA_TOOL: 第 %d 项不是对象' % index)
        name = item.get('name')
        if not isinstance(name, str) or not name:
            raise ValueError('TOOL_SCHEMA_TOOL_NAME: 第 %d 项 name 为空' % index)
        names.append(name)
    if len(names) != len(set(names)):
        raise ValueError('TOOL_SCHEMA_DUPLICATE: 工具名重复')
    return names


def parse_tool_table(path: Path, section: str) -> List[str]:
    """解析 README 指定章节下的第一张 Markdown 工具表，返回工具名。"""
    path = Path(path)
    lines = read_text(path).splitlines()
    section_index = None
    target = ('## ' + section).lower()
    for index, line in enumerate(lines):
        if line.strip().lower() == target:
            section_index = index
            break
    if section_index is None:
        raise ValueError('TOOL_TABLE_SECTION_MISSING: %s 缺少 ## %s' % (path.name, section))
    header: Optional[List[str]] = None
    separator = False
    names: List[str] = []
    for line_number, line in enumerate(lines[section_index + 1:], section_index + 2):
        stripped = line.strip()
        if stripped.startswith('## '):
            break
        if not stripped.startswith('|'):
            if header is not None and separator and names:
                break
            continue
        cells = [cell.strip() for cell in stripped.strip('|').split('|')]
        if header is None:
            header = cells
            continue
        if not separator:
            if cells and all(re.fullmatch(r':?-{3,}:?', cell) for cell in cells):
                separator = True
                continue
            raise ValueError('TOOL_TABLE_SEPARATOR: %s:%d 表头后缺少分隔行'
                             % (path.name, line_number))
        if len(cells) != len(header):
            raise ValueError('TOOL_TABLE_ROW: %s:%d 列数与表头不一致'
                             % (path.name, line_number))
        match = TOOL_NAME_RE.fullmatch(cells[0])
        if not match:
            raise ValueError('TOOL_TABLE_ROW_NAME: %s:%d 首列不是 `工具名`: %s'
                             % (path.name, line_number, cells[0]))
        names.append(match.group(1))
    if header is None:
        raise ValueError('TOOL_TABLE_MISSING: %s 缺少 ## %s 下的工具表' % (path.name, section))
    if len(header) != 3 or header[0].lower() not in ('工具', 'tool'):
        raise ValueError('TOOL_TABLE_HEADER: %s 工具表必须为三列且首列为 工具/Tool' % path.name)
    if not separator:
        raise ValueError('TOOL_TABLE_SEPARATOR: %s 工具表缺少分隔行' % path.name)
    if not names:
        raise ValueError('TOOL_TABLE_EMPTY: %s 工具表没有数据行' % path.name)
    return names


def compare_tool_names(expected: Sequence[str], actual: Sequence[str], label: str) -> List[str]:
    """比较 schema 与 README 工具名，返回缺失、多出、重复和顺序差异。"""
    errors: List[str] = []
    actual_list = list(actual)
    duplicates = sorted({name for name in actual_list if actual_list.count(name) > 1})
    if duplicates:
        errors.append('TOOL_TABLE_DUPLICATE: %s 工具名重复: %s'
                      % (label, ', '.join(duplicates)))
    missing = [name for name in expected if name not in actual_list]
    if missing:
        errors.append('TOOL_TABLE_MISSING_TOOL: %s 缺少工具: %s'
                      % (label, ', '.join(missing)))
    extra = [name for name in actual_list if name not in expected]
    if extra:
        errors.append('TOOL_TABLE_EXTRA_TOOL: %s 多出工具: %s'
                      % (label, ', '.join(extra)))
    if not duplicates and not missing and not extra and actual_list != list(expected):
        for index, (want, got) in enumerate(zip(expected, actual_list), 1):
            if want != got:
                errors.append('TOOL_TABLE_ORDER: %s 第 %d 个工具应为 `%s`，实际 `%s`'
                              % (label, index, want, got))
                break
    return errors


def tool_table_errors(readmes: Optional[Sequence[Tuple[Path, str]]] = None,
                      schema_path: Optional[Path] = None) -> List[str]:
    """检查所有 README 工具表与 schema 快照是否名称、顺序、数量一致。"""
    try:
        expected = load_tool_schema_names(schema_path)
    except ValueError as exc:
        return [str(exc)]
    targets = readmes or [(ROOT / name, section) for name, section in TOOL_TABLE_SECTIONS]
    errors: List[str] = []
    for path, section in targets:
        path = Path(path)
        try:
            actual = parse_tool_table(path, section)
        except ValueError as exc:
            errors.append(str(exc))
            continue
        errors.extend(compare_tool_names(expected, actual, path.name))
    return errors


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

    tool_errors = tool_table_errors()
    if tool_errors:
        print('FAIL 工具表与 schema 快照')
        for error in tool_errors:
            print('  ' + error)
        return 1
    print('PASS 工具表与 schema 快照: %d 份 README 各 %d 个工具，名称与顺序一致'
          % (len(TOOL_TABLE_SECTIONS), EXPECTED_TOOL_COUNT))

    template_proc = subprocess.run(
        [sys.executable, str(TEMPLATE_CHECKER)],
        cwd=str(ROOT),
        text=True,
        capture_output=True,
    )
    if template_proc.returncode != 0:
        print('FAIL GitHub Issue/PR 模板')
        output = ((template_proc.stdout or '') + '\n' + (template_proc.stderr or '')).strip()
        print(output)
        return 1
    print('PASS GitHub Issue/PR 模板: scripts/check_templates.py 校验通过')

    license_proc = subprocess.run(
        [sys.executable, str(DEPENDENCY_LICENSE_CHECKER)],
        cwd=str(ROOT),
        text=True,
        capture_output=True,
    )
    if license_proc.returncode != 0:
        print('FAIL 依赖许可证覆盖')
        output = ((license_proc.stdout or '') + '\n' +
                  (license_proc.stderr or '')).strip()
        print(output)
        return 1
    print('PASS 依赖许可证覆盖: pyproject.toml 运行时直接依赖与 THIRD_PARTY_LICENSES.md 表格一致')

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
