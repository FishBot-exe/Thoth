"""Auto-detection of local BYO inference backends and model files.

Used by `thoth setup` to surface an already-running local Ollama instance (its OpenAI-compatible
endpoint), a running llama-server, and nearby GGUF files without scanning the whole filesystem.
"""
import json
import os
import sys
import urllib.parse
import urllib.request
from pathlib import Path

UA = {"User-Agent": "ThothWorkbench/1.0"}


def _get_json(url, timeout=0.8):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=timeout) as r:
        return json.load(r)


def normalize_ollama_root(url=None):
    """Return the Ollama root (no /v1 suffix) for a URL, OLLAMA_HOST, or default."""
    raw = str(url or os.environ.get("OLLAMA_HOST") or "http://127.0.0.1:11434").strip()
    if not raw:
        raw = "http://127.0.0.1:11434"
    if "://" not in raw:
        raw = "http://" + raw
    parsed = urllib.parse.urlparse(raw)
    host = parsed.hostname or "127.0.0.1"
    if host in ("0.0.0.0", "::", "[::]"):
        host = "127.0.0.1"
    if ":" in host and not host.startswith("["):
        host = f"[{host}]"
    port = parsed.port or 11434
    path = (parsed.path or "").rstrip("/")
    if path.endswith("/v1"):
        path = path[:-3]
    return f"{parsed.scheme or 'http'}://{host}:{port}{path}"


def detect_ollama(url=None, timeout=0.8):
    """Probe an Ollama server's /api/tags endpoint and list installed models."""
    root = normalize_ollama_root(url)
    result = {"detected": False, "url": root, "models": [], "error": ""}
    try:
        data = _get_json(root + "/api/tags", timeout=timeout)
    except Exception as e:
        result["error"] = str(e)
        return result
    if not isinstance(data, dict):
        result["error"] = "unexpected response from Ollama"
        return result
    models = []
    for item in data.get("models") or []:
        if not isinstance(item, dict):
            continue
        name = item.get("name") or item.get("model")
        if not name:
            continue
        details = item.get("details") if isinstance(item.get("details"), dict) else {}
        models.append({
            "name": str(name),
            "size": int(item.get("size") or 0),
            "family": str(details.get("family") or ""),
            "parameter_size": str(details.get("parameter_size") or ""),
            "quantization": str(details.get("quantization_level") or ""),
        })
    models.sort(key=lambda m: m["name"].lower())
    result.update({"detected": True, "models": models})
    return result


def _normalize_root(url):
    raw = str(url or "http://127.0.0.1:8080").strip().rstrip("/")
    if not raw:
        raw = "http://127.0.0.1:8080"
    if "://" not in raw:
        raw = "http://" + raw
    if raw.endswith("/v1"):
        raw = raw[:-3]
    return raw


def detect_llama_server(urls=None, timeout=0.5):
    """Probe local llama-server candidate URLs for a served model."""
    if isinstance(urls, str):
        urls = [urls]
    candidates = []
    for u in (urls or []):
        if u:
            candidates.append(_normalize_root(u))
    if os.environ.get("THOTH_LLAMA_URL"):
        candidates.append(_normalize_root(os.environ["THOTH_LLAMA_URL"]))
    if "http://127.0.0.1:8080" not in candidates:
        candidates.append("http://127.0.0.1:8080")
    for root in dict.fromkeys(candidates):
        try:
            data = _get_json(root + "/v1/models", timeout=timeout)
            models = [m.get("id") for m in (data.get("data") or []) if isinstance(m, dict) and m.get("id")]
            health = None
            try:
                health = _get_json(root + "/health", timeout=timeout)
            except Exception:
                pass
            healthy = bool((isinstance(health, dict) and health.get("status") in ("ok", "no slot available"))
                           or models)
            if healthy and models:
                return {"detected": True, "url": root, "models": models}
        except Exception:
            continue
    return {"detected": False, "url": "", "models": []}


def _candidate_dirs(extra_dirs=None):
    dirs = []
    env_dirs = os.environ.get("THOTH_GGUF_SEARCH_DIRS", "")
    if env_dirs:
        dirs.extend(Path(p).expanduser() for p in env_dirs.split(os.pathsep) if p.strip())
    else:
        home = Path.home()
        dirs.extend([
            home / "Downloads",
            home / "Models",
            home / "models",
            home / "Documents",
            home / "ThothModels",
        ])
        if sys.platform == "win32":
            for drive in ("C:", "D:", "E:", "F:"):
                dirs.append(Path(drive + os.sep) / "models")
    for p in extra_dirs or []:
        if p:
            dirs.append(Path(p).expanduser())
    out = []
    seen = set()
    for d in dirs:
        try:
            key = str(d.resolve())
        except Exception:
            key = str(d)
        if key not in seen:
            seen.add(key)
            out.append(d)
    return out


def find_gguf_files(extra_dirs=None, limit=25, max_depth=3):
    """Return nearby .gguf files (bounded depth/limit) for BYO model selection."""
    found = []
    seen = set()
    skip_names = {"node_modules", ".git", ".cache", "__pycache__", "site-packages",
                  "AppData", "Windows", "Program Files", "Program Files (x86)"}
    for root in _candidate_dirs(extra_dirs):
        try:
            if not root.is_dir():
                continue
        except OSError:
            continue
        root_depth = len(root.parts)
        for dirpath, dirnames, filenames in os.walk(root, topdown=True):
            current = Path(dirpath)
            try:
                depth = len(current.parts) - root_depth
            except Exception:
                depth = 0
            dirnames[:] = [d for d in dirnames
                           if not d.startswith(".") and d not in skip_names][:30]
            if depth >= max_depth:
                dirnames[:] = []
            for fn in sorted(filenames):
                if not fn.lower().endswith(".gguf"):
                    continue
                p = current / fn
                try:
                    key = str(p.resolve())
                except Exception:
                    key = str(p)
                if key in seen:
                    continue
                try:
                    size = p.stat().st_size
                except OSError:
                    continue
                if size < 16 * 1024 * 1024:
                    continue
                seen.add(key)
                found.append({"path": str(p), "name": fn, "bytes": size})
                if len(found) >= limit:
                    return sorted(found, key=lambda x: x["path"].lower())
    return sorted(found, key=lambda x: x["path"].lower())
