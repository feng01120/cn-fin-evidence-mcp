# -*- coding: utf-8 -*-
"""GitHub Issue 与 Pull Request 模板守卫。

只做静态检查，不访问网络、不修改模板：
1. 三个 Issue 模板与 PR 模板必须存在；
2. Issue 表单必须有 name/description/title/labels/body，标签符合约定；
3. 必填字段必须存在且 validations.required=true，复现命令必须 render=shell；
4. 模板必须明确禁止密钥、个人信息与完整 PDF，并不得自带疑似密钥；
5. config.yml 必须关闭空白 Issue，并保留安装/安全两条仓库内联系入口；
6. PR 模板必须包含变更类型、说明、验收、安全检查与关联 Issue。

用法：
    python3 scripts/check_templates.py
    python3 scripts/check_templates.py --root /tmp/repo
"""
import argparse
import json
import re
from pathlib import Path
from typing import Dict, List, Optional, Sequence, Tuple

ROOT = Path(__file__).resolve().parents[1]
ISSUE_DIR = Path('.github') / 'ISSUE_TEMPLATE'
PR_TEMPLATE = Path('.github') / 'PULL_REQUEST_TEMPLATE.md'
SENSITIVE_TERMS = ('密钥', '个人信息', '完整 PDF')
ALLOWED_FIELD_TYPES = {'input', 'textarea', 'dropdown', 'checkboxes', 'markdown'}
SECRET_PATTERNS = (
    ('aws_access_key', re.compile(r'AKIA[0-9A-Z]{16}')),
    ('private_key', re.compile(r'-----BEGIN [A-Z ]*PRIVATE KEY-----')),
    ('github_token', re.compile(r'(?:gh[pousr]_[A-Za-z0-9]{20,}|github_pat_[A-Za-z0-9_]{20,})')),
    ('api_key', re.compile(r'sk-[A-Za-z0-9]{24,}')),
)
CONTACT_LINK_NAMES = ('安装与客户端配置', '证据口径与安全边界')
REPO_URL_PREFIX = 'https://github.com/feng01120/cn-fin-evidence-mcp'
FORM_SPECS: Dict[str, dict] = {
    'evidence-dispute.yml': {
        'labels': ('bug',),
        'required': (
            'tool_name', 'dispute_type', 'dataset_code', 'period',
            'evidence_locator', 'actual_behavior', 'reproduction_command', 'safety',
        ),
        'label_terms': {
            'tool_name': ('工具名',),
            'dataset_code': ('数据集代码',),
            'period': ('期间',),
            'evidence_locator': ('页码', 'evidence_id'),
            'reproduction_command': ('复现命令',),
        },
        'shell_fields': ('reproduction_command',),
    },
    'installation.yml': {
        'labels': ('question',),
        'required': (
            'client', 'client_version', 'tool_name', 'environment',
            'install_command', 'error_output', 'reproduction_command', 'safety',
        ),
        'label_terms': {
            'client': ('MCP 客户端',),
            'tool_name': ('工具名',),
            'environment': ('运行环境',),
            'reproduction_command': ('复现命令',),
        },
        'shell_fields': ('install_command', 'reproduction_command'),
    },
}
PR_HEADINGS = ('## 变更类型', '## 变更说明', '## 验收', '## 安全检查', '## 关联 Issue')
PR_COMMANDS = (
    'python3 -m unittest discover -s tests -v',
    'python3 scripts/check_docs.py',
    'python3 scripts/verify_all.py',
)


def read_text(path: Path) -> str:
    return path.read_text(encoding='utf-8')


def display_path(path: Path, root: Path) -> str:
    try:
        return str(path.relative_to(root))
    except ValueError:
        return str(path)


def top_level_keys(text: str) -> List[str]:
    keys: List[str] = []
    for line in text.splitlines():
        match = re.match(r'^([A-Za-z_][A-Za-z0-9_-]*):(?:\s|$)', line)
        if match:
            keys.append(match.group(1))
    return keys


