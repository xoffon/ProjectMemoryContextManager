"""Installed-wheel demo and compatibility verification helpers."""

import os
from pathlib import Path
import subprocess
import sys
import unittest


class InstalledLifecycleTest(unittest.TestCase):
    @unittest.skipUnless(os.environ.get("PMCM_INSTALLED_CLI"), "Requires the isolated installed PMCM wheel")
    def test_installed_demo(self):
        root = Path(__file__).resolve().parents[1]
        result = subprocess.run(
            [sys.executable, "-B", str(root / "examples/demo.py"), "--cli", os.environ["PMCM_INSTALLED_CLI"]],
            capture_output=True, text=True, timeout=90, cwd=root,
        )
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn('"task_status": "VERIFIED"', result.stdout)
        self.assertIn('"restored": "Recovered inventory"', result.stdout)
