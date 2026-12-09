# -*- coding: utf-8 -*-
"""审计日志哈希链：把每一次工具调用、每一份数据集封成一条可验证的链。

这个模块要解决的问题只有一句话：

> 证据链能回到年报页码，但如果 `facts.json` 在导出后被改过一个数字，
> 页码还在、片段还在，工具却会毫无察觉地把它当成原文返回。

做法是最朴素的单向链：

    entry_n 的 hash = H( entry_{n-1}.hash ‖ canonical(payload) )

其中 `canonical` 是键有序、无多余空格的 JSON 字节。任何一条记录被改动，
它的 hash 变了，下一条的 prev 就对不上，`verify` 会在第一个断点停下并报出
序号——而不是笼统地说“校验失败”。

两种算法：

- `sha256`：默认。能抓住**误改**（手滑、脚本覆盖、传输截断）。
- `hmac-sha256`：设置 `FIN_EVIDENCE_CHAIN_KEY` 后启用。攻击者没有密钥就
  无法重算出整条链，所以也抓得住**连整条链一起重写的篡改**。

不加密钥时，整条链被从头重写是**算不出来但改得动**的——这正是 `seal`
（封印）存在的理由：封印文件单独存放 head、条目数和每份数据集的指纹，
篡改者必须同时改两个文件才能瞒过去。把封印拷到别处（或提交进 git），
本地就再也改不回去了。
"""

import hashlib
import hmac
import json
import os
from datetime import datetime
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

GENESIS = '0' * 64
ALG_SHA = 'sha256'
ALG_HMAC = 'hmac-sha256'
KEY_ENV = 'FIN_EVIDENCE_CHAIN_KEY'
AUDIT_FILE = 'audit.jsonl'
CHAIN_DIR = '_chain'
SEAL_FILE = 'seal.json'


