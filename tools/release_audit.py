#!/usr/bin/env python3
"""Audit the public tree for private data, large binaries, or disallowed terms.

Usage:
  python3 tools/release_audit.py [--root DIR] [--denylist FILE]

The optional denylist file has one regex per line (blank lines and # comments ignored).
The private release workspace passes its own denylist; this public script ships only generic
PII/secret/binary checks.
"""
import argparse
import re
import sys
from pathlib import Path

TEXT_EXTS = {
    ".py", ".md", ".txt", ".json", ".js", ".css", ".html", ".svg", ".webmanifest",
    ".sh", ".ps1", ".cmd", ".bat", ".yml", ".yaml", ".toml", ".cfg", ".ini",
    ".sty", ".tex", ".gitignore", ".gitattributes", ".nsi", ".desktop",
}
BINARY_EXTS = {".png", ".ttf", ".otf", ".jpg", ".jpeg", ".ico", ".woff", ".woff2"}
FORBIDDEN_EXTS = {
    ".gguf", ".pdf", ".epub", ".docx", ".zip", ".gz", ".bz2", ".xz", ".7z",
    ".db", ".sqlite", ".sqlite3", ".wav", ".mp3", ".mp4", ".mov", ".env",
    ".pyc", ".pyo", ".pem", ".key", ".p12",
}
FORBIDDEN_NAMES = {
    "__pycache__", ".git", ".obsidian", ".stversions", "vault-live",
    "library-inbox", ".venv", "venv", "node_modules",
}
REQUIRED = [
    "LICENSE", "NOTICE", "README.md", "PLAN.md", "THIRD_PARTY_NOTICES.md",
    "docs/LICENSE-CONTENT.md", "licenses/CC-BY-NC-SA-4.0.txt",
]
GENERIC_PATTERNS = [
    (r"/media/[A-Za-z0-9_.-]+/", "absolute personal media path"),
    (r"/home/[A-Za-z0-9_.-]+/", "absolute home path"),
    (r"/Users/[A-Za-z0-9_.-]+/", "absolute macOS home path"),
    (r"/sdcard/", "Android shared-storage path"),
    (r"/data/data/com\.termux", "Termux data path"),
    (r"(?<![A-Za-z])[A-Za-z]:\\[A-Za-z0-9_. -]", "absolute Windows drive path"),
    (r"\\\\[A-Za-z0-9_.-]+\\(?!\\)[A-Za-z0-9_.$-]+", "absolute UNC network path"),
    (r"-----BEGIN [A-Z ]*PRIVATE KEY-----", "private key"),
    (r"(?i)(?:api[_-]?key|secret|password)\s*[:=]\s*['\"]?[A-Za-z0-9_\-]{24,}", "possible secret"),
]
MAX_BINARY_BYTES = 8 * 1024 * 1024


def audit(root: Path, denylist=None):
    errors = []
    for rel in REQUIRED:
        if not (root / rel).is_file():
            errors.append(f"missing required file: {rel}")
    deny = []
    if denylist:
        for raw in denylist.read_text(encoding="utf-8").splitlines():
            line = raw.strip()
            if not line or line.startswith("#"):
                continue
            try:
                deny.append((line, re.compile(line, re.I)))
            except re.error as e:
                errors.append(f"bad denylist regex {line!r}: {e}")
    patterns = [(name, re.compile(pat)) for pat, name in GENERIC_PATTERNS] + deny
    scanned = 0
    for path in sorted(root.rglob("*")):
        parts = path.relative_to(root).parts
        if ".git" in parts:
            continue
        rel = path.relative_to(root).as_posix()
        if any(part in FORBIDDEN_NAMES for part in parts):
            errors.append(f"forbidden path: {rel}")
            continue
        if not path.is_file():
            continue
        suffix = path.suffix.lower()
        if suffix in FORBIDDEN_EXTS or path.name == ".env":
            errors.append(f"forbidden file type: {rel}")
            continue
        size = path.stat().st_size
        if suffix in BINARY_EXTS:
            if size > MAX_BINARY_BYTES:
                errors.append(f"binary too large ({size} bytes): {rel}")
            scanned += 1
            continue
        if suffix not in TEXT_EXTS and path.name not in (".gitignore", "LICENSE", "NOTICE", "thoth"):
            errors.append(f"unexpected file type: {rel}")
            continue
        if size > 2 * 1024 * 1024:
            errors.append(f"text file unexpectedly large ({size} bytes): {rel}")
        try:
            text = path.read_text(encoding="utf-8", errors="replace")
        except OSError as e:
            errors.append(f"cannot read {rel}: {e}")
            continue
        if rel == "tools/release_audit.py":
            scanned += 1
            continue
        for name, pat in patterns:
            for m in pat.finditer(text):
                line_no = text.count("\n", 0, m.start()) + 1
                snippet = text[max(0, m.start() - 30):m.end() + 30].replace("\n", " ")
                errors.append(f"{rel}:{line_no}: {name}: {snippet!r}")
                break
        scanned += 1
    return errors, scanned


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--root", default=str(Path(__file__).resolve().parent.parent))
    ap.add_argument("--denylist", default=None)
    args = ap.parse_args()
    root = Path(args.root).resolve()
    denylist = Path(args.denylist).resolve() if args.denylist else None
    errors, scanned = audit(root, denylist)
    print(f"release audit: scanned {scanned} files under {root}")
    if errors:
        print(f"FAILED: {len(errors)} issue(s)")
        for e in errors[:200]:
            print(" -", e)
        return 1
    print("OK: no disallowed files or patterns found")
    return 0


if __name__ == "__main__":
    sys.exit(main())
