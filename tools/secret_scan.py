#!/usr/bin/env python3
"""Block commits that contain secrets.

Runs from .githooks/pre-commit on the staged changes. Standard library only,
so it works on any machine without installing anything.

    python3 tools/secret_scan.py            scan what is staged for commit
    python3 tools/secret_scan.py FILE...    scan the given files

Exit code 1 means at least one finding. The secret itself is never printed.
"""
from __future__ import annotations

import math
import re
import subprocess
import sys
from pathlib import Path

# File names that must never be committed, whatever they contain.
FORBIDDEN_NAMES = re.compile(
    r"(^|/)(\.env(\.(?!example$)[^/]+)?|id_(rsa|ed25519|ecdsa)|[^/]+\.(pem|key|pfx|p12|kdbx))$"
)

# Known token shapes.
PATTERNS = [
    ("Anthropic API key", re.compile(r"sk-ant-[A-Za-z0-9_\-]{20,}")),
    ("API key (sk-...)", re.compile(r"\bsk-[A-Za-z0-9]{32,}\b")),
    ("Telegram bot token", re.compile(r"\b\d{8,10}:[A-Za-z0-9_\-]{35}\b")),
    ("GitHub token", re.compile(r"\b(ghp|gho|ghs|ghu|github_pat)_[A-Za-z0-9_]{30,}\b")),
    ("AWS access key", re.compile(r"\bAKIA[0-9A-Z]{16}\b")),
    ("Private key block", re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----")),
    ("Password in a URL", re.compile(r"[a-z][a-z0-9+.\-]*://[^/\s:@${}<>]+:[^/\s:@${}<>]{6,}@")),
]

# name = "value" where the name sounds secret and the value looks random.
ASSIGNMENT = re.compile(
    r"""(?ix)
    \b([a-z0-9_\-.]*(password|passwd|secret|token|api[_\-]?key|private[_\-]?key)[a-z0-9_\-.]*)
    \s*[:=]\s*
    ["']?([^\s"'#]{12,})["']?
    """
)
# Not secrets: placeholders, references to the environment, and code that
# computes a value (a function call) rather than containing one, and file paths.
PLACEHOLDER = re.compile(r"(?i)(change[_\-]?me|example|placeholder|your[_\-]|xxx|\$\{|<[^>]+>|^env\b|getenv|environ|\(|^/[a-z])")

ALLOW_MARK = "secret-scan: allow"


def entropy(text: str) -> float:
    if not text:
        return 0.0
    counts = {c: text.count(c) for c in set(text)}
    return -sum(n / len(text) * math.log2(n / len(text)) for n in counts.values())


def scan_line(line: str) -> str | None:
    """Return the kind of secret found on this line, or None."""
    if ALLOW_MARK in line:
        return None
    for kind, pattern in PATTERNS:
        if pattern.search(line):
            return kind
    match = ASSIGNMENT.search(line)
    if match:
        value = match.group(3)
        if not PLACEHOLDER.search(value) and entropy(value) >= 3.5:
            return f"Value that looks like a secret ({match.group(1)})"
    return None


def scan_text(path: str, text: str) -> list[str]:
    findings = []
    if FORBIDDEN_NAMES.search(path):
        findings.append(f"{path}: this kind of file must not be committed")
    for number, line in enumerate(text.splitlines(), 1):
        kind = scan_line(line)
        if kind:
            findings.append(f"{path}:{number}: {kind}")
    return findings


def staged_files() -> list[tuple[str, str]]:
    names = subprocess.run(
        ["git", "diff", "--cached", "--name-only", "--diff-filter=ACMR", "-z"],
        check=True, capture_output=True, text=True,
    ).stdout.split("\0")
    files = []
    for name in filter(None, names):
        blob = subprocess.run(["git", "show", f":{name}"], capture_output=True)
        if blob.returncode == 0 and b"\0" not in blob.stdout[:8000]:
            files.append((name, blob.stdout.decode("utf-8", "replace")))
        elif blob.returncode == 0:
            files.append((name, ""))  # binary: only the name is checked
    return files


def main(argv: list[str]) -> int:
    if argv:
        files = [(p, Path(p).read_text("utf-8", "replace")) for p in argv]
    else:
        files = staged_files()
    findings = [f for path, text in files for f in scan_text(path, text)]
    for finding in findings:
        print(f"SECRET SCAN: {finding}", file=sys.stderr)
    if findings:
        print(
            "Commit blocked. Move the value to .env. If this is a false alarm, "
            f"add the comment '{ALLOW_MARK}' on that line.",
            file=sys.stderr,
        )
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