def _norm(value: Any) -> Any:
    """把整数值的浮点收敛成 int，避免 1 与 1.0 在链上算出两个不同的摘要。

    跨语言、跨版本、跨数据源（PDF 抽取 vs 接口返回）都会出现 `1` 与 `1.0`
    ——它们表示同一个数，就不该被判成两次不同的证据。
    """
    if isinstance(value, bool):
        return value
    if isinstance(value, float) and value.is_integer():
        return int(value)
    if isinstance(value, dict):
        return {k: _norm(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_norm(v) for v in value]
    return value


def canonical(value: Any) -> bytes:
    """确定性序列化：键升序、分隔符无空格、保留中文、整数值浮点归一。"""
    return json.dumps(_norm(value), ensure_ascii=False, sort_keys=True,
                      separators=(',', ':'), allow_nan=False).encode('utf-8')


def digest(payload: Any) -> str:
    return hashlib.sha256(canonical(payload)).hexdigest()


def _key(key: Optional[str] = None) -> Optional[bytes]:
    if isinstance(key, bytes):
        return key or None
    raw = key if key is not None else os.environ.get(KEY_ENV, '')
    raw = (raw or '').strip()
    return raw.encode('utf-8') if raw else None


def _hashed(prev: str, payload: Any, key: Optional[bytes]) -> Tuple[str, str]:
    preimage = ('%s|' % prev).encode('utf-8') + canonical(payload)
    if key:
        return ALG_HMAC, hmac.new(key, preimage, hashlib.sha256).hexdigest()
    return ALG_SHA, hashlib.sha256(preimage).hexdigest()


def _make_entry(seq: int, prev: str, payload: Dict[str, Any],
                key: Optional[bytes], time: Optional[str] = None,
                compat_prev: Optional[str] = None) -> Dict[str, Any]:
    alg, value = _hashed(prev, payload, key)
    entry = {
        'seq': seq,
        'prev': prev,
        'hash': value,
        'alg': alg,
        'time': time or datetime.now().astimezone().isoformat(timespec='seconds'),
        'record': payload,
    }
    # 兼容 v0.2.4 的扁平审计链格式：同一行同时带 prev_hash / record_hash。
    # 这样旧版 verify_audit_log.py 仍能校验，v0.3 的链与封印也能继续使用。
    from .store import audit_record_hash
    flat = {
        'time': entry['time'],
        'tool': str(payload.get('tool') or ''),
        'args': payload.get('args') if isinstance(payload.get('args'), dict) else {},
        'status': str(payload.get('status') or ''),
        'prev_hash': compat_prev if compat_prev is not None else prev,
    }
    flat['record_hash'] = audit_record_hash(flat)
    entry.update(flat)
    return entry


def split_lines(path: Path) -> Tuple[List[str], List[str], List[str]]:
    """把审计文件切成 (旧格式前缀行, 已上链行, 链之后的可疑行)。

    旧版 `append_audit` 写的是扁平记录，没有 seq/hash。迁移不能靠“重写历史”，
    所以保留它们，单独计算整体摘要；一旦它们被改动，同样能被发现。
    链开始之后再出现的旧格式行或无法解析的行，一律进可疑行——它们要么是
    拼接进来的，要么是写坏了一半，都不该算进可信链。
    """
    path = Path(path)
    if not path.exists():
        return [], [], []
    legacy: List[str] = []
    chained: List[str] = []
    bad: List[str] = []
    seen_chained = False
    for line in path.read_text(encoding='utf-8').splitlines():
        if not line.strip():
            continue
        try:
            obj = json.loads(line)
        except json.JSONDecodeError:
            obj = None
        if isinstance(obj, dict) and 'hash' in obj and 'seq' in obj:
            seen_chained = True
            chained.append(line)
        elif seen_chained:
            bad.append(('malformed' if obj is None else 'legacy', line))
        else:
            legacy.append(line)
    return legacy, chained, bad


def legacy_digest(legacy_lines: List[str]) -> str:
    """旧格式前缀的摘要：按原样逐行拼接后取 sha256，不做 JSON 重排。"""
    return hashlib.sha256('\n'.join(legacy_lines).encode('utf-8')).hexdigest()


def verify(path: Path, key: Optional[str] = None) -> Dict[str, Any]:
    """逐条重算链，遇到第一个断点就停并说明原因。"""
    path = Path(path)
    k = _key(key)
    legacy, chained_lines, bad_lines = split_lines(path)
    entries: List[Dict[str, Any]] = []
    first_bad: Optional[Dict[str, Any]] = None
    prev = GENESIS
    algs = set()
    for index, line in enumerate(chained_lines, start=1):
        try:
            entry = json.loads(line)
        except json.JSONDecodeError:
            first_bad = {'seq': index, 'reason': 'malformed_line'}
            break
        seq = entry.get('seq')
        if seq != index:
            first_bad = {'seq': index, 'reason': 'seq_gap', 'found': seq}
            break
        if entry.get('prev') != prev:
            first_bad = {'seq': index, 'reason': 'prev_mismatch',
                         'expected_prev': prev, 'found_prev': entry.get('prev')}
            break
        alg = entry.get('alg')
        if alg not in (ALG_SHA, ALG_HMAC):
            first_bad = {'seq': index, 'reason': 'unknown_alg', 'found': alg}
            break
        algs.add(alg)
        expect_alg, expect_hash = _hashed(prev, entry.get('record'), k)
        if alg == ALG_HMAC and not k:
            first_bad = {'seq': index, 'reason': 'key_missing',
                         'message': '链使用 HMAC，但当前环境没有 %s，无法验证' % KEY_ENV}
            break
        if expect_hash != entry.get('hash') or (k and alg != expect_alg):
            first_bad = {'seq': index, 'reason': 'hash_mismatch',
                         'expected': expect_hash, 'found': entry.get('hash')}
            break
        prev = entry['hash']
        entries.append(entry)

    reasons: List[str] = []
    if first_bad:
        reasons.append(first_bad['reason'])
    if bad_lines:
        kinds = {kind for kind, _ in bad_lines}
        line_reason = 'malformed_line' if 'malformed' in kinds else 'legacy_after_chain'
        reasons.append(line_reason)
        if first_bad is None:
            first_bad = {'seq': len(chained_lines) + 1, 'reason': line_reason,
                         'count': len(bad_lines)}
    if not reasons and not entries and not legacy:
        status = 'empty'
    elif reasons:
        status = 'fail'
    else:
        status = 'pass'
    return {
        'path': str(path),
        'status': status,
        'checked': len(entries),
        'head': prev if entries else GENESIS,
        'alg': (sorted(algs)[0] if len(algs) == 1 else 'mixed') if algs else 'none',
        'keyed': bool(k),
        'first_bad': first_bad,
        'reasons': reasons,
        'legacy': {
            'count': len(legacy),
            'digest': legacy_digest(legacy),
            'after_chain': len(bad_lines),
        },
    }


def _read_entries(path: Path) -> List[Dict[str, Any]]:
    _, chained_lines, _ = split_lines(path)
    out = []
    for line in chained_lines:
        try:
            out.append(json.loads(line))
        except json.JSONDecodeError:
            # 断链位置之后的内容不可信，后续 append 也不该建立在它上面
            raise ValueError('审计链存在无法解析的行，拒绝继续追加')
    return out


def append(path: Path, payload: Dict[str, Any], key: Optional[str] = None,
           time: Optional[str] = None, compat_prev: Optional[str] = None) -> Dict[str, Any]:
    """追加一条带链的记录，返回写入的条目本身（含 hash/prev/seq）。

    追加前先验链：断链之上不再叠加新记录，否则“断在哪里”就永远说不清了。
    `compat_prev` 是旧版扁平链的最后一条 record_hash；不传时从磁盘自动读取。
    """
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    k = _key(key)
    report = verify(path, key)
    if report['status'] == 'fail':
        raise ValueError('审计链已断（%s，第 %s 条），拒绝在断链之上追加'
                         % (report['reasons'][0] if report['reasons'] else 'unknown',
                            (report.get('first_bad') or {}).get('seq')))
    entries = _read_entries(path)
    seq = len(entries) + 1
    prev = entries[-1]['hash'] if entries else GENESIS
    if compat_prev is None:
        try:
            from .store import _last_audit_hash
            compat_prev = _last_audit_hash(path)
        except ValueError:
            compat_prev = None
    entry = _make_entry(seq, prev, payload, k, time, compat_prev=compat_prev)
    line = json.dumps(entry, ensure_ascii=False, sort_keys=False)
    with path.open('a', encoding='utf-8') as f:
        f.write(line + '\n')
        f.flush()
        os.fsync(f.fileno())
    return entry


def dataset_fingerprint(dataset_dir: Path) -> str:
    """一份数据集的指纹：覆盖事实、行、比率、校验与来源 PDF 的 sha256。

    `facts.json` 里装着页码、原文片段和 bbox，改它等于伪造证据；所以这里
    连 `meta.source_sha256` 一起算进去，PDF 换了也对不上。
    """
    dataset_dir = Path(dataset_dir)
    doc: Dict[str, Any] = {}
    for name in ('meta.json', 'facts.json', 'rows.json', 'ratios.json', 'checks.json'):
        p = dataset_dir / name
        doc[name] = json.loads(p.read_text(encoding='utf-8')) if p.exists() else None
    meta = doc.get('meta.json') or {}
    doc['source'] = {
        'code': (meta.get('company') or {}).get('code'),
        'period': meta.get('period'),
        'report_date': meta.get('report_date'),
        'announce_date': meta.get('announce_date'),
        'evidence_level': meta.get('evidence_level'),
        'source_sha256': meta.get('source_sha256'),
    }
    return digest(doc)


def _dataset_dirs(base: Path) -> List[Path]:
    base = Path(base)
    if not base.exists():
        return []
    out = []
    for meta_path in sorted(base.glob('*/*/meta.json')) + sorted(base.glob('*/*/*/meta.json')):
        if any(part == 'raw' or part.startswith('_') for part in meta_path.relative_to(base).parts):
            continue
        out.append(meta_path.parent)
    return out


def seal_dir(base: Path) -> Path:
    return Path(base) / CHAIN_DIR


def seal_path(base: Path) -> Path:
    return seal_dir(base) / SEAL_FILE


def seal(base: Path, key: Optional[str] = None) -> Dict[str, Any]:
    """封印当前状态：head、条目数、旧格式前缀摘要、每份数据集指纹。

    封印不覆盖审计日志，只写一个独立文件。把它拷走（或提交进 git）之后，
    即使有人重算整条链，本地也复现不出原 head。
    """
    base = Path(base)
    k = _key(key)
    audit = base / AUDIT_FILE
    chain = verify(audit, key)
    datasets = {str(d.relative_to(base)).replace(os.sep, '/'): dataset_fingerprint(d)
                for d in _dataset_dirs(base)}
    # 封印动作本身也上链，保证“何时封了哪些数据”留在链上
    entry = append(audit, {'event': 'seal', 'datasets': len(datasets), 'head_before': chain['head']}, k)
    doc = {
        'version': 1,
        'alg': entry['alg'],
        'keyed': bool(k),
        'entries': entry['seq'],
        'head': entry['hash'],
        'head_prev': chain['head'],
        'legacy': {'count': chain['legacy']['count'], 'digest': chain['legacy']['digest']},
        'datasets': datasets,
        'sealed_at': entry['time'],
    }
    if k:
        doc['sig'] = hmac.new(k, canonical({k2: v for k2, v in doc.items()}),
                              hashlib.sha256).hexdigest()
    d = seal_dir(base)
    d.mkdir(parents=True, exist_ok=True)
    seal_path(base).write_text(json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True),
                               encoding='utf-8')
    return doc


