"""Local embedding server manager (nomic-embed-text on its own port)."""
import json
import shutil
import subprocess
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

try:
    from .models import _read, llama_pids_for_port
except ImportError:
    from models import _read, llama_pids_for_port


class EmbedError(RuntimeError):
    pass


class EmbedManager:
    def __init__(self, cfg):
        self.cfg = cfg
        self.root = str(cfg.get("embed_url", "http://127.0.0.1:8081")).rstrip("/")
        if self.root.endswith("/v1"):
            self.root = self.root[:-3]
        parsed = urllib.parse.urlparse(self.root)
        self.port = parsed.port or 8081
        self.models_dir = Path(cfg["models_dir"])
        self.logs_dir = Path(cfg["logs_dir"])
        self.alias = cfg.get("embed_model_alias", "nomic-embed-text-v1.5.Q4_K_M.gguf")
        self.model_file = cfg.get("embed_model_file", self.alias)
        self.enabled = str(cfg.get("embed_enabled", True)).lower() not in ("0", "false", "no", "off")
        self._lock = threading.RLock()
        self._proc = None

    def _get(self, path, timeout=2):
        try:
            with urllib.request.urlopen(self.root + path, timeout=timeout) as r:
                return json.load(r)
        except Exception:
            return None

    def healthy(self):
        data = self._get("/health")
        return bool(data and data.get("status") in ("ok", "no slot available"))

    def served_models(self):
        data = self._get("/v1/models")
        if not data:
            return []
        return [m.get("id") for m in data.get("data") or []]

    def _pidfile(self):
        return self.logs_dir / f"embed-{self.port}.pid"

    def _stop(self):
        import os
        import signal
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
        pids = list(llama_pids_for_port(self.port))
        try:
            pid = int(self._pidfile().read_text().strip())
            if pid > 0 and pid != os.getpid() and pid not in pids:
                pids.append(pid)
        except Exception:
            pass
        for pid in pids:
            try:
                os.kill(pid, signal.SIGTERM)
            except Exception:
                pass
        deadline = time.time() + 10
        while time.time() < deadline and (llama_pids_for_port(self.port) or self._pid_alive(pids)):
            time.sleep(0.3)
        for pid in set(llama_pids_for_port(self.port)) | set(pids):
            try:
                os.kill(pid, signal.SIGKILL)
            except Exception:
                pass
        self._proc = None
        try:
            self._pidfile().unlink(missing_ok=True)
        except Exception:
            pass

    @staticmethod
    def _pid_alive(pids):
        import os
        import signal
        for pid in pids:
            try:
                os.kill(pid, 0)
                return True
            except ProcessLookupError:
                continue
            except PermissionError:
                return True
            except Exception:
                continue
        return False

    def _log_tail(self, n=10):
        try:
            return "\n".join((self.logs_dir / "embed.log").read_text(errors="replace").splitlines()[-n:])
        except Exception:
            return ""

    def ensure(self):
        if not self.enabled:
            raise EmbedError("embedding server disabled")
        mode = self.cfg.get("model_control", "local")
        with self._lock:
            if self.alias in self.served_models() and self.healthy():
                return self.status()
            if mode == "none":
                raise EmbedError("model control disabled and embedding server is not running")
            path = self.models_dir / self.model_file
            if not path.is_file():
                raise EmbedError(f"missing embedding model: {path}")
            self._stop()
            self.logs_dir.mkdir(parents=True, exist_ok=True)
            log_path = self.logs_dir / "embed.log"
            llama = shutil.which(self.cfg.get("llama_bin") or "llama-server") or "llama-server"
            cmd = [
                llama, "-m", str(path), "--alias", self.alias,
                "--embeddings", "-c", "512", "-np", "1", "-ngl", "0",
                "-t", str(int(self.cfg.get("embed_threads", 2))),
                "--host", "127.0.0.1", "--port", str(self.port),
                "-fa", "on",
            ]
            with open(log_path, "ab", buffering=0) as logf:
                logf.write(f"\n=== {time.strftime('%F %T')} starting embed server ===\n".encode())
                self._proc = subprocess.Popen(
                    cmd, stdin=subprocess.DEVNULL, stdout=logf, stderr=subprocess.STDOUT,
                    start_new_session=True, close_fds=True,
                )
                try:
                    self._pidfile().write_text(str(self._proc.pid), encoding="utf-8")
                except OSError:
                    pass
            try:
                deadline = time.time() + 60
                while time.time() < deadline:
                    if self.healthy() and self.alias in self.served_models():
                        return self.status()
                    if self._proc.poll() is not None and not llama_pids_for_port(self.port):
                        raise EmbedError("embedding server exited:\n" + self._log_tail())
                    time.sleep(0.5)
                raise EmbedError("embedding server did not become ready:\n" + self._log_tail())
            except Exception:
                self._stop()
                raise

    def embed(self, texts):
        """Embed text (str) or list of texts -> list of float vectors (one per input)."""
        if not self.enabled:
            raise EmbedError("embeddings disabled")
        if self.alias not in self.served_models():
            self.ensure()
        single = isinstance(texts, str)
        payload = {"model": self.alias, "input": texts, "encoding_format": "float"}
        req = urllib.request.Request(
            self.root + "/v1/embeddings",
            data=json.dumps(payload).encode("utf-8"),
            headers={"Content-Type": "application/json"},
        )
        try:
            with urllib.request.urlopen(req, timeout=120) as r:
                data = json.load(r)
        except Exception as e:
            raise EmbedError(f"embedding request failed: {e}")
        rows = sorted(data.get("data") or [], key=lambda x: x.get("index", 0))
        vecs = [row.get("embedding") or [] for row in rows]
        if single:
            return vecs[0] if vecs else []
        return vecs

    def status(self):
        models = self.served_models()
        return {
            "enabled": self.enabled,
            "healthy": self.healthy() and self.alias in models,
            "alias": self.alias,
            "url": self.root,
            "port": self.port,
        }
