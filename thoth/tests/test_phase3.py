import io
import json
import os
import tempfile
import threading
import unittest
import urllib.request
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import cli
from server import discovery, tools
from server.config import load_config
from server.models import provider_public


class FakeLocalHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    requests = []

    def log_message(self, *args):
        pass

    def _json(self, obj, status=200):
        body = json.dumps(obj).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/api/tags":
            return self._json({"models": [
                {"name": "qwen2.5:7b", "size": 4700000000,
                 "details": {"family": "qwen2", "parameter_size": "7.6B", "quantization_level": "Q4_K_M"}},
                {"name": "llama3.1:8b", "size": 4900000000,
                 "details": {"family": "llama", "parameter_size": "8.0B", "quantization_level": "Q4_K_M"}},
            ]})
        if self.path == "/health":
            return self._json({"status": "ok"})
        if self.path == "/v1/models":
            return self._json({"data": [{"id": "llama-server-model"}]})
        return self._json({"error": "not found"}, 404)

    def do_POST(self):
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n).decode())
        FakeLocalHandler.requests.append((self.path, body))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        self.wfile.write(("data: " + json.dumps(
            {"choices": [{"delta": {"content": "local ollama"}}]}) + "\n\n").encode())
        self.wfile.write(("data: " + json.dumps(
            {"choices": [{"delta": {}, "finish_reason": "stop"}],
             "usage": {"prompt_tokens": 5, "completion_tokens": 2}}) + "\n\n").encode())
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()


