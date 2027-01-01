#!/usr/bin/env python3
"""Build packaged installers for Thoth Workbench.

Windows: self-contained NSIS installer with bundled Python runtime (no Python required on target).
Linux:   portable tar.gz installer with bundled Python runtime and install.sh.
macOS:   source/portable archive remains available via build_release.py (native .pkg deferred).

No model weights or optional PDF/voice binaries are bundled; first-run setup downloads those
with user consent. Output defaults outside the repository so release audit remains clean.
"""
import argparse
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
from pathlib import Path

sys.dont_write_bytecode = True
ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "tools"))
from build_release import iter_files, sha256, version  # noqa: E402

UA = {"User-Agent": "ThothWorkbench/1.0"}
INCLUDE_TOP = {"LICENSE", "NOTICE", "THIRD_PARTY_NOTICES.md", "README.md"}
INCLUDE_DIRS = ("bin", "thoth", "examples", "docs", "licenses", "tools")
PY_RUNTIME_MINOR = "3.12"


def collect_app_files():
    out = []
    for path, rel in iter_files():
        if rel.startswith("thoth/tests/"):
            continue
        if rel.startswith("packaging/") or rel.startswith(".github/"):
            continue
        if rel in INCLUDE_TOP or rel.split("/", 1)[0] in INCLUDE_DIRS:
            out.append((path, rel))
    return out


def copy_app(stage):
    for path, rel in collect_app_files():
        dst = stage / rel
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(path, dst)
    # Include the icon for shortcuts/metadata.
    icon_src = ROOT / "packaging" / "windows" / "thoth.ico"
    if icon_src.is_file():
        dst = stage / "packaging" / "windows" / "thoth.ico"
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(icon_src, dst)


