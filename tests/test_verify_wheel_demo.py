# -*- coding: utf-8 -*-
"""wheel stdio 冒烟的纯函数断言测试。"""

import importlib.util
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location(
    'verify_wheel_demo', ROOT / 'scripts' / 'verify_wheel_demo.py')
verify_wheel_demo = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(verify_wheel_demo)


class TestVerifyWheelDemo(unittest.TestCase):
    def test_server_info_must_match_package_version(self):
        info = {'name': 'cn-fin-evidence', 'version': '0.2.4'}
        self.assertEqual(
            verify_wheel_demo.check_server_info(info, '0.2.4'), '0.2.4')
        for bad in (
            {'name': 'cn-fin-evidence', 'version': '1.30.0'},
            {'name': 'other', 'version': '0.2.4'},
        ):
            with self.subTest(info=bad):
                with self.assertRaises(verify_wheel_demo.WheelCheckError):
                    verify_wheel_demo.check_server_info(bad, '0.2.4')

    def test_tool_list_must_be_exactly_eight(self):
        tools = [{'name': name} for name in verify_wheel_demo.EXPECTED_TOOLS]
        self.assertEqual(len(verify_wheel_demo.check_tools(tools)), 8)
        for bad in (
            tools[:-1],
            tools + [{'name': 'extra_tool'}],
            tools + [{'name': tools[0]['name']}],
        ):
            with self.subTest(count=len(bad)):
                with self.assertRaises(verify_wheel_demo.WheelCheckError):
                    verify_wheel_demo.check_tools(bad)

    def test_restatement_payload_requires_verified_warning_and_page(self):
        payload = {
            'data': {'verdict': 'restatement_match'},
            'evidence': [{'page': 148}],
            'meta': {'reviewed_restatement': True},
            'quality': {'status': 'warning'},
        }
        self.assertEqual(
            verify_wheel_demo.check_restatement(payload)['verdict'],
            'restatement_match')
        for field, value in (
            ('data', {'verdict': 'mismatch'}),
            ('evidence', [{'page': 147}]),
            ('quality', {'status': 'pass'}),
            ('meta', {'reviewed_restatement': False}),
        ):
            broken = dict(payload)
            broken[field] = value
            with self.subTest(field=field):
                with self.assertRaises(verify_wheel_demo.WheelCheckError):
                    verify_wheel_demo.check_restatement(broken)

    def test_dataset_path_must_stay_inside_installed_demo(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            demo_root = tmp / 'venv' / 'site-packages' / 'fin_evidence' / 'demo_data'
            raw_root = tmp / 'repo' / 'data' / 'raw'
            good = verify_wheel_demo.check_demo_dataset_path(
                demo_root / '601088' / '2025-12-31' / '2026-03-31',
                demo_root, raw_root)
            self.assertTrue(str(good).startswith(str(demo_root.resolve())))
            for bad in (raw_root / '601088_2025.pdf', tmp / 'elsewhere'):
                with self.subTest(path=bad):
                    with self.assertRaises(verify_wheel_demo.WheelCheckError):
                        verify_wheel_demo.check_demo_dataset_path(
                            bad, demo_root, raw_root)

    def test_raw_read_log_only_reports_data_raw(self):
        with tempfile.TemporaryDirectory() as td:
            tmp = Path(td)
            raw_root = tmp / 'repo' / 'data' / 'raw'
            log = tmp / 'raw_reads.log'
            log.write_text(
                str(raw_root / '601088_2025.pdf') + '\n'
                + str(tmp / 'demo' / 'facts.json') + '\n',
                encoding='utf-8',
            )
            violations = verify_wheel_demo.read_raw_reads(log, raw_root)
            self.assertEqual(violations, [str((raw_root / '601088_2025.pdf').resolve())])
            self.assertEqual(verify_wheel_demo.read_raw_reads(tmp / 'missing.log', raw_root), [])


if __name__ == '__main__':
    unittest.main()