def read_seal(base: Path) -> Optional[Dict[str, Any]]:
    p = seal_path(base)
    if not p.exists():
        return None
    try:
        return json.loads(p.read_text(encoding='utf-8'))
    except json.JSONDecodeError:
        return None


def _seal_sig_ok(doc: Dict[str, Any], key: Optional[bytes]) -> Optional[bool]:
    if not document_keyed(doc):
        return None
    if not key:
        return None
    payload = {k2: v for k2, v in doc.items() if k2 != 'sig'}
    expect = hmac.new(key, canonical(payload), hashlib.sha256).hexdigest()
    return hmac.compare_digest(expect, str(doc.get('sig', '')))


def document_keyed(doc: Dict[str, Any]) -> bool:
    return bool(doc.get('keyed'))


def status(base: Path, key: Optional[str] = None) -> Dict[str, Any]:
    """把链、旧格式前缀、封印与数据集指纹核对成一份可读报告。

    封印之后继续追加记录是**正常**的（每次工具调用都会追加一条），所以这里
    检查的不是“当前 head 是否等于封印 head”，而是“封印里那条记录的 hash 是否
    仍是链上同一位置的那一条”——后者才能同时抓住回滚（删掉尾部）和重写。
    """
    base = Path(base)
    k = _key(key)
    audit = base / AUDIT_FILE
    chain = verify(audit, key)
    seal_doc = read_seal(base)
    reasons: List[str] = list(chain['reasons'])
    try:
        entries: Optional[List[Dict[str, Any]]] = _read_entries(audit)
    except ValueError:
        entries = None
        reasons.append('malformed_entries')

    anchor: Dict[str, Any] = {'present': seal_doc is not None}
    if seal_doc:
        sealed = seal_doc.get('entries')
        anchor['entries_sealed'] = sealed
        anchor['entries_found'] = len(entries) if entries is not None else None
        anchor['sealed_at'] = seal_doc.get('sealed_at')
        if entries is not None and isinstance(sealed, int) and sealed >= 1:
            if len(entries) < sealed:
                anchor['rolled_back'] = True
                anchor['head_match'] = False
                reasons.append('entries_rolled_back')
            else:
                anchor['rolled_back'] = False
                anchor['head_match'] = entries[sealed - 1].get('hash') == seal_doc.get('head')
                if not anchor['head_match']:
                    reasons.append('seal_head_mismatch')
        else:
            anchor['head_match'] = None
            anchor['rolled_back'] = None
        anchor['entries_after_seal'] = (len(entries) - sealed
                                        if entries is not None and isinstance(sealed, int) else None)
        anchor['legacy_anchor_match'] = ((seal_doc.get('legacy') or {}).get('digest')
                                        == chain['legacy']['digest'])
        if anchor['legacy_anchor_match'] is False:
            reasons.append('legacy_tampered')
        anchor['sig_ok'] = _seal_sig_ok(seal_doc, k)
        if anchor['sig_ok'] is False:
            reasons.append('seal_sig_invalid')
        sealed_datasets = seal_doc.get('datasets') or {}
        changed: List[str] = []
        missing_seal: List[str] = []
        for d in _dataset_dirs(base):
            name = str(d.relative_to(base)).replace(os.sep, '/')
            if name not in sealed_datasets:
                missing_seal.append(name)
            elif sealed_datasets[name] != dataset_fingerprint(d):
                changed.append(name)
        anchor['datasets_sealed'] = len(sealed_datasets)
        anchor['datasets_changed'] = changed
        anchor['datasets_unsealed'] = missing_seal
        if changed:
            reasons.append('dataset_changed')
    else:
        anchor['head_match'] = None
        anchor['rolled_back'] = None

    if chain['status'] == 'empty' and not seal_doc:
        overall = 'empty'
    elif 'key_missing' in reasons:
        overall = 'key_missing'
    elif reasons:
        overall = 'fail'
    elif not seal_doc:
        overall = 'unsealed'
    else:
        overall = 'pass'
    return {
        'chain': chain,
        'anchor': anchor,
        'overall': overall,
        'reasons': sorted(set(reasons)),
    }
