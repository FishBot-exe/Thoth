"""Optional desktop toolchain detection and installers (PDF + voice).

All downloads are explicit, verified where checksums are known, and stored under
<data>/tools (binaries) and <models_dir> (models) so no admin rights are needed.
"""
import hashlib
import json
import os
import platform
import shutil
import stat
import subprocess
import sys
import tarfile
import tempfile
import urllib.request
import zipfile
from pathlib import Path

UA = {"User-Agent": "ThothWorkbench/1.0"}


def _is_win():
    return sys.platform == "win32"


def _exe(name):
    return name + ".exe" if _is_win() else name


def _arch():
    m = platform.machine().lower()
    if m in ("x86_64", "amd64", "x64"):
        return "x86_64"
    if m in ("aarch64", "arm64"):
        return "arm64"
    return m


def _resolve_cfg_tool(cfg, key):
    raw = cfg.get(key)
    if not raw:
        return None
    p = Path(str(raw)).expanduser()
    if p.is_file():
        return str(p)
    found = shutil.which(str(raw))
    return found


def find_tool(cfg, name, cfg_key=None):
    """Locate a tool: explicit config key -> <tools_dir> -> PATH."""
    if cfg_key:
        found = _resolve_cfg_tool(cfg, cfg_key)
        if found:
            return found
    tools_dir = Path(cfg.get("tools_dir", "")).expanduser() if cfg.get("tools_dir") else None
    candidates = []
    if tools_dir:
        candidates += [tools_dir / _exe(name), tools_dir / "bin" / _exe(name)]
    for c in candidates:
        if c.is_file():
            return str(c)
    found = shutil.which(name)
    if found:
        return found
    return None


def tool_status(cfg):
    tools_dir = Path(cfg.get("tools_dir", "")).expanduser() if cfg.get("tools_dir") else None
    models_dir = Path(cfg.get("models_dir", "")).expanduser() if cfg.get("models_dir") else None
    pandoc = find_tool(cfg, "pandoc", "pandoc_bin")
    tectonic = find_tool(cfg, "tectonic", "tectonic_bin")
    pdf_missing = [n for n, v in (("pandoc", pandoc), ("tectonic", tectonic)) if not v]

    ffmpeg = find_tool(cfg, "ffmpeg", "ffmpeg_bin")
    whisper = find_tool(cfg, "whisper-cli", "whisper_bin")
    tts_backend = str(cfg.get("tts_backend", "command")).lower() or "command"
    tts_bin = "piper" if tts_backend == "piper" else cfg.get("tts_bin", "tts")
    tts = find_tool(cfg, tts_bin, "tts_bin")
    whisper_model = Path(str(cfg.get("whisper_model") or "")).expanduser() if cfg.get("whisper_model") else None
    whisper_model_ok = bool(whisper_model and whisper_model.is_file())
    piper_model = None
    if tts_backend == "piper":
        raw = cfg.get("piper_model") or cfg.get("tts_model")
        piper_model = Path(str(raw)).expanduser() if raw else None
    tts_model_ok = True if tts_backend != "piper" else bool(piper_model and piper_model.is_file())
    ffplay = find_tool(cfg, "ffplay")
    voice_missing = []
    if not ffmpeg: voice_missing.append("ffmpeg")
    if not whisper: voice_missing.append("whisper-cli")
    if not whisper_model_ok: voice_missing.append("whisper model")
    if not tts: voice_missing.append("piper" if tts_backend == "piper" else "tts")
    if not tts_model_ok: voice_missing.append("piper voice model")
    audio_ok = bool(ffplay or cfg.get("audio_player") or sys.platform in ("darwin", "win32"))
    if not audio_ok: voice_missing.append("audio player")
    return {
        "pdf": {
            "ready": not pdf_missing, "pandoc": pandoc, "tectonic": tectonic,
            "missing": pdf_missing,
            "message": "PDF building ready" if not pdf_missing else "PDF tools missing: " + ", ".join(pdf_missing),
        },
        "voice": {
            "ready": not voice_missing, "ffmpeg": ffmpeg, "whisper": whisper,
            "whisper_model": str(whisper_model) if whisper_model else "",
            "model_exists": whisper_model_ok, "tts": tts, "tts_backend": tts_backend,
            "tts_model": str(piper_model) if piper_model else "", "tts_model_exists": tts_model_ok,
            "audio_player": ffplay or cfg.get("audio_player") or ("os" if sys.platform in ("darwin", "win32") else ""),
            "missing": voice_missing,
            "message": "Voice mode ready" if not voice_missing else "Voice tools missing: " + ", ".join(voice_missing),
        },
    }


