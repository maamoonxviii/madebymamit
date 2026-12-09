"""Acceptance test for step 1: a commit containing a key is blocked."""
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
import secret_scan  # noqa: E402

# Built at run time so this file holds no secret-shaped text itself.
FAKE_ANTHROPIC = "sk-ant-" + "api03-" + "A1b2C3d4E5f6G7h8I9j0K1l2M3n4"
FAKE_TELEGRAM = "123456789:" + "AAH" + "x" * 16 + "Zq9" + "k" * 13
FAKE_KEY_BLOCK = "-----BEGIN OPENSSH " + "PRIVATE KEY-----"
FAKE_PASSWORD = "DB_PASSWORD=" + "q8Zr2mVx7LpN4tKc"


class ScanLine(unittest.TestCase):
    def test_finds_known_tokens(self):
        self.assertEqual(secret_scan.scan_line(f"key = {FAKE_ANTHROPIC}"), "Anthropic API key")
        self.assertEqual(secret_scan.scan_line(FAKE_TELEGRAM), "Telegram bot token")
        self.assertEqual(secret_scan.scan_line(FAKE_KEY_BLOCK), "Private key block")

    def test_finds_password_assignment_and_url(self):
        self.assertIsNotNone(secret_scan.scan_line(FAKE_PASSWORD))
        self.assertIsNotNone(secret_scan.scan_line("postgres://lab:" + "s3cretPass9@db/lab"))

    def test_lets_placeholders_and_references_through(self):
        for line in (
            "DB_PASSWORD=change-me-please",
            "DB_PASSWORD=${DB_PASSWORD}",
            'password = os.environ["DB_PASSWORD"]',
            "postgres://lab:${DB_PASSWORD}@db/lab",
            "ANTHROPIC_API_KEY=",
            "token_budget_per_day = 100000",
            "token = secrets.token_urlsafe(32)",
            "SECRETS=/etc/companylab",
            "old_token = flows.sign(KEY, run2, kind, other, int(time.time()) - 5)",
        ):
            self.assertIsNone(secret_scan.scan_line(line), line)

    def test_forbidden_file_names(self):
        self.assertTrue(secret_scan.scan_text(".env", ""))
        self.assertTrue(secret_scan.scan_text("deploy/.env.production", ""))
        self.assertTrue(secret_scan.scan_text("keys/server.pem", ""))
        self.assertFalse(secret_scan.scan_text(".env.example", "A=\n"))


class RealCommit(unittest.TestCase):
    """The hook, installed in a throwaway repo, refuses the commit."""

    def git(self, repo, *args):
        return subprocess.run(
            ["git", "-c", "user.name=t", "-c", "user.email=t@example.invalid", *args],
            cwd=repo, capture_output=True, text=True,
        )

    def test_commit_with_key_is_blocked_and_clean_commit_passes(self):
        with tempfile.TemporaryDirectory() as repo:
            self.git(repo, "init", "-q")
            hooks = Path(repo, "hooks")
            hooks.mkdir()
            hook = hooks / "pre-commit"
            hook.write_text(f"#!/bin/sh\nexec python3 {ROOT / 'tools' / 'secret_scan.py'}\n")
            hook.chmod(0o755)
            self.git(repo, "config", "core.hooksPath", "hooks")

            Path(repo, "ok.txt").write_text("nothing to see\n")
            self.git(repo, "add", "ok.txt")
            self.assertEqual(self.git(repo, "commit", "-qm", "clean").returncode, 0)

            Path(repo, "settings.py").write_text(f'KEY = "{FAKE_ANTHROPIC}"\n')
            self.git(repo, "add", "settings.py")
            blocked = self.git(repo, "commit", "-qm", "leak")
            self.assertNotEqual(blocked.returncode, 0)
            self.assertIn("settings.py:1", blocked.stderr)
            self.assertNotIn(FAKE_ANTHROPIC, blocked.stderr + blocked.stdout)


if __name__ == "__main__":
    unittest.main()
