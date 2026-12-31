"""Local llama-server lifecycle management (one model resident at a time)."""
import json
import os
import shutil
import signal
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path


class ModelError(RuntimeError):
    pass


def is_provider(cfg):
    return str(cfg.get("backend", "local")).strip().lower() == "provider"


def resolve_model_id(cfg, model_ref):
    """Resolve a model slot name (default/compact/...) to a concrete model id."""
    ref = str(model_ref or "")
    slots = cfg.get("model_slots") or {}
    target = slots.get(ref)
    if target:
        return target
    return ref


def llm_base_url(cfg):
    if is_provider(cfg):
        prov = cfg.get("provider") or {}
        return str(prov.get("base_url") or "").rstrip("/")
    return str(cfg.get("llama_url") or "http://127.0.0.1:8080").rstrip("/")


def llm_chat_url(cfg):
    """Return the chat-completions URL, tolerating base URLs with or without /v1."""
    base = llm_base_url(cfg).rstrip("/")
    if base.endswith("/chat/completions"):
        return base
    if base.endswith("/v1"):
        return base + "/chat/completions"
    return base + "/v1/chat/completions"


def llm_headers(cfg):
    headers = {"Content-Type": "application/json"}
    if is_provider(cfg):
        prov = cfg.get("provider") or {}
        key = prov.get("api_key") or ""
        if key:
            headers["Authorization"] = f"Bearer {key}"
    return headers


def provider_public(cfg):
    prov = cfg.get("provider") or {}
    enabled = is_provider(cfg)
    local = bool(prov.get("local", False))
    return {
        "enabled": enabled,
        "base_url": str(prov.get("base_url") or ""),
        "model": str(prov.get("model") or ""),
        "context": int(prov.get("context", 16384) or 16384),
        "warn_on_vault_send": bool(prov.get("warn_on_vault_send", True)),
        "local": local,
        "has_key": bool(prov.get("api_key")),
    }


def _read_cmdline(pid):
    try:
        return Path(f"/proc/{pid}/cmdline").read_bytes().replace(b"\0", b" ").decode("utf-8", errors="replace").strip()
    except OSError:
        return ""


def llama_pids_for_port(port):
    """Return pids of our llama-server processes listening on a specific --port."""
    pids = []
    proc = Path("/proc")
    if not proc.is_dir():
        return pids
    uid = os.getuid() if hasattr(os, "getuid") else None
    port_s = str(port)
    for entry in proc.iterdir():
        if not entry.name.isdigit():
            continue
        pid = int(entry.name)
        if pid == os.getpid():
            continue
        comm = _read(entry / "comm").strip()
        if comm != "llama-server":
            continue
        status = _read(entry / "status")
        owner = None
        for line in status.splitlines():
            if line.startswith("Uid:"):
                owner = int(line.split()[1])
                break
        if owner is not None and uid is not None and owner != uid:
            continue
        cmd = _read_cmdline(pid).split()
        found_port = None
        for i, part in enumerate(cmd):
            if part == "--port" and i + 1 < len(cmd):
                found_port = cmd[i + 1]
            elif part.startswith("--port="):
                found_port = part.split("=", 1)[1]
        if found_port is None:
            found_port = "8080"
        if found_port == port_s:
            pids.append(pid)
    return pids


def _read(path, default=""):
    try:
        return Path(path).read_text(encoding="utf-8", errors="replace")
    except OSError:
        return default


