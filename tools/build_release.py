#!/usr/bin/env python3
"""Build source release archives for Thoth Workbench.

Writes a timestamp-free tar.gz and zip (with a top-level thoth-workbench/ folder) plus
SHA256SUMS.txt into an output directory outside the repository by default so the release audit
continues to see a clean tree.
"""
import argparse
import gzip
import hashlib
import os
import re
import stat
import subprocess
import sys
import tarfile
import zipfile
from pathlib import Path

sys.dont_write_bytecode = True

ROOT = Path(__file__).resolve().parent.parent
SKIP_DIRS = {".git", "__pycache__", ".mypy_cache", ".pytest_cache", "node_modules",
             ".venv", "venv", "dist", "build"}
SKIP_FILES = {".DS_Store", "Thumbs.db"}


def version():
    text = (ROOT / "thoth" / "server" / "thothd.py").read_text(encoding="utf-8")
    m = re.search(r'^VERSION\s*=\s*"([^"]+)"', text, re.M)
    return m.group(1) if m else "0.0.0"


def iter_files():
    names = None
    if (ROOT / ".git").is_dir():
        cp = subprocess.run(
            ["git", "-C", str(ROOT), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
            capture_output=True,
        )
        if cp.returncode == 0:
            names = [n for n in cp.stdout.decode("utf-8", "replace").split("\0") if n]
    if names is not None:
        pairs = [(ROOT / name, name) for name in sorted(set(names))]
    else:
        pairs = []
        for path in sorted(ROOT.rglob("*")):
            rel = path.relative_to(ROOT)
            pairs.append((path, rel.as_posix()))
    for path, rel_name in pairs:
        rel = Path(rel_name)
        if any(part in SKIP_DIRS for part in rel.parts):
            continue
        if not path.is_file():
            continue
        if path.name in SKIP_FILES or path.suffix in (".pyc", ".pyo"):
            continue
        yield path, rel.as_posix()


def sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def main():
    ap = argparse.ArgumentParser(description="Build Thoth Workbench source release archives")
    default_out = ROOT.parent / "thoth-workbench-release"
    ap.add_argument("--out-dir", default=str(default_out))
    ap.add_argument("--skip-audit", action="store_true")
    args = ap.parse_args()

    out_dir = Path(args.out_dir).expanduser().resolve()
    if ROOT in out_dir.parents or out_dir == ROOT:
        print("error: --out-dir must be outside the repository (release archives are excluded by audit)")
        return 2
    if not args.skip_audit:
        sys.path.insert(0, str(ROOT / "tools"))
        from release_audit import audit
        errors, scanned = audit(ROOT)
        if errors:
            print(f"release audit FAILED with {len(errors)} issue(s):")
            for e in errors[:30]:
                print(" -", e)
            return 1
        print(f"release audit OK ({scanned} files)")

    ver = version()
    out_dir.mkdir(parents=True, exist_ok=True)
    tar_path = out_dir / f"thoth-workbench-v{ver}.tar.gz"
    zip_path = out_dir / f"thoth-workbench-v{ver}.zip"
    files = list(iter_files())
    top = "thoth-workbench"

    fixed_epoch = 1704067200  # 2024-01-01 UTC for reproducible archives
    with open(tar_path, "wb") as raw:
        with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz:
            with tarfile.open(fileobj=gz, mode="w") as tf:
                for path, rel in files:
                    info = tf.gettarinfo(str(path), arcname=f"{top}/{rel}")
                    info.uid = info.gid = 0
                    info.uname = info.gname = ""
                    info.mtime = fixed_epoch
                    with open(path, "rb") as f:
                        tf.addfile(info, f)
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as zf:
        for path, rel in files:
            info = zipfile.ZipInfo(f"{top}/{rel}", date_time=(2024, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            mode = path.stat().st_mode & 0o777
            info.external_attr = (stat.S_IFREG | mode) << 16
            with open(path, "rb") as f:
                zf.writestr(info, f.read())

    sums = out_dir / "SHA256SUMS.txt"
    lines = [f"{sha256(tar_path)}  {tar_path.name}", f"{sha256(zip_path)}  {zip_path.name}"]
    sums.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"built {len(files)} files · version {ver}")
    print(f"  {tar_path}")
    print(f"  {zip_path}")
    print(f"  {sums}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
