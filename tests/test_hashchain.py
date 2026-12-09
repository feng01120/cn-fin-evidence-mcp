# -*- coding: utf-8 -*-
"""审计链契约测试：断点必须说得出位置，封印必须抓得住重写与回滚。"""

import json
import os
import tempfile
import unittest
from pathlib import Path

from fin_evidence import hashchain as hc


class ChainTestBase(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.base = Path(self._tmp.name)
        self.audit = self.base / hc.AUDIT_FILE
        self._env = os.environ.pop(hc.KEY_ENV, None)

    def tearDown(self):
        if self._env is not None:
            os.environ[hc.KEY_ENV] = self._env
        os.environ.pop(hc.KEY_ENV, None)
        self._tmp.cleanup()

    def lines(self):
        if not self.audit.exists():
            return []
        return [l for l in self.audit.read_text(encoding='utf-8').splitlines() if l.strip()]

    def write_lines(self, lines):
        self.audit.write_text('\n'.join(lines) + '\n', encoding='utf-8')

    def entries(self):
        return [json.loads(l) for l in self.lines()]

    def write_lines_from(self, entries):
        self.write_lines([json.dumps(e, ensure_ascii=False) for e in entries])


class CanonicalTest(ChainTestBase):
    def test_key_order_and_unicode_are_stable(self):
        a = hc.canonical({'b': 1, 'a': '中文'})
        b = hc.canonical({'a': '中文', 'b': 1})
        self.assertEqual(a, b)
        self.assertIn('中文'.encode('utf-8'), a)

    def test_float_repr_is_not_rounded(self):
        self.assertNotEqual(hc.digest({'v': 0.1}), hc.digest({'v': 0.1000001}))
        self.assertEqual(hc.digest({'v': 1}), hc.digest({'v': 1.0}))

    def test_nan_is_rejected(self):
        with self.assertRaises(ValueError):
            hc.canonical({'v': float('nan')})


class AppendTest(ChainTestBase):
    def test_entries_link_and_verify(self):
        a = hc.append(self.audit, {'tool': 'list_companies'})
        b = hc.append(self.audit, {'tool': 'verify_fact', 'status': 'match'})
        self.assertEqual(a['seq'], 1)
        self.assertEqual(a['prev'], hc.GENESIS)
        self.assertEqual(b['seq'], 2)
        self.assertEqual(b['prev'], a['hash'])
        report = hc.verify(self.audit)
        self.assertEqual(report['status'], 'pass')
        self.assertEqual(report['checked'], 2)
        self.assertEqual(report['head'], b['hash'])
        self.assertEqual(report['legacy']['count'], 0)

    def test_first_entry_is_rooted_at_genesis(self):
        hc.append(self.audit, {'tool': 'x'})
        expect_alg, expect_hash = hc._hashed(hc.GENESIS, {'tool': 'x'}, None)
        self.assertEqual(self.entries()[0]['hash'], expect_hash)

    def test_append_refuses_broken_chain(self):
        hc.append(self.audit, {'tool': 'a'})
        hc.append(self.audit, {'tool': 'b'})
        broken = self.entries()
        broken[0]['record']['tool'] = 'tampered'
        self.write_lines_from(broken)
        with self.assertRaises(ValueError):
            hc.append(self.audit, {'tool': 'c'})


class TamperTest(ChainTestBase):
    def test_value_change_is_located(self):
        for i in range(3):
            hc.append(self.audit, {'tool': 'call-%d' % i})
        doc = self.entries()
        doc[1]['record']['tool'] = 'call-1 (edited)'
        self.write_lines_from(doc)
        report = hc.verify(self.audit)
        self.assertEqual(report['status'], 'fail')
        self.assertEqual(report['reasons'], ['hash_mismatch'])
        self.assertEqual(report['first_bad']['seq'], 2)

    def test_prev_pointer_tamper_is_reported(self):
        hc.append(self.audit, {'tool': 'a'})
        doc = self.entries()
        doc[0]['prev'] = 'f' * 64
        self.write_lines_from(doc)
        report = hc.verify(self.audit)
        self.assertEqual(report['status'], 'fail')
        self.assertEqual(report['first_bad']['reason'], 'prev_mismatch')

    def test_deleted_middle_entry_breaks_sequence(self):
        for i in range(3):
            hc.append(self.audit, {'tool': 'call-%d' % i})
        doc = self.entries()
        del doc[1]
        self.write_lines_from(doc)
        report = hc.verify(self.audit)
        self.assertEqual(report['status'], 'fail')
        self.assertEqual(report['first_bad']['seq'], 2)
        self.assertEqual(report['first_bad']['reason'], 'seq_gap')

    def test_swapped_entries_break_sequence(self):
        for i in range(3):
            hc.append(self.audit, {'tool': 'call-%d' % i})
        doc = self.entries()
        doc[1], doc[2] = doc[2], doc[1]
        self.write_lines_from(doc)
        report = hc.verify(self.audit)
        self.assertEqual(report['status'], 'fail')
        self.assertEqual(report['first_bad']['reason'], 'seq_gap')

    def test_malformed_line_is_reported(self):
        hc.append(self.audit, {'tool': 'a'})
        self.audit.write_text(self.lines()[0] + '\n{not json\n', encoding='utf-8')
        report = hc.verify(self.audit)
        self.assertEqual(report['status'], 'fail')
        self.assertEqual(report['first_bad']['reason'], 'malformed_line')


class LegacyTest(ChainTestBase):
    def test_legacy_prefix_is_kept_and_anchored(self):
        legacy = [json.dumps({'time': '2026-11-24T10:00:00+08:00', 'tool': 'old-%d' % i},
                             ensure_ascii=False) for i in range(2)]
        self.write_lines(legacy)
        hc.append(self.audit, {'tool': 'new'})
        report = hc.verify(self.audit)
        self.assertEqual(report['status'], 'pass')
        self.assertEqual(report['checked'], 1)
        self.assertEqual(report['legacy']['count'], 2)

        hc.seal(self.base)
        self.assertEqual(hc.status(self.base)['overall'], 'pass')

        changed = list(legacy)
        changed[0] = changed[0].replace('old-0', 'old-0 edited')
        self.write_lines(changed + [self.lines()[2]])
        report = hc.status(self.base)
        self.assertEqual(report['overall'], 'fail')
        self.assertIn('legacy_tampered', report['reasons'])

    def test_legacy_after_chain_is_flagged(self):
        hc.append(self.audit, {'tool': 'new'})
        self.write_lines(self.lines() + [json.dumps({'tool': 'sneaked-in'}, ensure_ascii=False)])
        report = hc.verify(self.audit)
        self.assertEqual(report['status'], 'fail')
        self.assertIn('legacy_after_chain', report['reasons'])


class KeyedTest(ChainTestBase):
    def test_hmac_without_key_cannot_be_verified(self):
        os.environ[hc.KEY_ENV] = 'k1'
        hc.append(self.audit, {'tool': 'a'})
        self.assertEqual(hc.verify(self.audit)['status'], 'pass')
        os.environ.pop(hc.KEY_ENV)
        report = hc.verify(self.audit)
        self.assertEqual(report['status'], 'fail')
        self.assertEqual(report['reasons'], ['key_missing'])

    def test_wrong_key_is_hash_mismatch(self):
        os.environ[hc.KEY_ENV] = 'k1'
        hc.append(self.audit, {'tool': 'a'})
        os.environ[hc.KEY_ENV] = 'k2'
        report = hc.verify(self.audit)
        self.assertEqual(report['status'], 'fail')
        self.assertEqual(report['first_bad']['reason'], 'hash_mismatch')

    def test_seal_signature_detects_seal_edit(self):
        os.environ[hc.KEY_ENV] = 'k1'
        hc.append(self.audit, {'tool': 'a'})
        hc.seal(self.base)
        self.assertIs(hc.status(self.base)['anchor']['sig_ok'], True)
        seal_file = hc.seal_path(self.base)
        doc = json.loads(seal_file.read_text(encoding='utf-8'))
        doc['entries'] = doc['entries'] + 5
        seal_file.write_text(json.dumps(doc, ensure_ascii=False, indent=2, sort_keys=True),
                             encoding='utf-8')
        report = hc.status(self.base)
        self.assertEqual(report['overall'], 'fail')
        self.assertIn('seal_sig_invalid', report['reasons'])


class SealTest(ChainTestBase):
    def test_unsealed_chain_is_warning_not_pass(self):
        hc.append(self.audit, {'tool': 'a'})
        self.assertEqual(hc.status(self.base)['overall'], 'unsealed')

    def test_whole_chain_rewrite_is_caught_by_seal(self):
        payloads = [{'tool': 'call-%d' % i} for i in range(3)]
        for p in payloads:
            hc.append(self.audit, p)
        hc.seal(self.base)

        # 攻击者拿到无密钥链后，可以从 genesis 一路重算，让链自身重新自洽
        count = len(self.entries())
        forged, prev = [], hc.GENESIS
        for i in range(count):
            entry = hc._make_entry(i + 1, prev, {'tool': 'forged-%d' % i}, None)
            forged.append(entry)
            prev = entry['hash']
        self.write_lines_from(forged)

        self.assertEqual(hc.verify(self.audit)['status'], 'pass')  # 链本身是自洽的
        report = hc.status(self.base)
        self.assertEqual(report['overall'], 'fail')
        self.assertIn('seal_head_mismatch', report['reasons'])

    def test_rollback_after_seal_is_caught(self):
        for i in range(3):
            hc.append(self.audit, {'tool': 'call-%d' % i})
        hc.seal(self.base)
        self.write_lines(self.lines()[:2])
        report = hc.status(self.base)
        self.assertEqual(report['overall'], 'fail')
        self.assertIn('entries_rolled_back', report['reasons'])
        self.assertTrue(report['anchor']['rolled_back'])

    def test_append_after_seal_stays_valid(self):
        hc.append(self.audit, {'tool': 'a'})
        hc.seal(self.base)
        hc.append(self.audit, {'tool': 'b'})
        report = hc.status(self.base)
        self.assertEqual(report['overall'], 'pass')
        self.assertEqual(report['anchor']['entries_after_seal'], 1)
        self.assertIs(report['anchor']['head_match'], True)


class DatasetSealTest(ChainTestBase):
    def _dataset(self):
        d = self.base / '600519' / '2025-12-31' / '2026-04-17'
        d.mkdir(parents=True)
        (d / 'meta.json').write_text(json.dumps({
            'company': {'code': '600519', 'name': '贵州茅台'},
            'period': '2025', 'report_date': '2025-12-31',
            'announce_date': '2026-04-17', 'evidence_level': 'verified',
            'source_file': '600519_2025.pdf', 'source_sha256': 'a' * 64,
        }, ensure_ascii=False), encoding='utf-8')
        (d / 'facts.json').write_text(json.dumps([{
            'evidence_id': '600519-2025-cash', 'company': {'code': '600519'},
            'metric': 'cash', 'value': 51690610946.5, 'page': 56,
            'snippet': '货币资金 1 51,690,610,946.50',
        }], ensure_ascii=False), encoding='utf-8')
        return d

    def test_fingerprint_changes_when_evidence_changes(self):
        d = self._dataset()
        before = hc.dataset_fingerprint(d)
        doc = json.loads((d / 'facts.json').read_text(encoding='utf-8'))
        doc[0]['value'] = 51690610947.5
        (d / 'facts.json').write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')
        self.assertNotEqual(before, hc.dataset_fingerprint(d))

    def test_seal_reports_changed_dataset(self):
        d = self._dataset()
        hc.append(self.audit, {'tool': 'a'})
        hc.seal(self.base)
        report = hc.status(self.base)
        self.assertEqual(report['overall'], 'pass')
        self.assertEqual(report['anchor']['datasets_sealed'], 1)
        self.assertEqual(report['anchor']['datasets_changed'], [])

        doc = json.loads((d / 'facts.json').read_text(encoding='utf-8'))
        doc[0]['page'] = 57
        (d / 'facts.json').write_text(json.dumps(doc, ensure_ascii=False), encoding='utf-8')

        report = hc.status(self.base)
        self.assertEqual(report['overall'], 'fail')
        self.assertIn('dataset_changed', report['reasons'])
        self.assertEqual(report['anchor']['datasets_changed'], ['600519/2025-12-31/2026-04-17'])


class EmptyTest(ChainTestBase):
    def test_empty_dir_is_empty_not_pass(self):
        report = hc.status(self.base)
        self.assertEqual(report['overall'], 'empty')
        self.assertEqual(report['chain']['checked'], 0)
        self.assertEqual(report['chain']['head'], hc.GENESIS)
        self.assertIsNone(report['anchor']['head_match'])


if __name__ == '__main__':
    unittest.main()