def parse_labels(text: str) -> List[str]:
    match = re.search(r'^labels:\s*(.*)$', text, re.MULTILINE)
    if not match:
        return []
    raw = match.group(1).strip()
    if raw.startswith('['):
        try:
            values = json.loads(raw)
        except json.JSONDecodeError:
            values = [item.strip().strip('"\'') for item in raw[1:-1].split(',')]
        return [str(value).strip() for value in values if str(value).strip()]
    values = []
    in_labels = False
    for line in text.splitlines():
        if line.startswith('labels:'):
            in_labels = True
            continue
        if in_labels:
            if line and not line.startswith((' ', '\t')):
                break
            item = re.match(r'^\s+-\s+(.+?)\s*$', line)
            if item:
                values.append(item.group(1).strip().strip('"\''))
    return values


def body_fields(text: str) -> List[dict]:
    match = re.search(r'^body:\s*$', text, re.MULTILINE)
    if not match:
        return []
    body = text[match.end():]
    chunks = re.split(r'(?m)^(?=  - type:\s*[a-z_]+\s*$)', body)
    fields: List[dict] = []
    for chunk in chunks:
        type_match = re.match(r'^  - type:\s*([a-z_]+)', chunk)
        if not type_match:
            continue
        field_type = type_match.group(1)
        id_match = re.search(r'^    id:\s*([a-z0-9_]+)\s*$', chunk, re.MULTILINE)
        label_match = re.search(r'^      label:\s*(.+?)\s*$', chunk, re.MULTILINE)
        required_match = re.search(r'^\s{4,}required:\s*true\s*$', chunk, re.MULTILINE)
        shell_match = re.search(r'^      render:\s*shell\s*$', chunk, re.MULTILINE)
        fields.append({
            'type': field_type,
            'id': id_match.group(1) if id_match else None,
            'label': label_match.group(1).strip().strip('"\'') if label_match else '',
            'required': bool(required_match),
            'render_shell': bool(shell_match),
            'text': chunk,
        })
    return fields


def secret_errors(text: str, where: str) -> List[str]:
    errors = []
    for name, pattern in SECRET_PATTERNS:
        if pattern.search(text):
            errors.append('%s: SECRET_PATTERN: %s' % (where, name))
    return errors


def check_form(path: Path, root: Path, spec: dict) -> List[str]:
    where = display_path(path, root)
    if not path.is_file():
        return ['%s: FILE_MISSING' % where]
    text = read_text(path)
    if not text.strip():
        return ['%s: FILE_EMPTY' % where]

    errors: List[str] = []
    keys = top_level_keys(text)
    for required_key in ('name', 'description', 'title', 'labels', 'body'):
        if required_key not in keys:
            errors.append('%s: TOP_LEVEL_MISSING: %s' % (where, required_key))
    if not re.search(r'^body:\s*$', text, re.MULTILINE):
        errors.append('%s: BODY_MISSING' % where)

    labels = parse_labels(text)
    for label in spec['labels']:
        if label not in labels:
            errors.append('%s: LABEL_MISSING: %s' % (where, label))

    fields = body_fields(text)
    if not fields:
        errors.append('%s: FIELDS_EMPTY' % where)
    ids: List[str] = []
    for field in fields:
        if field['type'] not in ALLOWED_FIELD_TYPES:
            errors.append('%s: FIELD_TYPE_INVALID: %s' % (where, field['type']))
        if field['type'] == 'markdown':
            continue
        if not field['id']:
            errors.append('%s: FIELD_ID_MISSING: %s' % (where, field['type']))
            continue
        ids.append(field['id'])
        if ids.count(field['id']) > 1:
            errors.append('%s: FIELD_ID_DUPLICATE: %s' % (where, field['id']))

    fields_by_id = {field['id']: field for field in fields if field['id']}
    for field_id in spec['required']:
        field = fields_by_id.get(field_id)
        if field is None:
            errors.append('%s: FIELD_MISSING: %s' % (where, field_id))
            continue
        if not field['required']:
            errors.append('%s: FIELD_NOT_REQUIRED: %s' % (where, field_id))

    for field_id, terms in spec['label_terms'].items():
        field = fields_by_id.get(field_id)
        if field is None:
            continue
        for term in terms:
            if term not in field['label']:
                errors.append('%s: FIELD_LABEL_DRIFT: %s 缺少“%s”' % (where, field_id, term))

    for field_id in spec['shell_fields']:
        field = fields_by_id.get(field_id)
        if field is not None and not field['render_shell']:
            errors.append('%s: FIELD_RENDER_SHELL: %s' % (where, field_id))

    for term in SENSITIVE_TERMS:
        if term not in text:
            errors.append('%s: SENSITIVE_WARNING_MISSING: %s' % (where, term))
    errors.extend(secret_errors(text, where))
    return errors


