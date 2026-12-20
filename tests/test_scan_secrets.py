from __future__ import annotations

import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SCRIPTS = str(ROOT / "scripts")
if SCRIPTS not in sys.path:
    sys.path.insert(0, SCRIPTS)

import scan_secrets as ss

SECRET_LINE = 'api_key = "0123456789abcdef0123"'  # secret-scan-ignore
PRIVATE_KEY_HEADER = "-----BEGIN " + "RSA PRIVATE KEY-----"
SCRIPT = str(ROOT / "scripts" / "scan_secrets.py")


class ScanSecretsTests(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.root = Path(self._tmp.name)

    def tearDown(self):
        self._tmp.cleanup()

    def write(self, name, text):
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
        return path

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, SCRIPT, *args, "--no-gitleaks"],
            capture_output=True,
            text=True,
        )

    def test_clean_directory_exits_zero(self):
        self.write("readme.md", "nothing sensitive here\n")
        proc = self.run_cli(str(self.root))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)
        self.assertIn("0 findings", proc.stdout)

    def test_generic_assignment_is_reported_with_path_and_line(self):
        self.write("config/app.py", "line one\n" + SECRET_LINE + "\n")
        proc = self.run_cli(str(self.root))
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("generic-assignment", proc.stdout)
        self.assertIn("config/app.py:2", proc.stdout.replace("\\", "/"))

    def test_output_never_contains_the_full_secret(self):
        self.write("app.env", SECRET_LINE + "\n")
        proc = self.run_cli(str(self.root))
        self.assertNotIn("0123456789abcdef0123", proc.stdout)
        self.assertIn("0123", proc.stdout)

    def test_inline_ignore_marker_suppresses_the_line(self):
        self.write("app.env", SECRET_LINE + "  # secret-scan-ignore\n")
        proc = self.run_cli(str(self.root))
        self.assertEqual(proc.returncode, 0, proc.stdout + proc.stderr)

    def test_private_key_header_is_detected(self):
        self.write("id_rsa", PRIVATE_KEY_HEADER + "\nnot-a-real-key\n")
        proc = self.run_cli(str(self.root))
        self.assertEqual(proc.returncode, 1, proc.stdout + proc.stderr)
        self.assertIn("private-key", proc.stdout)

    def test_binary_file_is_skipped(self):
        (self.root / "blob.bin").write_bytes(b"\x00\x01\x02" + SECRET_LINE.encode("utf-8"))
        proc = self.run_cli(str(self.root), "--json")
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["findings"], [])
        self.assertEqual(payload["skipped"].get("binary"), 1)
        self.assertEqual(payload["exit_code"], 2)

    def test_large_file_is_skipped(self):
        self.write("big.txt", SECRET_LINE + "\n" + "x" * 4096)
        proc = self.run_cli(str(self.root), "--max-file-size", "16", "--json")
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["findings"], [])
        self.assertEqual(payload["skipped"].get("too-large"), 1)

    def test_missing_path_exits_two(self):
        proc = self.run_cli(str(self.root / "nope"))
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)

    def test_empty_directory_exits_two(self):
        proc = self.run_cli(str(self.root))
        self.assertEqual(proc.returncode, 2, proc.stdout + proc.stderr)

    def test_json_payload_has_schema_and_tool_version(self):
        self.write("app.env", SECRET_LINE + "\n")
        proc = self.run_cli(str(self.root), "--json")
        payload = json.loads(proc.stdout)
        self.assertEqual(payload["schema_version"], ss.SCHEMA_VERSION)
        self.assertEqual(payload["tool"]["name"], "scan_secrets")
        self.assertEqual(payload["tool"]["version"], ss.TOOL_VERSION)
        self.assertEqual(payload["exit_code"], 1)
        self.assertFalse(payload["ok"])
        self.assertTrue(payload["engines"]["builtin"])
        self.assertFalse(payload["engines"]["gitleaks"]["used"])

    def test_scanner_does_not_report_itself(self):
        proc = self.run_cli(SCRIPTS, "--json")
        payload = json.loads(proc.stdout)
        self.assertEqual(
            [f for f in payload["findings"] if f["path"].endswith("scan_secrets.py")], []
        )

    def test_redaction_masks_the_middle(self):
        self.assertEqual(ss.redact("0123456789abcdef0123"), "0123" + "*" * 14 + "23")
        self.assertEqual(ss.redact("short"), "sh" + "***")


if __name__ == "__main__":
    unittest.main()