class ModelManager:
    def __init__(self, cfg):
        self.cfg = cfg
        self.root = str(cfg["llama_url"]).rstrip("/")
        self.models = cfg.get("models", {})
        self.control = cfg.get("model_control", "local")
        self.backend = str(cfg.get("backend", "local")).strip().lower() or "local"
        self.provider = cfg.get("provider") or {}
        parsed = urllib.parse.urlparse(self.root)
        self.port = parsed.port or 8080
        self.models_dir = Path(cfg["models_dir"])
        self.logs_dir = Path(cfg["logs_dir"])
        self._lock = threading.RLock()
        self._proc = None

    # ---- HTTP helpers -----------------------------------------------------
    def _get_json(self, path, timeout=3):
        try:
            with urllib.request.urlopen(self.root + path, timeout=timeout) as r:
                return json.load(r)
        except Exception:
            return None

    def served_model(self):
        if self.backend == "provider":
            return self.provider.get("model") or None
        data = self._get_json("/v1/models")
        if not data:
            return None
        models = data.get("data") or []
        if not models:
            return None
        return models[0].get("id")

    def served_context(self):
        if self.backend == "provider":
            return int(self.provider.get("context", 16384) or 16384)
        data = self._get_json("/props")
        if not data:
            return None
        return (data.get("default_generation_settings") or {}).get("n_ctx")

    def healthy(self):
        if self.backend == "provider":
            base = str(self.provider.get("base_url") or "").rstrip("/")
            model = str(self.provider.get("model") or "")
            if not base or not model:
                return False
            root = base[:-3] if base.endswith("/v1") else base
            url = root + "/v1/models"
            req = urllib.request.Request(url, headers=llm_headers(self.cfg))
            try:
                with urllib.request.urlopen(req, timeout=2) as r:
                    data = json.load(r)
                rows = data.get("data") if isinstance(data, dict) else None
                if not isinstance(rows, list):
                    return False
                ids = {str(row.get("id")) for row in rows if isinstance(row, dict) and row.get("id")}
                return (not ids) or (model in ids)
            except Exception:
                return False
        data = self._get_json("/health")
        return bool(data and data.get("status") in ("ok", "no slot available"))

    # ---- system helpers ---------------------------------------------------
    def free_mem_mb(self):
        for line in _read("/proc/meminfo").splitlines():
            if line.startswith("MemAvailable:"):
                try:
                    return int(line.split()[1]) // 1024
                except (IndexError, ValueError):
                    break
        try:
            import sys
            if sys.platform == "win32":
                import ctypes

                class MEMORYSTATUSEX(ctypes.Structure):
                    _fields_ = [
                        ("dwLength", ctypes.c_ulong),
                        ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong),
                        ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong),
                        ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong),
                        ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong),
                    ]

                stat = MEMORYSTATUSEX()
                stat.dwLength = ctypes.sizeof(MEMORYSTATUSEX)
                if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(stat)):
                    return int(stat.ullAvailPhys // (1024 * 1024))
            if sys.platform == "darwin":
                out = ""
                try:
                    import subprocess
                    out = subprocess.run(["vm_stat"], capture_output=True, text=True, timeout=5).stdout
                except Exception:
                    out = ""
                page = 4096
                for line in out.splitlines():
                    if "page size of" in line:
                        try:
                            page = int(line.split("page size of")[1].split()[0])
                        except Exception:
                            pass
                        break
                pages = 0
                for line in out.splitlines():
                    if line.startswith(("Pages free:", "Pages inactive:", "Pages speculative:")):
                        try:
                            pages += int(line.split(":")[1].strip().rstrip("."))
                        except Exception:
                            pass
                if pages:
                    return int(pages * page // (1024 * 1024))
        except Exception:
            pass
        return None

    def _pidfile(self):
        return self.logs_dir / f"llama-{self.port}.pid"

    def _server_pids(self):
        pids = list(llama_pids_for_port(self.port))
        try:
            pid = int(self._pidfile().read_text().strip())
            if pid > 0 and pid != os.getpid() and pid not in pids:
                pids.append(pid)
        except Exception:
            pass
        return pids

    def _stop_server(self):
        if self._proc is not None:
            try:
                if self._proc.poll() is None:
                    self._proc.terminate()
                    self._proc.wait(timeout=10)
            except Exception:
                try:
                    self._proc.kill()
                except Exception:
                    pass
        pids = self._server_pids()
        for pid in pids:
            try:
                os.kill(pid, signal.SIGTERM)
            except ProcessLookupError:
                pass
            except PermissionError:
                pass
        deadline = time.time() + 25
        while time.time() < deadline and self._server_pids():
            time.sleep(0.5)
        for pid in self._server_pids():
            try:
                os.kill(pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                pass
        deadline = time.time() + 5
        while time.time() < deadline and self._server_pids():
            time.sleep(0.3)
        if self._proc is not None:
            try:
                self._proc.poll()
            except Exception:
                pass
            self._proc = None
        try:
            self._pidfile().unlink(missing_ok=True)
        except Exception:
            pass

    def _log_tail(self, lines=12):
        log = self.logs_dir / "llama-server.log"
        text = _read(log).splitlines()
        return "\n".join(text[-lines:])

    def _llama_bin(self):
        configured = self.cfg.get("llama_bin") or "llama-server"
        found = shutil.which(configured)
        if found:
            return found
        candidate = Path(configured).expanduser()
        if candidate.is_file():
            return str(candidate)
        raise ModelError("llama-server not found on PATH")

    # ---- public API -------------------------------------------------------
    def model_info(self, model_ref):
        model_id = resolve_model_id(self.cfg, model_ref)
        model = self.models.get(model_id)
        if not model:
            raise ModelError(f"unknown model '{model_ref}'")
        return model

    def model_for_alias(self, alias):
        for model_id, model in self.models.items():
            if model.get("file") == alias:
                return model_id
        return None

    def status(self):
        alias = self.served_model()
        model_id = self.model_for_alias(alias) if alias else None
        info = self.models.get(model_id) if model_id else None
        return {
            "healthy": self.healthy() if alias else False,
            "alias": alias,
            "model_id": model_id,
            "model_label": info.get("label") if info else None,
            "context": self.served_context() if alias else None,
            "free_mem_mb": self.free_mem_mb(),
            "control": self.control,
            "backend": self.backend,
            "online": self.backend == "provider",
            "provider": provider_public(self.cfg) if self.backend == "provider" else None,
            "models": [
                {"id": mid, "label": m.get("label", mid), "file": m.get("file"),
                 "context": m.get("context", 16384), "current": mid == model_id}
                for mid, m in self.models.items()
            ],
        }

    def ensure(self, model_id, on_status=None):
        """Make sure ``model_id`` is the model served at llama_url."""
        def note(msg):
            if on_status:
                try:
                    on_status(msg)
                except Exception:
                    pass

        with self._lock:
            model_id = resolve_model_id(self.cfg, model_id)
            model = self.model_info(model_id)
            alias = model["file"]
            context = int(model.get("context", 16384))
            if self.backend == "provider":
                if not (self.provider.get("base_url") and self.provider.get("model")):
                    raise ModelError("provider backend is not configured (run setup)")
                prov_ctx = int(self.provider.get("context", 16384) or 16384)
                st = self.status()
                st["context"] = prov_ctx
                return st
            if self.control == "none":
                current = self.served_model()
                if current != alias:
                    raise ModelError(
                        f"model control disabled; server is serving {current or 'nothing'}, wanted {alias}"
                    )
                return self.status()

            if self.served_model() == alias and self.healthy():
                served_ctx = self.served_context()
                if served_ctx in (None, context):
                    return self.status()
                note("restarting model with correct context...")
            else:
                note("loading model...")

            if model.get("path"):
                path = Path(str(model["path"])).expanduser()
            else:
                path = self.models_dir / alias
            if not path.is_file():
                raise ModelError(f"missing model file: {path}")

            self._stop_server()
            free = self.free_mem_mb()
            need = int(self.cfg.get("min_free_mem_mb", 700))
            if free is not None and free < need:
                raise ModelError(
                    f"not enough free RAM ({free} MB < {need} MB). Close other apps and try again."
                )

            self.logs_dir.mkdir(parents=True, exist_ok=True)
            log_path = self.logs_dir / "llama-server.log"
            llama = self._llama_bin()
            kv = model.get("kv_type", "q4_0")
            parsed_url = urllib.parse.urlparse(self.root)
            port = str(parsed_url.port or 8080)
            cmd = [
                llama,
                "-m", str(path),
                "--alias", alias,
                "-c", str(context),
                "-np", "1",
                "-ngl", str(int(model.get("ngl", self.cfg.get("gpu_layers", 0)))),
                "-t", str(int(model.get("threads", 4))),
                "-ub", str(int(model.get("ubatch", 256))),
                "--host", "127.0.0.1",
                "--port", port,
                "-fa", "on",
                "-ctk", kv,
                "-ctv", kv,
                "--jinja",
            ]
            with open(log_path, "ab", buffering=0) as logf:
                logf.write(f"\n=== {time.strftime('%F %T')} starting {alias} ctx={context} ===\n".encode())
                self._proc = subprocess.Popen(
                    cmd, stdin=subprocess.DEVNULL, stdout=logf, stderr=subprocess.STDOUT,
                    start_new_session=True, close_fds=True,
                )
                try:
                    self._pidfile().write_text(str(self._proc.pid), encoding="utf-8")
                except OSError:
                    pass

            try:
                deadline = time.time() + 240
                while time.time() < deadline:
                    if self._proc.poll() is not None and not self._server_pids():
                        raise ModelError("llama-server exited while loading:\n" + self._log_tail())
                    if self.served_model() == alias and self.healthy():
                        served_ctx = self.served_context()
                        if served_ctx in (None, context):
                            return self.status()
                    time.sleep(1.5)
                raise ModelError("model did not become ready in 4 minutes:\n" + self._log_tail())
            except Exception:
                self._stop_server()
                raise

    def stop(self):
        with self._lock:
            self._stop_server()
        return self.status()