def parse_contact_links(text: str) -> List[dict]:
    match = re.search(r'^contact_links:\s*$', text, re.MULTILINE)
    if not match:
        return []
    links: List[dict] = []
    blocks = re.split(r'(?m)^(?=  - name:)', text[match.end():])
    for block in blocks:
        name_match = re.search(r'^  - name:\s*(.+?)\s*$', block, re.MULTILINE)
        url_match = re.search(r'^    url:\s*(\S+)\s*$', block, re.MULTILINE)
        if not name_match or not url_match:
            continue
        links.append({
            'name': name_match.group(1).strip().strip('"\''),
            'url': url_match.group(1).strip().strip('"\''),
        })
    return links


def check_config(path: Path, root: Path) -> List[str]:
    where = display_path(path, root)
    if not path.is_file():
        return ['%s: FILE_MISSING' % where]
    text = read_text(path)
    errors: List[str] = []
    if not re.search(r'^blank_issues_enabled:\s*false\s*$', text, re.MULTILINE):
        errors.append('%s: BLANK_ISSUES_NOT_DISABLED' % where)
    links = parse_contact_links(text)
    if len(links) < len(CONTACT_LINK_NAMES):
        errors.append('%s: CONTACT_LINKS_MISSING: 期望 %d 条，实际 %d 条'
                      % (where, len(CONTACT_LINK_NAMES), len(links)))
    for expected_name in CONTACT_LINK_NAMES:
        if not any(expected_name in link['name'] for link in links):
            errors.append('%s: CONTACT_NAME_MISSING: %s' % (where, expected_name))
    for link in links:
        if not link['url'].startswith(REPO_URL_PREFIX):
            errors.append('%s: CONTACT_URL_INVALID: %s' % (where, link['name']))
    errors.extend(secret_errors(text, where))
    return errors


def check_pr(path: Path, root: Path) -> List[str]:
    where = display_path(path, root)
    if not path.is_file():
        return ['%s: FILE_MISSING' % where]
    text = read_text(path)
    if not text.strip():
        return ['%s: FILE_EMPTY' % where]
    errors: List[str] = []
    for heading in PR_HEADINGS:
        if heading not in text:
            errors.append('%s: PR_HEADING_MISSING: %s' % (where, heading))
    for command in PR_COMMANDS:
        if command not in text:
            errors.append('%s: PR_COMMAND_MISSING: %s' % (where, command))
    if len(re.findall(r'^\s*-\s+\[[ xX]\]', text, re.MULTILINE)) < 4:
        errors.append('%s: PR_CHECKLIST_TOO_SHORT' % where)
    for term in SENSITIVE_TERMS:
        if term not in text:
            errors.append('%s: SENSITIVE_WARNING_MISSING: %s' % (where, term))
    errors.extend(secret_errors(text, where))
    return errors


def check_repository(root: Optional[Path] = None) -> List[str]:
    root = Path(root or ROOT).resolve()
    errors: List[str] = []
    for filename, spec in FORM_SPECS.items():
        errors.extend(check_form(root / ISSUE_DIR / filename, root, spec))
    errors.extend(check_config(root / ISSUE_DIR / 'config.yml', root))
    errors.extend(check_pr(root / PR_TEMPLATE, root))
    return errors


def main(argv: Optional[Sequence[str]] = None) -> int:
    parser = argparse.ArgumentParser(description='校验 GitHub Issue 与 PR 模板')
    parser.add_argument('--root', default=str(ROOT), help='仓库根目录，默认当前仓库')
    args = parser.parse_args(argv)
    errors = check_repository(Path(args.root))
    if errors:
        print('FAIL GitHub Issue/PR 模板')
        for error in errors:
            print('  ' + error)
        return 1
    print('PASS GitHub Issue/PR 模板: 3 个 Issue 模板 + 1 个 PR 模板')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
