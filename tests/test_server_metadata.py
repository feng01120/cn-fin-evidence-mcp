# -*- coding: utf-8 -*-
"""MCP 初始化元数据：serverInfo.version 必须是包版本，不能回落到 MCP SDK 版本。"""

import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

import fin_evidence
import fin_evidence.server as srv


def _project_version():
    text = (ROOT / 'pyproject.toml').read_text(encoding='utf-8')
    project = text.split('[project]', 1)[1].split('\n[', 1)[0]
    match = re.search(r'^version\s*=\s*"([^"]+)"', project, flags=re.MULTILINE)
    if not match:
        raise AssertionError('pyproject.toml 缺少 project.version')
    return match.group(1)


class TestServerMetadata(unittest.TestCase):
    def test_package_version_matches_pyproject(self):
        self.assertEqual(fin_evidence.__version__, _project_version())

    def test_mcp_initialize_uses_package_version(self):
        options = srv.mcp._mcp_server.create_initialization_options()
        self.assertEqual(options.server_name, 'cn-fin-evidence')
        self.assertEqual(options.server_version, fin_evidence.__version__)


if __name__ == '__main__':
    unittest.main()
