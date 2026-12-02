#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""检查 AUTO-DEV project.json 的 required 与 verify_all.py 的 STEPS 是否一致。

比较三件事：步骤名称、顺序、数量。检查器只读取 JSON 与 Python AST，
不会执行 STEPS 中的任何测试、审计或构建命令。独立仓库没有 AUTO-DEV
project.json 时返回 SKIP，方便 `python3 scripts/verify_all.py` 在公开仓库中运行。
"""
import argparse
import ast
import json
import os
from pathlib import Path
from typing import List, Optional, Tuple

ROOT = Path(__file__).resolve().parents[1]
DEFAULT_VERIFY_ALL = ROOT / 'scripts' / 'verify_all.py'
PROJECT_GLOB = 'auto-dev/projects/*/project.json'


def read_json(path: Path) -> Tuple[Optional[dict], List[str]]:
    """读取 JSON 对象，文件缺失或格式错误时返回问题列表。"""
    if not path.is_file():
        return None, ['PROJECT_JSON_MISSING: %s' % path]
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, json.JSONDecodeError) as exc:
        return None, ['PROJECT_JSON_INVALID: %s' % exc]
    if not isinstance(value, dict):
        return None, ['PROJECT_JSON_INVALID: 顶层必须是对象']
    return value, []


def load_required(path: Path) -> Tuple[Optional[List[str]], List[str]]:
    """读取 required 清单，拒绝缺失、非字符串、空字符串和重复项。"""
    data, problems = read_json(path)
    if problems:
        return None, problems
    required = data.get('required')
    if not isinstance(required, list):
        return None, ['REQUIRED_INVALID: required 必须是数组']
    names: List[str] = []
    for index, name in enumerate(required, 1):
        if not isinstance(name, str) or not name.strip():
            problems.append('REQUIRED_INVALID: 第 %d 项不是非空字符串' % index)
            continue
        names.append(name)
    duplicates = sorted({name for name in names if names.count(name) > 1})
    for name in duplicates:
        problems.append('REQUIRED_DUPLICATE: %s' % name)
    return (names if not problems else None), problems


def parse_steps(path: Path) -> Tuple[Optional[List[str]], List[str]]:
    """从 verify_all.py 的 AST 提取 STEPS 名称，不执行模块代码。"""
    if not path.is_file():
        return None, ['VERIFY_ALL_MISSING: %s' % path]
    try:
        source = path.read_text(encoding='utf-8')
        tree = ast.parse(source, filename=str(path))
    except (OSError, SyntaxError) as exc:
        return None, ['VERIFY_ALL_INVALID: %s' % exc]

    assignments = [
        node for node in tree.body
        if isinstance(node, ast.Assign)
        and any(isinstance(target, ast.Name) and target.id == 'STEPS'
                for target in node.targets)
    ]
    if not assignments:
        return None, ['STEPS_MISSING: 未找到模块级 STEPS 赋值']
    if len(assignments) > 1:
        return None, ['STEPS_DUPLICATE_ASSIGNMENT: STEPS 被赋值 %d 次' % len(assignments)]

    value = assignments[0].value
    if not isinstance(value, (ast.List, ast.Tuple)):
        return None, ['STEPS_INVALID: STEPS 必须是列表或元组']
    if not value.elts:
        return None, ['STEPS_INVALID: STEPS 不能为空']

    names: List[str] = []
    problems: List[str] = []
    for index, element in enumerate(value.elts, 1):
        if not isinstance(element, (ast.List, ast.Tuple)) or not element.elts:
            problems.append('STEPS_INVALID: 第 %d 项不是非空元组' % index)
            continue
        name_node = element.elts[0]
        if not (isinstance(name_node, ast.Constant) and isinstance(name_node.value, str)
                and name_node.value.strip()):
            problems.append('STEPS_INVALID: 第 %d 项名称不是非空字符串' % index)
            continue
        names.append(name_node.value)
    duplicates = sorted({name for name in names if names.count(name) > 1})
    for name in duplicates:
        problems.append('STEPS_DUPLICATE: %s' % name)
    return (names if not problems else None), problems


def compare(required: List[str], steps: List[str]) -> dict:
    """返回名称、顺序、数量的逐项比较结果。"""
    missing_from_required = [name for name in steps if name not in required]
    extra_in_required = [name for name in required if name not in steps]
    order_mismatch = [
        {'index': index, 'required': required_name, 'steps': steps_name}
        for index, (required_name, steps_name) in enumerate(zip(required, steps), 1)
        if required_name != steps_name
    ]
    return {
        'status': 'pass' if required == steps else 'fail',
        'required_count': len(required),
        'steps_count': len(steps),
        'missing_from_required': missing_from_required,
        'extra_in_required': extra_in_required,
        'order_mismatch': order_mismatch,
    }


def _resolve(path_text: str) -> Path:
    path = Path(path_text).expanduser()
    if not path.is_absolute():
        path = ROOT / path
    return path.resolve()


def discover_project_json(repo_root: Path = ROOT) -> Tuple[Optional[Path], List[str]]:
    """在本仓库同级的 AUTO-DEV 状态目录中查找 project.json。

    只有 project.json 的 repo 字段解析后等于当前仓库时才视为候选；
    多个候选说明状态不唯一，返回错误而不是猜测。
    """
    root = repo_root.resolve()
    candidates: List[Path] = []
    for path in sorted(root.parent.glob(PROJECT_GLOB)):
        data, problems = read_json(path)
        if problems:
            continue
        repo = data.get('repo')
        if not isinstance(repo, str) or not repo.strip():
            continue
        try:
            if Path(repo).expanduser().resolve() == root:
                candidates.append(path)
        except OSError:
            continue
    if len(candidates) == 1:
        return candidates[0], []
    if len(candidates) > 1:
        return None, ['PROJECT_JSON_AMBIGUOUS: 找到多个匹配本仓库的 project.json: %s'
                      % ', '.join(str(path) for path in candidates)]
    return None, []


def main(argv=None) -> int:
    parser = argparse.ArgumentParser(description='比较 project.json required 与 verify_all.py STEPS')
    parser.add_argument('--project-json', default=os.environ.get('AUTO_DEV_PROJECT_JSON'),
                        help='AUTO-DEV project.json 路径；独立仓库可省略')
    parser.add_argument('--verify-all', default=str(DEFAULT_VERIFY_ALL),
                        help='verify_all.py 路径')
    args = parser.parse_args(argv)

    project_path: Optional[Path]
    if args.project_json:
        project_path = _resolve(args.project_json)
        if not project_path.is_file():
            print('FAIL project.json 不存在: %s' % project_path)
            return 1
        discovery_problems: List[str] = []
    else:
        project_path, discovery_problems = discover_project_json()
        if discovery_problems:
            print('FAIL 无法确定 project.json')
            for problem in discovery_problems:
                print('  ' + problem)
            return 1
        if project_path is None:
            print('SKIP 未发现与本仓库匹配的 AUTO-DEV project.json，跳过门禁清单比较')
            return 0

    verify_all_path = _resolve(args.verify_all)
    required, required_problems = load_required(project_path)
    steps, steps_problems = parse_steps(verify_all_path)
    problems = required_problems + steps_problems
    if problems:
        print('FAIL 无法读取门禁清单')
        for problem in problems:
            print('  ' + problem)
        return 1
    assert project_path is not None and required is not None and steps is not None
    result = compare(required, steps)
    if result['status'] == 'pass':
        print('PASS 门禁命令清单: required %d 项与 STEPS %d 项名称、顺序、数量完全一致'
              % (result['required_count'], result['steps_count']))
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0

    print('FAIL 门禁命令清单: required %d 项 / STEPS %d 项'
          % (result['required_count'], result['steps_count']))
    for name in result['missing_from_required']:
        print('  MISSING_FROM_REQUIRED: %s（verify_all 有但 project.json required 没有）' % name)
    for name in result['extra_in_required']:
        print('  EXTRA_IN_REQUIRED: %s（project.json required 有但 verify_all 没有）' % name)
    for item in result['order_mismatch']:
        print('  ORDER_MISMATCH: 第 %d 项 required=%s / STEPS=%s'
              % (item['index'], item['required'], item['steps']))
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 1


if __name__ == '__main__':
    raise SystemExit(main())
