# -*- coding: utf-8 -*-
"""MCP stdio 冒烟：initialize -> 异常协议边界 -> tools/list -> 8 个工具 -> 非法输入。

异常协议边界必须先走真实 stdio：
- 未知 method 必须返回 JSON-RPC error，进程不能崩溃；
- 畸形 JSON 行必须产生 error notification，且后续 tools/list 仍可响应；
- 非法 tool arguments 必须返回 isError=true 的明确失败标记。

正常调用仍从 `structuredContent` 解析四个区块，不能靠搜索返回文本里的字符串
判断工具是否可用。
"""
import argparse
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
EXPECTED_TOOLS = (
    'list_companies', 'get_statement', 'get_ratio', 'get_evidence',
    'verify_fact', 'get_source_comparison', 'get_quality_report',
    'get_chain_status',
)
BLOCKS = ('data', 'evidence', 'meta', 'quality')
TOOL_CALLS = (
    ('list_companies', {}),
    ('get_statement', {'stock_code': '601088', 'period': '2025', 'limit': 3}),
    ('get_ratio', {'stock_code': '600519', 'period': '2025', 'ratio': '毛利率'}),
    ('get_evidence', {'stock_code': '601088', 'period': '2025',
                      'metric': 'total_assets'}),
    ('verify_fact', {'stock_code': '601088', 'period': '2025',
                     'metric': 'total_assets', 'claimed_value': 903830}),
    ('get_source_comparison', {'stock_code': '601088', 'period': '2025',
                               'metric': 'total_assets'}),
    ('get_quality_report', {'stock_code': '601088', 'period': '2025'}),
)


class SmokeError(RuntimeError):
    def __init__(self, tool, message):
        super().__init__(message)
        self.tool = tool
        self.message = message

    def __str__(self):
        return '[%s] %s' % (self.tool, self.message)


def project_version():
    text = (ROOT / 'pyproject.toml').read_text(encoding='utf-8')
    project = text.split('[project]', 1)[1].split('\n[', 1)[0]
    match = re.search(r'^version\s*=\s*"([^"]+)"', project, flags=re.MULTILINE)
    if not match:
        raise RuntimeError('pyproject.toml 缺少 project.version')
    return match.group(1)


def send(proc, payload):
    proc.stdin.write(json.dumps(payload, ensure_ascii=False) + '\n')
    proc.stdin.flush()


def send_raw(proc, line):
    proc.stdin.write(line + '\n')
    proc.stdin.flush()


def parse_protocol_error(response, tool='protocol'):
    """识别 JSON-RPC error 或服务器 error notification。"""
    if not isinstance(response, dict):
        raise SmokeError(tool, 'stdout 出现非对象 JSON: %r' % response)
    error = response.get('error')
    if isinstance(error, dict) and isinstance(error.get('code'), int):
        return {
            'kind': 'jsonrpc_error',
            'code': error['code'],
            'message': str(error.get('message') or '')[:200],
        }
    if response.get('method') == 'notifications/message':
        params = response.get('params') or {}
        if (isinstance(params, dict) and params.get('level') == 'error'
                and isinstance(params.get('data'), str) and params['data']):
            return {
                'kind': 'error_notification',
                'message': params['data'][:200],
            }
    raise SmokeError(tool, '未返回 JSON-RPC error 或 error notification: %s'
                     % json.dumps(response, ensure_ascii=False)[:800])


def call_error(proc, msg_id, method, params=None, tool='protocol'):
    """发送请求并强制要求 JSON-RPC error，不把它当成普通 result。"""
    payload = {'jsonrpc': '2.0', 'id': msg_id, 'method': method}
    if params is not None:
        payload['params'] = params
    send(proc, payload)
    response = read_one(proc, msg_id, tool)
    if 'error' not in response:
        raise SmokeError(tool, '期望 JSON-RPC error，实际返回 result: %s'
                         % json.dumps(response, ensure_ascii=False)[:800])
    return parse_protocol_error(response, tool=tool)


