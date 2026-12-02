# -*- coding: utf-8 -*-
"""证据源全量复核器的回归测试：通过、篡改、缺 PDF 与只读。"""
import contextlib
import hashlib
import importlib.util
import io
import json
import shutil
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'check_evidence_sources', ROOT / 'scripts' / 'check_evidence_sources.py')
check_evidence_sources = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(check_evidence_sources)

SOURCE_DATASET = ROOT / 'data' / '600519' / '2025-12-31' / '2026-04-17'
SOURCE_PDF = ROOT / 'data' / 'raw' / '600519_2025.pdf'
DATASET_REL = '600519/2025-12-31/2026-04-17'


def run_checker(base: Path, report: Path):
    output = io.StringIO()
    with contextlib.redirect_stdout(output):
        code = check_evidence_sources.main(['--data', str(base), '--report', str(report)])
    return code, json.loads(output.getvalue())


class TestCheckEvidenceSources(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root = Path(self.tmp.name)
        self.base = self.root / 'data'
        self.dataset = self.base / DATASET_REL
        shutil.copytree(SOURCE_DATASET, self.dataset)
        (self.base / 'raw').mkdir()
        shutil.copy2(SOURCE_PDF, self.base / 'raw' / SOURCE_PDF.name)
        self.report = self.root / 'evidence_source_report.json'

    def facts(self):
        return json.loads((self.dataset / 'facts.json').read_text(encoding='utf-8'))

    def write_facts(self, facts):
        (self.dataset / 'facts.json').write_text(
            json.dumps(facts, ensure_ascii=False, indent=2) + '\n', encoding='utf-8')

    def test_complete_dataset_passes_with_counts_and_path_free_report(self):
        code, result = run_checker(self.base, self.report)
        self.assertEqual(code, 0)
        self.assertEqual(result['status'], 'pass')
        self.assertEqual(result['datasets'], 1)
        self.assertEqual(result['facts_checked'], 34)
        self.assertEqual(result['rows_checked'], 127)
        self.assertEqual(result['failure_count'], 0)
        self.assertEqual(result['failures'], [])
        report_text = self.report.read_text(encoding='utf-8')
        self.assertNotIn(str(self.root), report_text)
        self.assertEqual(json.loads(report_text), result)

    def test_snippet_tamper_reports_evidence_id(self):
        facts = self.facts()
        target = facts[0]
        target['snippet'] = '该段原文不在任何年报页面'
        self.write_facts(facts)
        code, result = run_checker(self.base, self.report)
        self.assertEqual(code, 1)
        self.assertEqual(result['status'], 'fail')
        snippet_failures = [item for item in result['failures']
                            if item['check'] == 'SNIPPET_NOT_ON_PAGE']
        self.assertEqual(snippet_failures[0]['target'], target['evidence_id'])
        self.assertEqual(snippet_failures[0]['dataset'], DATASET_REL)

    def test_source_hash_mismatch_reports_dataset(self):
        meta_path = self.dataset / 'meta.json'
        meta = json.loads(meta_path.read_text(encoding='utf-8'))
        meta['source_sha256'] = '0' * 64
        meta_path.write_text(json.dumps(meta, ensure_ascii=False, indent=2) + '\n',
                             encoding='utf-8')
        code, result = run_checker(self.base, self.report)
        self.assertEqual(code, 1)
        failures = [item for item in result['failures']
                    if item['check'] == 'SOURCE_SHA256_MISMATCH']
        self.assertEqual(len(failures), 1)
        self.assertEqual(failures[0]['dataset'], DATASET_REL)

    def test_missing_pdf_is_reported_without_crash(self):
        (self.base / 'raw' / SOURCE_PDF.name).unlink()
        code, result = run_checker(self.base, self.report)
        self.assertEqual(code, 1)
        failures = [item for item in result['failures']
                    if item['check'] == 'PDF_MISSING']
        self.assertEqual(failures[0]['target'], SOURCE_PDF.name)
        self.assertEqual(failures[0]['dataset'], DATASET_REL)

    def test_checker_does_not_modify_dataset_or_pdf(self):
        before = {
            path.relative_to(self.base).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in self.base.rglob('*') if path.is_file()
        }
        code, result = run_checker(self.base, self.report)
        after = {
            path.relative_to(self.base).as_posix(): hashlib.sha256(path.read_bytes()).hexdigest()
            for path in self.base.rglob('*') if path.is_file()
        }
        self.assertEqual(code, 0, result)
        self.assertEqual(before, after)
        self.assertTrue(self.report.is_file())


if __name__ == '__main__':
    unittest.main()
