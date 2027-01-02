"""Book/PDF build orchestration for Phase 3."""
import json
import os
import re
import secrets
import shutil
import signal
import subprocess
import sys
import threading
import time
from pathlib import Path

try:
    from .vault import TEXT_EXTS, VaultError, norm_rel
    from .tools import find_tool
except ImportError:
    from vault import TEXT_EXTS, VaultError, norm_rel
    from tools import find_tool

BOOK_EXTS = {".md", ".markdown"}
EXCLUDE_TOP = {"00-system", "01-reference", "originals"}
TEMPLATES = [
    {"id": "rulebook", "name": "Rulebook",
     "description": "Rulebook house style: parchment pages, cover/TOC, rust callouts and ornaments."},
    {"id": "general", "name": "General",
     "description": "Clean general document style for any Markdown: neutral headings, no cover or house-style ornaments."},
]
DEFAULT_TEMPLATE = "rulebook"


class BookError(ValueError):
    pass


class BookBuilder:
    def __init__(self, cfg, vault):
        self.cfg = cfg
        self.vault = vault
        self.root = Path(cfg["root"]).resolve()
        self.assets_dir = self.root / "book"
        self.out_dir = Path(cfg.get("book_output_dir", "~/ThothVault/print")).expanduser()
        self.state_dir = Path(cfg.get("state_dir", "~/.thoth/state")).expanduser()
        self.history_path = self.state_dir / "builds.json"
        self.timeout = int(cfg.get("book_build_timeout", 320))
        self._lock = threading.RLock()

    def _history(self):
        try:
            data = json.loads(self.history_path.read_text(encoding="utf-8"))
            if isinstance(data, list):
                return data
        except Exception:
            pass
        return []

    def _save_history(self, history):
        self.state_dir.mkdir(parents=True, exist_ok=True)
        tmp = self.history_path.with_name(self.history_path.name + f".{secrets.token_hex(4)}.tmp")
        tmp.write_text(json.dumps(history[:30], ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(self.history_path)

    def list_sources(self):
        files = []
        root = self.vault.root
        for dirpath, dirnames, filenames in os.walk(root):
            rel_dir = os.path.relpath(dirpath, root)
            rel_dir = "" if rel_dir == "." else rel_dir.replace(os.sep, "/")
            dirnames[:] = sorted(
                d for d in dirnames
                if not d.startswith(".") and d not in ("originals", "00-system", "01-reference")
                and not (rel_dir == "" and d in EXCLUDE_TOP)
                and not (Path(dirpath) / d).is_symlink()
            )
            for fn in sorted(filenames):
                if fn.startswith("."):
                    continue
                p = Path(dirpath) / fn
                if p.is_symlink() or p.suffix.lower() not in BOOK_EXTS:
                    continue
                rel = f"{rel_dir}/{fn}" if rel_dir else fn
                try:
                    st = p.stat()
                except OSError:
                    continue
                files.append({
                    "path": rel,
                    "name": fn,
                    "folder": rel_dir or ".",
                    "size_kb": max(1, st.st_size // 1024),
                    "mtime": time.strftime("%Y-%m-%d %H:%M", time.localtime(st.st_mtime)),
                })
        files.sort(key=lambda x: x["path"].lower())
        return {"files": files, "output_dir": str(self.out_dir), "output_rel": self._out_rel(),
                "templates": list(TEMPLATES), "default_template": DEFAULT_TEMPLATE}

    def _out_rel(self):
        try:
            return self.out_dir.resolve().relative_to(self.vault.root).as_posix()
        except Exception:
            return self.out_dir.as_posix()

    def _command(self, source_rel, template=DEFAULT_TEMPLATE, slug=None):
        build_script = self.assets_dir / "build.py"
        args = [
            "--vault", str(self.vault.root),
            "--assets", str(self.assets_dir),
            "--out", str(self.out_dir),
            "--input", source_rel,
            "--template", template,
        ]
        if slug:
            args += ["--slug", slug]
        override = self.cfg.get("book_build_cmd")
        if override:
            return list(override) + args
        return [sys.executable, str(build_script)] + args

    def build(self, source_rel, template=DEFAULT_TEMPLATE):
        template = str(template or DEFAULT_TEMPLATE).strip().lower()
        if template not in {t["id"] for t in TEMPLATES}:
            raise BookError(f"unknown template: {template} (choose one of: {', '.join(t['id'] for t in TEMPLATES)})")
        rel = norm_rel(source_rel)
        if not rel:
            raise BookError("choose a Markdown file to build")
        try:
            target = self.vault.resolve(rel, must_exist=True)
        except VaultError as e:
            raise BookError(str(e))
        except FileNotFoundError:
            raise BookError(f"file not found: {rel}")
        if not target.is_file():
            raise BookError("not a file")
        if target.suffix.lower() not in BOOK_EXTS:
            raise BookError("only .md files can be built")
        if self.vault.root not in target.parents:
            raise BookError("source must be inside the vault")
        rel = self.vault.relpath(target)
        slug = Path(rel).stem
        with self._lock:
            hist = self._history()
        if any(h.get("filename") == f"{slug}.pdf" and h.get("source") != rel for h in hist):
            slug = "-".join(Path(rel).with_suffix("").parts)[:80]
        cmd = self._command(rel, template, slug=slug)
        t0 = time.time()
        env = dict(os.environ)
        pandoc = find_tool(self.cfg, "pandoc", "pandoc_bin")
        tectonic = find_tool(self.cfg, "tectonic", "tectonic_bin")
        if pandoc:
            env["THOTH_PANDOC_BIN"] = pandoc
        if tectonic:
            env["THOTH_TECTONIC_BIN"] = tectonic
        try:
            proc = subprocess.Popen(
                cmd, cwd=str(self.root), env=env, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                text=True, start_new_session=True,
            )
        except FileNotFoundError as e:
            raise BookError(f"build command not found: {e}")
        try:
            stdout, stderr = proc.communicate(timeout=self.timeout)
        except subprocess.TimeoutExpired:
            try:
                if os.name == "posix":
                    os.killpg(proc.pid, signal.SIGKILL)
                else:
                    proc.kill()
            except Exception:
                pass
            try:
                proc.communicate(timeout=5)
            except Exception:
                pass
            raise BookError("build timed out")
        returncode = proc.returncode
        payload = None
        for line in reversed((stdout or "").splitlines()):
            line = line.strip()
            if line.startswith("{") and line.endswith("}"):
                try:
                    payload = json.loads(line)
                    break
                except Exception:
                    pass
        if not payload:
            err_tail = "\n".join(((stdout or "") + "\n" + (stderr or "")).strip().splitlines()[-20:])
            raise BookError(f"build failed (exit {returncode}):\n{err_tail}")
        if not payload.get("ok") or returncode != 0:
            raise BookError(payload.get("error") or "build failed")
        result = dict(payload)
        result["template"] = result.get("template") or template
        result["elapsed_s"] = result.get("elapsed_s") or round(time.time() - t0, 2)
        result["output_rel"] = result.get("rel_output") or self._out_rel()
        result["output_url"] = "/api/book/pdf?file=" + result["filename"]
        with self._lock:
            history = self._history()
            history.insert(0, {
                "ok": True,
                "source": result.get("source"),
                "filename": result.get("filename"),
                "template": result.get("template"),
                "output_rel": result.get("output_rel"),
                "output_url": result.get("output_url"),
                "pages": result.get("pages"),
                "size_bytes": result.get("size_bytes"),
                "elapsed_s": result.get("elapsed_s"),
                "built_at": result.get("built_at") or time.strftime("%Y-%m-%d %H:%M:%S"),
            })
            # drop older duplicate entries for the same filename
            seen = set()
            deduped = []
            for h in history:
                fn = h.get("filename")
                if fn in seen:
                    continue
                seen.add(fn)
                deduped.append(h)
            self._save_history(deduped)
        return result

    def recent(self, limit=12):
        entries = []
        seen = set()
        for h in self._history():
            fn = h.get("filename")
            if not fn or fn in seen:
                continue
            p = self.out_dir / fn
            if p.is_symlink() or not p.is_file():
                continue
            seen.add(fn)
            h = dict(h)
            h["output_url"] = "/api/book/pdf?file=" + fn
            entries.append(h)
        if self.out_dir.is_dir():
            for p in sorted(self.out_dir.glob("*.pdf"), key=lambda x: x.stat().st_mtime, reverse=True):
                if p.name in seen or p.is_symlink():
                    continue
                seen.add(p.name)
                st = p.stat()
                entries.append({
                    "ok": True, "source": "", "filename": p.name,
                    "output_rel": self._out_rel() + "/" + p.name,
                    "output_url": "/api/book/pdf?file=" + p.name,
                    "pages": None, "size_bytes": st.st_size,
                    "built_at": time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(st.st_mtime)),
                    "existing": True,
                })
        return {"builds": entries[:limit], "output_dir": str(self.out_dir), "output_rel": self._out_rel()}

    def pdf_path(self, filename):
        name = str(filename or "")
        if not re.fullmatch(r"[A-Za-z0-9._-]+\.pdf", name):
            raise BookError("invalid PDF filename")
        out_root = self.out_dir.resolve()
        path = self.out_dir / name
        if path.is_symlink():
            raise BookError("symlinked PDF files are not allowed")
        try:
            resolved = path.resolve()
        except OSError:
            raise BookError("invalid PDF path")
        if resolved.parent != out_root:
            raise BookError("PDF is outside the output directory")
        if not resolved.is_file():
            raise FileNotFoundError(name)
        return resolved
