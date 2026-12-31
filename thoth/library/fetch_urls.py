#!/usr/bin/env python3
"""Optional curated-URL fetcher for the PC library inbox.

Reads a text file with one entry per line:
    <direct-url> [collection] [# comment]

Example:
    https://example.org/srd.pdf ttrpg

Downloads into <inbox>/<collection>/<filename>. Existing files are skipped.
Only direct, known-good URLs should go in the list; run ingest.py afterwards.
"""
import argparse
import re
import sys
import urllib.parse
import urllib.request

MAX_DOWNLOAD_BYTES = 512 * 1024 * 1024
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent


def safe_name(url, headers=None):
    path = urllib.parse.urlparse(url).path
    name = Path(path).name or "download.pdf"
    if "." not in name:
        ctype = (headers or {}).get("Content-Type", "")
        if "pdf" in ctype:
            name += ".pdf"
        elif "epub" in ctype:
            name += ".epub"
        else:
            name += ".bin"
    name = re.sub(r"[^A-Za-z0-9._-]+", "-", name).lstrip(".")
    if not name or name in (".", ".."):
        name = "download.bin"
    return name


def fetch(list_file, inbox):
    inbox = Path(inbox).expanduser().resolve()
    entries = []
    for raw in Path(list_file).read_text(encoding="utf-8").splitlines():
        line = raw.split("#", 1)[0].strip()
        if not line:
            continue
        parts = line.split()
        url = parts[0]
        collection = re.sub(r"[^a-z0-9-]+", "-", (parts[1] if len(parts) > 1 else "reference").lower()).strip("-") or "reference"
        entries.append((url, collection))
    results = []
    for url, collection in entries:
        dest_dir = inbox / collection
        dest_dir.mkdir(parents=True, exist_ok=True)
        parsed = urllib.parse.urlparse(url)
        if parsed.scheme.lower() not in ("http", "https") or not parsed.netloc:
            results.append({"url": url, "status": "error", "error": "only http/https URLs are allowed"})
            continue
        req = urllib.request.Request(url, headers={"User-Agent": "ThothLibrary/1.0"})
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                name = safe_name(url, r.headers)
                target = dest_dir / name
                if target.exists() and target.stat().st_size > 0:
                    results.append({"url": url, "status": "exists", "path": str(target)})
                    continue
                tmp = target.with_suffix(target.suffix + ".part")
                total = 0
                with open(tmp, "wb") as f:
                    while True:
                        chunk = r.read(1 << 16)
                        if not chunk:
                            break
                        total += len(chunk)
                        if total > MAX_DOWNLOAD_BYTES:
                            raise RuntimeError("download exceeds size limit")
                        f.write(chunk)
                tmp.replace(target)
                results.append({"url": url, "status": "downloaded", "path": str(target), "bytes": target.stat().st_size})
        except Exception as e:
            try:
                if 'tmp' in locals() and tmp.exists():
                    tmp.unlink()
            except Exception:
                pass
            results.append({"url": url, "status": "error", "error": str(e)})
    return results


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("list", help="file of direct URLs")
    ap.add_argument("--inbox", default=str(ROOT / "library-inbox"))
    args = ap.parse_args()
    for r in fetch(args.list, args.inbox):
        print(r)


if __name__ == "__main__":
    main()