def _download_file(url, dest, expected_sha=None, log=print):
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    if dest.is_file():
        if expected_sha and sha256(dest).lower() != expected_sha.lower():
            log(f"cached file checksum mismatch; re-downloading {dest.name}")
            dest.unlink()
        else:
            return dest
    tmp = dest.with_name(dest.name + ".part")
    log(f"downloading {url}")
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=180) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        last = 0
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if total and done - last > max(total // 20, 4_000_000):
                log(f"  {done // (1024 * 1024)} / {total // (1024 * 1024)} MB")
                last = done
    if expected_sha:
        actual = sha256(tmp).lower()
        if actual != expected_sha.lower():
            tmp.unlink(missing_ok=True)
            raise RuntimeError(f"checksum mismatch for {dest.name}")
    tmp.replace(dest)
    return dest


def fetch_python_runtime(target, cache_dir, log=print):
    api = "https://api.github.com/repos/astral-sh/python-build-standalone/releases/latest"
    req = urllib.request.Request(api, headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        rel = json.load(r)
    suffix = ("x86_64-pc-windows-msvc-install_only.tar.gz" if target == "windows"
              else "x86_64-unknown-linux-gnu-install_only.tar.gz")
    matches = [a for a in rel.get("assets", [])
               if a.get("name", "").startswith(f"cpython-{PY_RUNTIME_MINOR}.") and a["name"].endswith(suffix)]
    if not matches:
        raise RuntimeError(f"no portable Python {PY_RUNTIME_MINOR} asset found for {target}")
    asset = sorted(matches, key=lambda a: a["name"])[-1]
    digest = str(asset.get("digest") or "")
    if not digest.lower().startswith("sha256:"):
        raise RuntimeError(f"no published SHA-256 digest for {asset['name']}")
    expected = digest.split(":", 1)[1].strip().lower()
    cache_dir = Path(cache_dir).expanduser()
    cache_dir.mkdir(parents=True, exist_ok=True)
    archive = _download_file(asset["browser_download_url"], cache_dir / asset["name"], expected, log=log)
    log(f"using portable Python: {asset['name']}")
    return archive


def extract_runtime(archive, stage):
    runtime_root = stage / "runtime"
    runtime_root.mkdir(parents=True, exist_ok=True)
    with tarfile.open(archive, "r:gz") as tf:
        members = tf.getmembers()
        if len(members) > 50000:
            raise RuntimeError("portable Python archive has too many members")
        total = 0
        for m in members:
            if m.ischr() or m.isblk() or m.isfifo():
                raise RuntimeError("portable Python archive contains special files")
            name = m.name.replace("\\", "/")
            if name.startswith("/") or ".." in [p for p in name.split("/") if p]:
                raise RuntimeError("portable Python archive contains unsafe path")
            total += int(m.size or 0)
            if total > 1_500_000_000:
                raise RuntimeError("portable Python archive expands beyond size limit")
            if not (name == "python" or name.startswith("python/")):
                continue
            target = (runtime_root / Path(*[p for p in name.split("/") if p])).resolve()
            base = runtime_root.resolve()
            if target != base and base not in target.parents:
                raise RuntimeError("portable Python archive escapes runtime directory")
            if m.isdir():
                target.mkdir(parents=True, exist_ok=True)
            elif m.issym():
                link = m.linkname.replace("\\", "/")
                if link.startswith("/"):
                    raise RuntimeError("portable Python archive has absolute symlink")
                dest_link = (target.parent / link).resolve()
                if base not in dest_link.parents and dest_link != base:
                    raise RuntimeError("portable Python archive has escaping symlink")
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.exists() or target.is_symlink():
                    target.unlink()
                os.symlink(m.linkname, target)
            elif m.islnk():
                link = m.linkname.replace("\\", "/")
                if link.startswith("/") or ".." in [p for p in link.split("/") if p]:
                    raise RuntimeError("portable Python archive has unsafe hardlink")
                src_path = (runtime_root / Path(*[p for p in link.split("/") if p])).resolve()
                if src_path != base and base not in src_path.parents:
                    raise RuntimeError("portable Python archive hardlink escapes runtime directory")
                target.parent.mkdir(parents=True, exist_ok=True)
                if src_path.is_file():
                    try:
                        os.link(src_path, target)
                    except OSError:
                        shutil.copyfile(src_path, target)
            elif m.isfile():
                target.parent.mkdir(parents=True, exist_ok=True)
                src = tf.extractfile(m)
                if src is None:
                    continue
                with src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst)
                try:
                    target.chmod(m.mode & 0o777)
                except OSError:
                    pass
    if not (runtime_root / "python").is_dir():
        raise RuntimeError("portable Python archive did not contain python/ directory")


def build_windows(args, out_dir, ver, cache_dir):
    stage = Path(tempfile.mkdtemp(prefix="thoth-win-stage-"))
    try:
        copy_app(stage)
        archive = fetch_python_runtime("windows", cache_dir, log=print)
        extract_runtime(archive, stage)
        if not (stage / "runtime" / "python" / "python.exe").is_file():
            raise RuntimeError("Windows runtime missing runtime/python/python.exe")
        out_file = out_dir / f"Thoth-Workbench-Setup-v{ver}.exe"
        makensis = args.makensis or os.environ.get("MAKENSIS") or shutil.which("makensis")
        if not makensis:
            raise RuntimeError("makensis not found. Install NSIS or pass --makensis.")
        env = dict(os.environ)
        if args.nsis_dir:
            env["NSISDIR"] = str(Path(args.nsis_dir).resolve())
        cmd = [
            str(makensis), "-V2",
            f"-DAPP_VERSION={ver}",
            f"-DAPP_STAGE={stage}",
            f"-DOUTFILE={out_file}",
            str(ROOT / "packaging" / "windows" / "installer.nsi"),
        ]
        res = subprocess.run(cmd, env=env, capture_output=True, text=True, timeout=600)
        if res.returncode != 0:
            raise RuntimeError("makensis failed:\n" + (res.stdout + "\n" + res.stderr)[-3000:])
        if not out_file.is_file() or out_file.read_bytes()[:2] != b"MZ":
            raise RuntimeError("NSIS did not produce a valid Windows executable")
        print(f"  {out_file} ({out_file.stat().st_size / (1024 * 1024):.1f} MB)")
        return out_file
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def build_linux(args, out_dir, ver, cache_dir):
    stage = Path(tempfile.mkdtemp(prefix="thoth-linux-stage-"))
    try:
        app = stage / "thoth-workbench"
        app.mkdir()
        copy_app(app)
        archive = fetch_python_runtime("linux", cache_dir, log=print)
        extract_runtime(archive, app)
        py = app / "runtime" / "python" / "bin" / "python3"
        if not py.is_file():
            raise RuntimeError("Linux runtime missing runtime/python/bin/python3")
        install_src = ROOT / "packaging" / "linux" / "install.sh"
        shutil.copy2(install_src, app / "install.sh")
        (app / "install.sh").chmod(0o755)
        out_file = out_dir / f"Thoth-Workbench-Linux-x86_64-v{ver}.tar.gz"
        fixed_epoch = 1704067200
        import gzip
        with open(out_file, "wb") as raw:
            with gzip.GzipFile(filename="", mode="wb", fileobj=raw, mtime=0) as gz:
                with tarfile.open(fileobj=gz, mode="w") as tf:
                    for path in sorted(app.rglob("*")):
                        rel = path.relative_to(stage).as_posix()
                        info = tf.gettarinfo(str(path), arcname=rel)
                        info.uid = info.gid = 0
                        info.uname = info.gname = ""
                        info.mtime = fixed_epoch
                        if path.is_file():
                            with open(path, "rb") as f:
                                tf.addfile(info, f)
        print(f"  {out_file} ({out_file.stat().st_size / (1024 * 1024):.1f} MB)")
        return out_file
    finally:
        shutil.rmtree(stage, ignore_errors=True)


def main():
    ap = argparse.ArgumentParser(description="Build Thoth Workbench installers")
    ap.add_argument("--target", choices=["windows", "linux", "all"], default="all")
    ap.add_argument("--out-dir", default=str(ROOT.parent / "thoth-installers"))
    ap.add_argument("--cache-dir", default=str(Path.home() / ".cache" / "thoth-build"))
    ap.add_argument("--makensis")
    ap.add_argument("--nsis-dir")
    args = ap.parse_args()
    out_dir = Path(args.out_dir).expanduser().resolve()
    if out_dir == ROOT or ROOT in out_dir.parents:
        print("error: --out-dir must be outside the repository")
        return 2
    # Run release audit before packaging.
    from release_audit import audit
    errors, scanned = audit(ROOT)
    if errors:
        print(f"release audit FAILED with {len(errors)} issue(s):")
        for e in errors[:20]:
            print(" -", e)
        return 1
    print(f"release audit OK ({scanned} files)")
    out_dir.mkdir(parents=True, exist_ok=True)
    ver = version()
    targets = ["windows", "linux"] if args.target == "all" else [args.target]
    outputs = []
    if "windows" in targets:
        print("Building Windows installer...")
        outputs.append(build_windows(args, out_dir, ver, args.cache_dir))
    if "linux" in targets:
        print("Building Linux installer...")
        outputs.append(build_linux(args, out_dir, ver, args.cache_dir))
    sums = out_dir / "SHA256SUMS.txt"
    lines = [f"{sha256(p)}  {p.name}" for p in outputs]
    sums.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("built:")
    for line in lines:
        print("  " + line)
    print(f"  {sums}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