def read_protocol_error(proc, tool='protocol', timeout=8):
    """等待一条协议错误信号；忽略无关通知，超时或提前退出即失败。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        line = proc.stdout.readline()
        if line:
            line = line.strip()
            if not line:
                continue
            try:
                response = json.loads(line)
            except json.JSONDecodeError:
                continue
            try:
                return parse_protocol_error(response, tool=tool)
            except SmokeError:
                if isinstance(response, dict) and response.get('id') is None:
                    continue
                raise
        if proc.poll() is not None:
            stderr = proc.stderr.read()[-3000:]
            raise SmokeError(tool, 'server 提前退出: %s' % stderr)
    raise SmokeError(tool, '等待协议错误信号超时（%ss）' % timeout)


def check_tool_parse_error(tool, result):
    """非法 tool arguments 必须返回 isError=true，并带可读的错误文本。"""
    if result.get('isError') is not True:
        raise SmokeError(tool, '非法 tool arguments 未返回 isError=true: %s'
                         % json.dumps(result, ensure_ascii=False)[:800])
    content = result.get('content') or []
    texts = [item.get('text', '') for item in content
             if isinstance(item, dict) and isinstance(item.get('text'), str)]
    message = ' '.join(texts).strip()
    if not message:
        raise SmokeError(tool, '非法 tool arguments 没有错误文本')
    lowered = message.lower()
    if not any(token in lowered for token in ('validation error', 'error executing tool', 'invalid')):
        raise SmokeError(tool, '非法 tool arguments 错误文本不可识别: %s' % message[:300])
    return {'kind': 'is_error', 'message': message[:200]}


def read_one(proc, expected_id, tool, timeout=8):
    """读取一条 JSON-RPC 响应；保留工具名，失败时能指出是哪个调用。"""
    deadline = time.time() + timeout
    while time.time() < deadline:
        line = proc.stdout.readline()
        if line:
            line = line.strip()
            if not line:
                continue
            try:
                response = json.loads(line)
            except json.JSONDecodeError:
                continue
            if not isinstance(response, dict):
                raise SmokeError(tool, 'stdout 出现非对象 JSON: %r' % response)
            if response.get('id') != expected_id:
                if response.get('id') is None and 'method' in response:
                    continue  # server 通知，不是本次响应
                raise SmokeError(tool, 'JSON-RPC 响应 id 不匹配: %r' % response.get('id'))
            return response
        if proc.poll() is not None:
            stderr = proc.stderr.read()[-3000:]
            raise SmokeError(tool, 'server 提前退出: %s' % stderr)
    raise SmokeError(tool, '等待 JSON-RPC 响应超时（%ss）' % timeout)


def call(proc, msg_id, method, params=None, tool='tools/list'):
    payload = {'jsonrpc': '2.0', 'id': msg_id, 'method': method}
    if params is not None:
        payload['params'] = params
    send(proc, payload)
    response = read_one(proc, msg_id, tool)
    if 'error' in response:
        raise SmokeError(tool, 'JSON-RPC error: %s'
                         % json.dumps(response['error'], ensure_ascii=False))
    result = response.get('result')
    if not isinstance(result, dict):
        raise SmokeError(tool, 'JSON-RPC result 不是对象: %r' % result)
    return result


def envelope(tool, result):
    """从 tools/call 的 structuredContent 取出统一四区块信封。"""
    if result.get('isError') is True:
        raise SmokeError(tool, '工具返回 isError=true: %s'
                         % json.dumps(result.get('content'), ensure_ascii=False)[:800])
    structured = result.get('structuredContent')
    if not isinstance(structured, dict):
        raise SmokeError(tool, '缺少 structuredContent，不能只依赖文本 content')
    payload = structured.get('result') if set(structured) == {'result'} else structured
    if not isinstance(payload, dict):
        raise SmokeError(tool, 'structuredContent.result 不是对象: %r' % payload)
    missing = [key for key in BLOCKS if key not in payload]
    if missing:
        raise SmokeError(tool, '信封缺少区块: %s' % ', '.join(missing))
    if not isinstance(payload['evidence'], list):
        raise SmokeError(tool, 'evidence 不是数组')
    if not isinstance(payload['meta'], dict):
        raise SmokeError(tool, 'meta 不是对象')
    if not isinstance(payload['quality'], dict) or 'status' not in payload['quality']:
        raise SmokeError(tool, 'quality 不是带 status 的对象')
    return payload


def check_tool_names(names):
    if len(names) != len(set(names)):
        raise SmokeError('tools/list', 'tools/list 返回了重复工具: %s' % names)
    missing = sorted(set(EXPECTED_TOOLS) - set(names))
    extra = sorted(set(names) - set(EXPECTED_TOOLS))
    if missing or extra:
        raise SmokeError('tools/list', '工具集合不是 %d 个：missing=%s extra=%s'
                         % (len(EXPECTED_TOOLS), missing or '[]', extra or '[]'))
    return names


def success_payload(tool, result):
    payload = envelope(tool, result)
    if 'error' in payload:
        raise SmokeError(tool, '成功路径返回了意外错误: %s'
                         % json.dumps(payload['error'], ensure_ascii=False))
    return payload


def error_code(tool, result):
    payload = envelope(tool, result)
    error = payload.get('error')
    if not isinstance(error, dict) or not error.get('code'):
        raise SmokeError(tool, '非法输入没有返回结构化 error.code')
    if payload.get('data') is not None:
        raise SmokeError(tool, '非法输入 data 应为 null')
    if payload.get('evidence') != []:
        raise SmokeError(tool, '非法输入 evidence 应为空数组')
    return error['code']


def validate_tool_result(tool, payload):
    """在统一信封之外，对关键工具做一条回归断言。"""
    if tool == 'list_companies':
        if not isinstance(payload['data'], list) or payload['meta'].get('count') != 60:
            raise SmokeError(tool, '公司列表数量不符')
    elif tool == 'get_statement':
        if len(payload['data'].get('items', [])) != 3 or len(payload['evidence']) != 3:
            raise SmokeError(tool, '分页行数与证据数不符')
    elif tool == 'get_ratio':
        if not payload['data'].get('ratios'):
            raise SmokeError(tool, '未返回比率')
    elif tool == 'get_evidence':
        if payload['data'].get('evidence_id') != '601088-2025-total_assets':
            raise SmokeError(tool, '证据编号不符')
        if payload['evidence'][0].get('page') != 148:
            raise SmokeError(tool, '证据页码不符')
    elif tool == 'verify_fact':
        if payload['data'].get('verdict') != 'restatement_match':
            raise SmokeError(tool, '重述核对结论不符')
    elif tool == 'get_source_comparison':
        metric = (payload['data'].get('metrics') or {}).get('total_assets') or {}
        if metric.get('status') != 'restatement_material':
            raise SmokeError(tool, '三源比对状态不符')
    elif tool == 'get_quality_report':
        if payload['data'].get('counts', {}).get('fail') != 0:
            raise SmokeError(tool, '质量报告出现 fail')


def stop_server(proc):
    try:
        proc.stdin.close()
    except Exception:
        pass
    try:
        proc.wait(timeout=3)
    except subprocess.TimeoutExpired:
        proc.terminate()
        try:
            proc.wait(timeout=3)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=3)


def run(args):
    entry = shutil.which('fin-evidence')
    if entry:
        cmd = [entry, '--data', args.data, 'serve']
        env = dict(os.environ)
    else:
        cmd = [sys.executable, '-m', 'fin_evidence.server']
        env = dict(os.environ, PYTHONPATH=str(ROOT / 'src'))
        if Path(args.data).exists():
            env['FIN_EVIDENCE_DATA'] = str(Path(args.data).resolve())
    proc = subprocess.Popen(cmd, cwd=str(ROOT), env=env, stdin=subprocess.PIPE,
                            stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                            bufsize=1)
    try:
        init = call(proc, 1, 'initialize', {
            'protocolVersion': '2024-11-05',
            'capabilities': {},
            'clientInfo': {'name': 'release-smoke', 'version': '0.0.1'},
        }, tool='initialize')
        info = init.get('serverInfo') or {}
        expected_version = project_version()
        if info.get('name') != 'cn-fin-evidence':
            raise SmokeError('initialize', 'serverInfo.name 不是 cn-fin-evidence: %s' % info)
        if info.get('version') != expected_version:
            raise SmokeError('initialize',
                             'serverInfo.version=%s，应为包版本 %s（不能是 MCP SDK 版本）'
                             % (info.get('version'), expected_version))
        send(proc, {'jsonrpc': '2.0', 'method': 'notifications/initialized'})

        unknown = call_error(proc, 2, 'debug/definitely_unknown',
                             tool='unknown_method')
        print('[ok] unknown method -> JSON-RPC error %s' % unknown['code'])

        send_raw(proc, '{this is not json')
        malformed = read_protocol_error(proc, tool='malformed_json')
        print('[ok] malformed JSON -> %s' % malformed['kind'])

        listed = call(proc, 3, 'tools/list', tool='tools/list')
        tools = listed.get('tools') or []
        names = check_tool_names([t.get('name') for t in tools])

        summary = {}
        for offset, (tool, arguments) in enumerate(TOOL_CALLS, start=10):
            response = call(proc, offset, 'tools/call',
                            {'name': tool, 'arguments': arguments}, tool=tool)
            payload = success_payload(tool, response)
            validate_tool_result(tool, payload)
            summary[tool] = payload['quality']['status']
            print('[ok] %s structuredContent data/evidence/meta/quality' % tool)

        invalid = call(proc, 90, 'tools/call',
                       {'name': 'get_statement',
                        'arguments': {'stock_code': 'bad', 'period': '2025'}},
                       tool='get_statement')
        code = error_code('get_statement', invalid)
        if code != 'INVALID_CODE':
            raise SmokeError('get_statement', '非法输入错误码应为 INVALID_CODE，实际 %s' % code)
        print('[ok] get_statement invalid_input -> INVALID_CODE')

        bad_args = call(proc, 91, 'tools/call',
                        {'name': 'get_statement',
                         'arguments': {'stock_code': '601088', 'period': '2025',
                                       'limit': 'not-an-int'}},
                        tool='get_statement')
        bad_marker = check_tool_parse_error('get_statement', bad_args)
        print('[ok] get_statement bad_arguments -> %s' % bad_marker['kind'])
    finally:
        stop_server(proc)

    if proc.returncode != 0:
        raise SmokeError('server', 'MCP server 退出码 %s，应为 0' % proc.returncode)
    print(json.dumps({
        'server': info,
        'tools': names,
        'tools_ok': len(TOOL_CALLS),
        'invalid_code': code,
        'protocol': {
            'unknown_method': unknown['kind'],
            'malformed_json': malformed['kind'],
            'bad_arguments': bad_marker['kind'],
        },
        'evidence_ok': True,
        'restatement_ok': True,
        'quality': summary,
    }, ensure_ascii=False, indent=2))
    return 0


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', default=str(ROOT / 'data'))
    args = parser.parse_args()
    try:
        return run(args)
    except SmokeError as e:
        print('FAIL %s' % e, file=sys.stderr)
        return 1
    except Exception as e:
        print('FAIL [unknown] %s: %s' % (type(e).__name__, e), file=sys.stderr)
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