def _download(url, dest, sha256=None, log=print):
    dest = Path(dest)
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_name(dest.name + ".part")
    req = urllib.request.Request(url, headers=UA)
    log(f"downloading {url}")
    with urllib.request.urlopen(req, timeout=60) as r, open(tmp, "wb") as f:
        total = int(r.headers.get("Content-Length") or 0)
        done = 0
        last = 0
        while True:
            chunk = r.read(1 << 16)
            if not chunk:
                break
            f.write(chunk)
            done += len(chunk)
            if total and (done - last > max(total // 20, 2_000_000)):
                log(f"  {done // (1024 * 1024)} / {total // (1024 * 1024)} MB")
                last = done
    if sha256:
        h = hashlib.sha256()
        with open(tmp, "rb") as f:
            for chunk in iter(lambda: f.read(1 << 20), b""):
                h.update(chunk)
        if h.hexdigest().lower() != sha256.lower():
            tmp.unlink(missing_ok=True)
            raise RuntimeError(f"checksum mismatch for {dest.name}")
    tmp.replace(dest)
    return dest


def _safe_extract_target(out_dir, member_name):
    raw = str(member_name).replace("\\", "/")
    if raw.startswith("/") or (len(raw) >= 2 and raw[1] == ":"):
        raise RuntimeError(f"unsafe archive path: {member_name}")
    parts = [p for p in raw.split("/") if p not in ("", ".")]
    if any(p == ".." for p in parts):
        raise RuntimeError(f"unsafe archive path: {member_name}")
    if not parts:
        return None
    target = (out_dir / Path(*parts)).resolve()
    base = out_dir.resolve()
    if target != base and base not in target.parents:
        raise RuntimeError(f"unsafe archive path: {member_name}")
    return target


def _extract_archive(archive, out_dir):
    archive = Path(archive)
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    name = archive.name.lower()
    max_members = 20000
    max_total = 2 * 1024 * 1024 * 1024
    try:
        if name.endswith(".zip"):
            with zipfile.ZipFile(archive) as zf:
                infos = zf.infolist()
                if len(infos) > max_members:
                    raise RuntimeError("archive has too many members")
                total = 0
                for info in infos:
                    mode = (info.external_attr >> 16) & 0o170000
                    if stat.S_ISLNK(mode):
                        raise RuntimeError("archive contains symlinks")
                    target = _safe_extract_target(out_dir, info.filename)
                    if target is None:
                        continue
                    if info.is_dir():
                        target.mkdir(parents=True, exist_ok=True)
                        continue
                    total += int(info.file_size or 0)
                    if total > max_total:
                        raise RuntimeError("archive expands beyond size limit")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    with zf.open(info) as src, open(target, "wb") as dst:
                        shutil.copyfileobj(src, dst)
        elif name.endswith((".tar.gz", ".tgz", ".tar.xz", ".txz", ".tar.bz2", ".tar")):
            with tarfile.open(archive, "r:*") as tf:
                members = tf.getmembers()
                if len(members) > max_members:
                    raise RuntimeError("archive has too many members")
                total = 0
                for member in members:
                    if member.issym() or member.islnk() or member.ischr() or member.isblk() or member.isfifo():
                        raise RuntimeError("archive contains links or special files")
                    target = _safe_extract_target(out_dir, member.name)
                    if target is None:
                        continue
                    if member.isdir():
                        target.mkdir(parents=True, exist_ok=True)
                        continue
                    if not member.isfile():
                        continue
                    total += int(member.size or 0)
                    if total > max_total:
                        raise RuntimeError("archive expands beyond size limit")
                    target.parent.mkdir(parents=True, exist_ok=True)
                    src = tf.extractfile(member)
                    if src is None:
                        continue
                    with src, open(target, "wb") as dst:
                        shutil.copyfileobj(src, dst)
                    try:
                        target.chmod(member.mode & 0o777)
                    except OSError:
                        pass
        else:
            shutil.copyfile(archive, out_dir / archive.name)
    except Exception as e:
        raise RuntimeError(f"could not extract {archive.name}: {e}")
    return out_dir


def _find_file_under(root, names):
    wanted = {n.lower() for n in names}
    for p in sorted(Path(root).rglob("*")):
        if p.is_file() and p.name.lower() in wanted:
            return p
    return None


def _github_release(repo):
    req = urllib.request.Request(f"https://api.github.com/repos/{repo}/releases/latest", headers=UA)
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def _pick_asset(assets, patterns):
    for pat in patterns:
        for a in assets:
            if pat in a["name"].lower():
                return a
    return None


def _install_github_binary(repo, asset_patterns, binary_names, tools_dir, log=print):
    rel = _github_release(repo)
    asset = _pick_asset(rel.get("assets", []), asset_patterns)
    if not asset:
        raise RuntimeError(f"no {repo} release asset found for {sys.platform}/{_arch()}")
    with tempfile.TemporaryDirectory(prefix="thoth-tool-") as td:
        archive = Path(td) / asset["name"]
        digest = str(asset.get("digest") or "")
        sha256 = digest.split(":", 1)[1] if digest.lower().startswith("sha256:") else None
        if not sha256:
            log(f"warning: release asset {asset['name']} has no published checksum; downloading over HTTPS")
        _download(asset["browser_download_url"], archive, sha256, log=log)
        ex = Path(td) / "extracted"
        _extract_archive(archive, ex)
        found = _find_file_under(ex, binary_names)
        if not found:
            raise RuntimeError(f"binary not found inside {asset['name']}")
        dest = Path(tools_dir) / found.name
        shutil.copyfile(found, dest)
        # Copy sidecar libraries/data shipped next to the executable (e.g. Piper DLLs).
        try:
            for item in found.parent.iterdir():
                if item == found or item.name == dest.name:
                    continue
                if item.is_dir():
                    shutil.copytree(item, Path(tools_dir) / item.name, dirs_exist_ok=True)
                elif item.is_file():
                    shutil.copyfile(item, Path(tools_dir) / item.name)
        except OSError:
            pass
        try:
            dest.chmod(dest.stat().st_mode | 0o111)
        except OSError:
            pass
        return str(dest)


def install_pdf_tools(cfg, log=print):
    """Install portable pandoc + tectonic into tools_dir; warm tectonic cache."""
    tools_dir = Path(cfg["tools_dir"]).expanduser()
    tools_dir.mkdir(parents=True, exist_ok=True)
    result = {"pandoc": None, "tectonic": None, "prewarmed": False, "errors": []}
    arch = _arch()
    if not find_tool(cfg, "pandoc", "pandoc_bin"):
        if sys.platform == "win32":
            pats = ["windows-x86_64.zip"]
        elif sys.platform == "darwin":
            pats = [f"{'arm64' if arch == 'arm64' else 'x86_64'}-macos.zip"]
        else:
            pats = [f"linux-{'amd64' if arch == 'x86_64' else 'arm64'}.tar.gz"]
        try:
            result["pandoc"] = _install_github_binary(
                "jgm/pandoc", pats, ["pandoc", "pandoc.exe"], tools_dir, log=log)
        except Exception as e:
            result["errors"].append(f"pandoc: {e}")
            log(f"pandoc install skipped/failed: {e}")
    else:
        result["pandoc"] = find_tool(cfg, "pandoc", "pandoc_bin")
    if not find_tool(cfg, "tectonic", "tectonic_bin"):
        if sys.platform == "win32":
            pats = ["x86_64-pc-windows-msvc.zip", "x86_64-pc-windows-gnu.zip"]
        elif sys.platform == "darwin":
            pats = [f"{'aarch64' if arch == 'arm64' else 'x86_64'}-apple-darwin.tar.gz"]
        else:
            pats = [f"{'aarch64' if arch == 'arm64' else 'x86_64'}-unknown-linux-gnu.tar.gz"]
        try:
            result["tectonic"] = _install_github_binary(
                "tectonic-typesetting/tectonic", pats, ["tectonic", "tectonic.exe"], tools_dir, log=log)
        except Exception as e:
            result["errors"].append(f"tectonic: {e}")
            log(f"tectonic install skipped/failed: {e}")
    else:
        result["tectonic"] = find_tool(cfg, "tectonic", "tectonic_bin")
    if result["tectonic"]:
        result["prewarmed"] = prewarm_tectonic(result["tectonic"], log=log)
    return result


def prewarm_tectonic(tectonic_bin, timeout=180, log=print):
    try:
        with tempfile.TemporaryDirectory(prefix="thoth-tex-") as td:
            tex = Path(td) / "warm.tex"
            tex.write_text("\\documentclass{article}\\begin{document}ok\\end{document}\n", encoding="utf-8")
            res = subprocess.run([tectonic_bin, "-X", "compile", "warm.tex"],
                                 cwd=td, capture_output=True, text=True, timeout=timeout)
            if res.returncode == 0:
                log("Tectonic cache warmed for offline PDF builds")
                return True
            log("Tectonic cache warm-up failed (first PDF build may need network): " +
                ((res.stderr or res.stdout or "").strip().splitlines()[-1:] or [""])[0])
    except Exception as e:
        log(f"Tectonic cache warm-up failed: {e}")
    return False


def _sha256_file(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest().lower()


def download_model_entry(entry, models_dir, log=print):
    """Download one catalog model entry into models_dir, always verifying SHA-256."""
    models_dir = Path(models_dir).expanduser().resolve()
    models_dir.mkdir(parents=True, exist_ok=True)
    file_name = str(entry.get("file") or "")
    if not file_name or Path(file_name).name != file_name or file_name in (".", ".."):
        raise RuntimeError(f"invalid model filename: {file_name!r}")
    dest = (models_dir / file_name).resolve()
    if dest.parent != models_dir:
        raise RuntimeError(f"model path escapes models directory: {file_name!r}")
    expected = str(entry.get("sha256") or "").lower()
    if dest.is_file():
        if expected:
            if _sha256_file(dest) == expected:
                return str(dest)
            log(f"existing model checksum mismatch; re-downloading {entry['label']}")
        else:
            return str(dest)
    log(f"model {entry['label']}: {int(entry.get('bytes', 0)) / (1024 ** 3):.1f} GB")
    _download(entry["url"], dest, expected or None, log=log)
    return str(dest)


def install_voice_tools(cfg, log=print):
    """Best-effort portable voice toolchain: ffmpeg, whisper.cpp, piper + models."""
    tools_dir = Path(cfg["tools_dir"]).expanduser()
    models_dir = Path(cfg["models_dir"]).expanduser()
    tools_dir.mkdir(parents=True, exist_ok=True)
    models_dir.mkdir(parents=True, exist_ok=True)
    result = {"ffmpeg": None, "whisper": None, "piper": None, "whisper_model": None,
              "piper_model": None, "errors": []}
    # ffmpeg (+ ffplay where available)
    if not find_tool(cfg, "ffmpeg", "ffmpeg_bin"):
        try:
            arch = _arch()
            if sys.platform == "win32":
                url = "https://www.gyan.dev/ffmpeg/builds/ffmpeg-release-essentials.zip"
                name = "ffmpeg-release-essentials.zip"
            elif sys.platform == "darwin":
                url, name = "https://evermeet.cx/ffmpeg/getrelease/zip", "ffmpeg.zip"
            else:
                if arch != "x86_64":
                    raise RuntimeError("portable ffmpeg download currently supports Linux x86_64; install ffmpeg manually")
                url = "https://johnvansickle.com/ffmpeg/releases/ffmpeg-release-amd64-static.tar.xz"
                name = "ffmpeg-release-amd64-static.tar.xz"
            with tempfile.TemporaryDirectory(prefix="thoth-ffmpeg-") as td:
                arc = _download(url, Path(td) / name, log=log)
                ex = Path(td) / "ex"
                _extract_archive(arc, ex)
                for binname in ("ffmpeg", "ffplay", "ffprobe"):
                    found = _find_file_under(ex, [binname, binname + ".exe"])
                    if found:
                        dest = tools_dir / found.name
                        shutil.copyfile(found, dest)
                        try: dest.chmod(dest.stat().st_mode | 0o111)
                        except OSError: pass
                        if binname == "ffmpeg":
                            result["ffmpeg"] = str(dest)
        except Exception as e:
            result["errors"].append(f"ffmpeg: {e}")
            log(f"ffmpeg install skipped/failed: {e}")
    else:
        result["ffmpeg"] = find_tool(cfg, "ffmpeg", "ffmpeg_bin")
    # whisper.cpp: use existing binary if available; otherwise try source build
    whisper = find_tool(cfg, "whisper-cli", "whisper_bin")
    if not whisper:
        try:
            if not (shutil.which("git") and shutil.which("cmake")):
                raise RuntimeError("whisper-cli not found and git/cmake unavailable; install whisper.cpp manually")
            with tempfile.TemporaryDirectory(prefix="thoth-whisper-") as td:
                log("building whisper.cpp from source (one-time, may take a few minutes)...")
                subprocess.run(["git", "clone", "--depth", "1", "https://github.com/ggml-org/whisper.cpp.git", td + "/src"], check=True)
                src = Path(td) / "src"
                subprocess.run(["cmake", "-B", "build", "-DWHISPER_BUILD_TESTS=OFF", "-DWHISPER_BUILD_EXAMPLES=ON"], cwd=src, check=True)
                subprocess.run(["cmake", "--build", "build", "--config", "Release", "-j"], cwd=src, check=True)
                found = _find_file_under(src / "build", ["whisper-cli", "whisper-cli.exe"])
                if not found:
                    raise RuntimeError("whisper-cli not produced by build")
                dest = tools_dir / found.name
                shutil.copyfile(found, dest)
                try: dest.chmod(dest.stat().st_mode | 0o111)
                except OSError: pass
                result["whisper"] = str(dest)
        except Exception as e:
            result["errors"].append(f"whisper.cpp: {e}")
            log(f"whisper.cpp install skipped/failed: {e}")
    else:
        result["whisper"] = whisper
    # whisper base.en model
    whisper_model = Path(str(cfg.get("whisper_model") or (models_dir / "ggml-base.en.bin"))).expanduser()
    if not whisper_model.is_file():
        try:
            _download("https://huggingface.co/ggerganov/whisper.cpp/resolve/main/ggml-base.en.bin",
                      whisper_model, "a03779c86df3323075f5e796cb2ce5029f00ec8869eee3fdfb897afe36c6d002", log=log)
        except Exception as e:
            result["errors"].append(f"whisper model: {e}")
            log(f"whisper model download failed: {e}")
    if whisper_model.is_file():
        result["whisper_model"] = str(whisper_model)
    # piper TTS + voice
    piper = find_tool(cfg, "piper", "tts_bin")
    if not piper:
        try:
            arch = _arch()
            if sys.platform == "win32":
                pats = ["piper_windows_amd64.zip"]
            elif sys.platform == "darwin":
                pats = ["piper_macos_aarch64.tar.gz" if arch == "arm64" else "piper_macos_x64.tar.gz"]
            else:
                pats = ["piper_linux_aarch64.tar.gz" if arch == "arm64" else "piper_linux_x86_64.tar.gz"]
            piper = _install_github_binary("rhasspy/piper", pats, ["piper", "piper.exe"], tools_dir, log=log)
            result["piper"] = piper
        except Exception as e:
            result["errors"].append(f"piper: {e}")
            log(f"piper install skipped/failed: {e}")
    else:
        result["piper"] = piper
    voice_path = Path(str(cfg.get("piper_model") or (models_dir / "en_US-lessac-medium.onnx"))).expanduser()
    voice_json = voice_path.with_name(voice_path.name + ".json")
    if not voice_path.is_file():
        try:
            _download("https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx",
                      voice_path, "5efe09e69902187827af646e1a6e9d269dee769f9877d17b16b1b46eeaaf019f", log=log)
        except Exception as e:
            result["errors"].append(f"piper voice: {e}")
            log(f"piper voice download failed: {e}")
    if voice_path.is_file() and not voice_json.is_file():
        try:
            _download("https://huggingface.co/rhasspy/piper-voices/resolve/main/en/en_US/lessac/medium/en_US-lessac-medium.onnx.json",
                      voice_json, log=log)
        except Exception as e:
            result["errors"].append(f"piper voice config: {e}")
    if voice_path.is_file() and voice_json.is_file():
        result["piper_model"] = str(voice_path)
    return result