class DiscoveryTests(unittest.TestCase):
    def setUp(self):
        self.fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeLocalHandler)
        self.fake.daemon_threads = True
        threading.Thread(target=self.fake.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.fake.server_address[1]}"
        FakeLocalHandler.requests.clear()

    def tearDown(self):
        self.fake.shutdown()
        self.fake.server_close()

    def test_normalize_and_detect_ollama(self):
        self.assertEqual(discovery.normalize_ollama_root("127.0.0.1:11434"),
                         "http://127.0.0.1:11434")
        self.assertEqual(discovery.normalize_ollama_root("http://0.0.0.0:11434/v1"),
                         "http://127.0.0.1:11434")
        self.assertEqual(discovery.normalize_ollama_root(self.url + "/v1"), self.url)
        info = discovery.detect_ollama(self.url)
        self.assertTrue(info["detected"])
        self.assertEqual(info["url"], self.url)
        self.assertEqual([m["name"] for m in info["models"]], ["llama3.1:8b", "qwen2.5:7b"])
        self.assertEqual(info["models"][1]["parameter_size"], "7.6B")
        dead = discovery.detect_ollama("http://127.0.0.1:1", timeout=0.2)
        self.assertFalse(dead["detected"])

    def test_detect_llama_server(self):
        info = discovery.detect_llama_server([self.url], timeout=0.5)
        self.assertTrue(info["detected"])
        self.assertEqual(info["url"], self.url)
        self.assertEqual(info["models"], ["llama-server-model"])
        self.assertFalse(discovery.detect_llama_server(["http://127.0.0.1:1"], timeout=0.2)["detected"])

    def test_find_gguf_files_bounded(self):
        old = os.environ.get("THOTH_GGUF_SEARCH_DIRS")
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            sub = base / "nested" / "models"
            sub.mkdir(parents=True)
            big = sub / "demo-model-Q4_K_M.gguf"
            with open(big, "wb") as f:
                f.truncate(20 * 1024 * 1024)
            (base / "tiny.gguf").write_bytes(b"x")
            hidden = base / ".hidden"
            hidden.mkdir()
            (hidden / "hidden.gguf").write_bytes(b"x" * (20 * 1024 * 1024))
            os.environ["THOTH_GGUF_SEARCH_DIRS"] = str(base)
            try:
                found = discovery.find_gguf_files(limit=10)
            finally:
                if old is None:
                    os.environ.pop("THOTH_GGUF_SEARCH_DIRS", None)
                else:
                    os.environ["THOTH_GGUF_SEARCH_DIRS"] = old
            self.assertEqual([g["name"] for g in found], ["demo-model-Q4_K_M.gguf"])

    def test_model_download_checksum_and_safe_archive_extraction(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            good = base / "good.bin"
            good.write_bytes(b"A" * 1024)
            import hashlib
            sha = hashlib.sha256(good.read_bytes()).hexdigest()
            models = base / "models"
            models.mkdir()
            dest = models / "model.gguf"
            dest.write_bytes(b"X" * 1024)  # same size, tampered
            entry = {"label": "Test", "file": "model.gguf", "url": good.as_uri(),
                     "sha256": sha, "bytes": 1024}
            out = tools.download_model_entry(entry, models, log=lambda *a: None)
            self.assertEqual(Path(out).read_bytes(), b"A" * 1024)
            with self.assertRaises(RuntimeError):
                tools.download_model_entry({**entry, "file": "../escape.gguf"}, models,
                                           log=lambda *a: None)
            # zip traversal rejected
            import zipfile
            z = base / "bad.zip"
            with zipfile.ZipFile(z, "w") as zf:
                zf.writestr("../escape.txt", "bad")
            with self.assertRaises(RuntimeError):
                tools._extract_archive(z, base / "ex")
            self.assertFalse((base / "escape.txt").exists())
            # tar link rejected
            import tarfile, io
            t = base / "bad.tar.gz"
            with tarfile.open(t, "w:gz") as tf:
                ti = tarfile.TarInfo("link")
                ti.type = tarfile.SYMTYPE
                ti.linkname = "/etc/passwd"
                tf.addfile(ti)
            with self.assertRaises(RuntimeError):
                tools._extract_archive(t, base / "ex2")

    def test_setup_cli_ollama_autodetect_and_discover_command(self):
        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "config.json"
            vault = Path(td) / "vault"
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli.main([
                    "setup", "--config", str(cfg_path), "--vault", str(vault),
                    "--yes", "--backend", "ollama", "--ollama-url", self.url,
                    "--ollama-model", "qwen2.5:7b", "--ollama-context", "8192",
                    "--skip-pdf", "--skip-voice", "--skip-embed",
                ])
            self.assertEqual(rc, 0, buf.getvalue())
            self.assertIn("Detected local Ollama", buf.getvalue())
            cfg = json.loads(cfg_path.read_text())
            self.assertEqual(cfg["backend"], "provider")
            self.assertTrue(cfg["provider"]["local"])
            self.assertFalse(cfg["provider"]["warn_on_vault_send"])
            self.assertEqual(cfg["provider"]["base_url"], self.url + "/v1")
            self.assertEqual(cfg["provider"]["model"], "qwen2.5:7b")
            self.assertEqual(cfg["provider"]["context"], 8192)
            self.assertEqual(cfg["model_slots"]["default"], "provider-default")
            loaded = load_config(cfg_path)
            self.assertTrue(loaded["provider"]["local"])
            pub = provider_public(loaded)
            self.assertTrue(pub["local"])
            self.assertFalse(pub["warn_on_vault_send"])
            # thoth discover --json reports the detected Ollama models
            out = io.StringIO()
            with redirect_stdout(out):
                rc = cli.main(["discover", "--ollama-url", self.url, "--json"])
            self.assertEqual(rc, 0)
            data = json.loads(out.getvalue())
            self.assertTrue(data["ollama"]["detected"])
            self.assertEqual(len(data["ollama"]["models"]), 2)

    def test_setup_cli_ollama_yes_picks_first_detected_model(self):
        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "config.json"
            vault = Path(td) / "vault"
            with redirect_stdout(io.StringIO()):
                rc = cli.main([
                    "setup", "--config", str(cfg_path), "--vault", str(vault),
                    "--yes", "--backend", "ollama", "--ollama-url", self.url,
                    "--skip-pdf", "--skip-voice", "--skip-embed",
                ])
            self.assertEqual(rc, 0)
            cfg = json.loads(cfg_path.read_text())
            self.assertEqual(cfg["provider"]["model"], "llama3.1:8b")

    def test_setup_cli_byo_uses_detected_running_llama_server(self):
        old_url = os.environ.get("THOTH_LLAMA_URL")
        old_dirs = os.environ.get("THOTH_GGUF_SEARCH_DIRS")
        os.environ["THOTH_LLAMA_URL"] = self.url
        with tempfile.TemporaryDirectory() as td:
            os.environ["THOTH_GGUF_SEARCH_DIRS"] = str(Path(td) / "no-gguf")
            cfg_path = Path(td) / "config.json"
            vault = Path(td) / "vault"
            try:
                with redirect_stdout(io.StringIO()) as buf:
                    rc = cli.main([
                        "setup", "--config", str(cfg_path), "--vault", str(vault),
                        "--yes", "--backend", "byo",
                        "--skip-pdf", "--skip-voice", "--skip-embed",
                    ])
            finally:
                if old_url is None:
                    os.environ.pop("THOTH_LLAMA_URL", None)
                else:
                    os.environ["THOTH_LLAMA_URL"] = old_url
                if old_dirs is None:
                    os.environ.pop("THOTH_GGUF_SEARCH_DIRS", None)
                else:
                    os.environ["THOTH_GGUF_SEARCH_DIRS"] = old_dirs
            self.assertEqual(rc, 0, buf.getvalue())
            self.assertIn("Detected running llama-server", buf.getvalue())
            cfg = json.loads(cfg_path.read_text())
            self.assertEqual(cfg["backend"], "provider")
            self.assertTrue(cfg["provider"]["local"])
            self.assertEqual(cfg["provider"]["base_url"], self.url + "/v1")
            self.assertEqual(cfg["provider"]["model"], "llama-server-model")

    def test_local_provider_status_and_chat_has_no_remote_warning_flag(self):
        from server.thothd import make_server
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            vault = base / "vault"
            vault.mkdir()
            (vault / "README.md").write_text("# Test\n")
            profiles = vault / "00-system" / "profiles"
            profiles.mkdir(parents=True)
            (profiles / "thoth.md").write_text(
                "---\nname: Thoth\nmodel: default\ncontext: 2048\n---\nTest profile.\n")
            cfg = {
                "host": "127.0.0.1", "port": 0, "backend": "provider",
                "llama_url": "http://127.0.0.1:1",
                "provider": {"base_url": self.url + "/v1", "model": "qwen2.5:7b",
                             "api_key": "", "context": 4096, "warn_on_vault_send": False,
                             "local": True},
                "vault": str(vault), "profiles_dir": str(profiles),
                "models_dir": str(base / "models"), "tools_dir": str(base / "tools"),
                "logs_dir": str(base / "logs"), "state_dir": str(base / "state"),
                "cache_dir": str(base / "cache"), "index_path": str(base / "idx.db"),
                "index_exclude_dirs": [], "library_dir": str(base / "library"),
                "embed_enabled": False, "book_output_dir": str(vault / "print"),
                "default_profile": "thoth", "auto_load_model": False,
                "model_control": "none", "min_free_mem_mb": 0,
                "llama_bin": "llama-server",
                "models": {"provider-default": {"label": "qwen2.5:7b (Ollama, local)",
                                                "file": "qwen2.5:7b", "context": 4096}},
                "model_slots": {"default": "provider-default", "compact": "provider-default"},
                "root": str(cli.APP_ROOT), "web_dir": str(cli.APP_ROOT / "web"),
                "seed_profiles_dir": str(cli.APP_ROOT / "seed_profiles"),
            }
            srv, *_ = make_server(cfg, "127.0.0.1", 0)
            t = threading.Thread(target=srv.serve_forever, daemon=True)
            t.start()
            base_url = f"http://127.0.0.1:{srv.server_address[1]}"
            try:
                with urllib.request.urlopen(base_url + "/api/status", timeout=10) as r:
                    st = json.loads(r.read())
                self.assertEqual(st["backend"], "provider")
                self.assertTrue(st["provider"]["local"])
                self.assertFalse(st["provider"]["warn_on_vault_send"])
                chat = json.dumps({"profile_id": "thoth", "mode": "one_shot",
                                   "messages": [{"role": "user", "content": "hi"}]}).encode()
                req = urllib.request.Request(base_url + "/api/chat", data=chat, method="POST",
                                             headers={"Content-Type": "application/json"})
                content = ""
                with urllib.request.urlopen(req, timeout=20) as r:
                    for line in r:
                        line = line.decode().strip()
                        if line.startswith("data:"):
                            ev = json.loads(line[5:].strip())
                            if ev.get("type") == "delta":
                                content += ev.get("content", "")
                self.assertIn("local ollama", content)
                self.assertEqual(FakeLocalHandler.requests[-1][1]["model"], "qwen2.5:7b")
            finally:
                srv.shutdown()
                srv.server_close()


if __name__ == "__main__":
    unittest.main()
