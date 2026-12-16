"""Exercise actual diagnostic redirection in isolated OS subprocesses."""
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]


class WorkerIOTests(unittest.TestCase):
    def run_child(self, code, *flags):
        return subprocess.run([sys.executable, "-I", *flags, "-u", "-c", code],
                              capture_output=True, timeout=10)

    def test_legacy_encoding_reproduces_reported_failure(self):
        child = self.run_child("import sys; sys.stdout.reconfigure(encoding='cp1252', errors='strict'); print('\\u2714')")
        self.assertNotEqual(child.returncode, 0)
        self.assertIn(b"UnicodeEncodeError", child.stderr)

    def test_utf8_diagnostics_leave_binary_protocol_intact(self):
        helper = str(ROOT / "controllers" / "worker_io.py")
        code = f'''import os, runpy, sys
sys.stdout.reconfigure(encoding='cp1252', errors='strict')
sys.stderr.reconfigure(encoding='cp1252', errors='strict')
with runpy.run_path({helper!r})['protocol_output']() as output:
    print('\\u2714 ReasoningCache initialized')
    print('\\u2550 Planning Agent', file=sys.stderr)
    os.write(1, b'native diagnostic\\n')
    print('escaped surrogate: \\ud800', file=sys.stderr)
    output.write(b'{{"status":"ready"}}\\n')
'''
        child = self.run_child(code, "-X", "utf8")
        self.assertEqual(child.returncode, 0, child.stderr)
        self.assertEqual(child.stdout, b'{"status":"ready"}\n')
        self.assertIn("✔ ReasoningCache initialized".encode(), child.stderr)
        self.assertIn("═ Planning Agent".encode(), child.stderr)
        self.assertIn(b"native diagnostic", child.stderr)
        self.assertIn(b"\\ud800", child.stderr)

    def test_utf8_mode_is_explicit_under_isolation(self):
        child = self.run_child("import sys; assert sys.flags.utf8_mode == 1; print('\\u2714')", "-X", "utf8")
        self.assertEqual(child.returncode, 0, child.stderr)
        self.assertEqual(child.stdout.strip(), "✔".encode())


if __name__ == "__main__":
    unittest.main()
