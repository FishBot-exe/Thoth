import io
import json
import os
import shutil
from unittest import mock
import tempfile
import threading
import unittest
import urllib.request
from contextlib import redirect_stdout
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import cli
from server import hardware, paths
from server import config as config_mod
from server.config import load_config, save_config
from server.models import ModelManager, llm_chat_url, llm_headers, provider_public, resolve_model_id
from server.thothd import make_server
from server import tools


class Phase1Tests(unittest.TestCase):
    def test_model_catalog_and_tier_recommendation(self):
        cat = cli.catalog()
        self.assertGreaterEqual(len(cat["tiers"]), 5)
        self.assertIn("embedding_model", cat)
        for tier in cat["tiers"]:
            for key in ("default", "compact", "creative_default", "creative_compact"):
                self.assertIn(tier[key], cat["models"])
        hw = {"gpu": {"vendor": "nvidia", "name": "RTX", "vram_gb": 12}}
        rec = hardware.recommend_for_hw(hw, cat)
        self.assertEqual(rec["tier"], "gpu12")
        self.assertEqual(rec["default"], "qwen3.5-9b-q6k-standard")
        self.assertEqual(rec["compact"], "qwen3.5-4b-q8-standard")
        self.assertEqual(hardware.recommend_for_hw({"gpu": {"vendor": None, "vram_gb": 0}}, cat)["tier"], "mobile")
        self.assertEqual(hardware.recommend_for_hw({"gpu": {"vendor": "nvidia", "vram_gb": 24}}, cat)["tier"], "gpu24")
        self.assertEqual(hardware.recommend_for_hw({"gpu": {"vendor": "apple", "vram_gb": 16}}, cat)["tier"], "gpu16")

    def test_model_slots_and_provider_helpers(self):
        cfg = {
            "backend": "provider",
            "models": {"provider-default": {"label": "P", "file": "m", "context": 4096}},
            "model_slots": {"default": "provider-default", "compact": "provider-default"},
            "provider": {"base_url": "http://127.0.0.1:9999/v1", "model": "m",
                         "api_key": "secret", "context": 4096, "warn_on_vault_send": True},
        }
        self.assertEqual(resolve_model_id(cfg, "default"), "provider-default")
        self.assertEqual(resolve_model_id(cfg, "provider-default"), "provider-default")
        self.assertEqual(llm_headers(cfg)["Authorization"], "Bearer secret")
        pub = provider_public(cfg)
        self.assertTrue(pub["enabled"])
        self.assertTrue(pub["has_key"])
        self.assertNotIn("api_key", pub)
        self.assertTrue(pub["warn_on_vault_send"])
        self.assertEqual(llm_chat_url(cfg), "http://127.0.0.1:9999/v1/chat/completions")
        cfg2 = {"backend": "provider", "provider": {"base_url": "http://127.0.0.1:9999"}}
        self.assertEqual(llm_chat_url(cfg2), "http://127.0.0.1:9999/v1/chat/completions")
        cfg3 = {"backend": "provider", "provider": {"base_url": "http://x/v1/"}}
        self.assertEqual(llm_chat_url(cfg3), "http://x/v1/chat/completions")
        cfg4 = {"backend": "provider", "provider": {"base_url": "http://x/v1/chat/completions"}}
        self.assertEqual(llm_chat_url(cfg4), "http://x/v1/chat/completions")

    def test_config_save_strips_runtime_and_paths(self):
        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "config.json"
            cfg_path.write_text((Path(cli.APP_ROOT) / "config.json").read_text())
            cfg = load_config(cfg_path)
            cfg["provider"]["warn_on_vault_send"] = False
            save_config(cfg, cfg_path)
            raw = json.loads(cfg_path.read_text())
            self.assertNotIn("root", raw)
            self.assertNotIn("web_dir", raw)
            self.assertNotIn("_config_path", raw)
            self.assertFalse(raw["provider"]["warn_on_vault_send"])

    def test_config_save_never_overwrites_template_and_strips_env_key(self):
        template_before = (Path(cli.APP_ROOT) / "config.json").read_bytes()
        with tempfile.TemporaryDirectory() as td:
            user_path = Path(td) / "config.json"
            cfg = load_config(Path(cli.APP_ROOT) / "config.json")
            cfg["_config_path"] = str(Path(cli.APP_ROOT) / "config.json")
            cfg["_provider_key_from_env"] = True
            cfg["provider"]["api_key"] = "super-secret-from-env"
            with mock.patch.object(config_mod, "default_config_path", lambda: user_path):
                saved = save_config(cfg)
            self.assertEqual(Path(saved), user_path)
            self.assertEqual((Path(cli.APP_ROOT) / "config.json").read_bytes(), template_before)
            raw = json.loads(user_path.read_text())
            self.assertNotIn("super-secret-from-env", user_path.read_text())
            self.assertNotIn("api_key", raw.get("provider", {}))
            if os.name == "posix":
                self.assertEqual(user_path.stat().st_mode & 0o777, 0o600)
            # Explicit path wins over THOTH_CONFIG for loading.
            explicit = Path(td) / "explicit.json"
            explicit.write_text(json.dumps({"provider": {"model": "explicit"}}))
            old = os.environ.get("THOTH_CONFIG")
            os.environ["THOTH_CONFIG"] = str(user_path)
            try:
                self.assertEqual(config_mod.config_path_from_env(str(explicit)), explicit)
                loaded = load_config(explicit)
                self.assertEqual(loaded["provider"]["model"], "explicit")
                self.assertIn("vault", loaded)  # defaults merged into partial config
            finally:
                if old is None:
                    os.environ.pop("THOTH_CONFIG", None)
                else:
                    os.environ["THOTH_CONFIG"] = old

    def test_profiles_commands_backup_and_opt_in_update(self):
        with tempfile.TemporaryDirectory() as td:
            base = Path(td)
            vault = base / "vault"
            pdir = vault / "00-system" / "profiles"
            pdir.mkdir(parents=True)
            cfg_path = base / "config.json"
            cfg_path.write_text(json.dumps({"vault": str(vault), "profiles_dir": str(pdir)}))
            (pdir / "thoth.md").write_text("---\nname: Edited Thoth\n---\nmy edits\n", encoding="utf-8")
            (pdir / "custom.md").write_text("# Custom\n", encoding="utf-8")
            with redirect_stdout(io.StringIO()):
                rc = cli.main(["profiles", "backup", "--config", str(cfg_path), "--version", "test"])
            self.assertEqual(rc, 0)
            backups = list((vault / "00-system" / "profile-backups").glob("*"))
            self.assertTrue(backups and (backups[0] / "thoth.md").is_file())
            # sync without update only adds missing starter profiles; edited profile untouched.
            with redirect_stdout(io.StringIO()):
                rc = cli.main(["profiles", "sync", "--config", str(cfg_path)])
            self.assertEqual(rc, 0)
            self.assertIn("my edits", (pdir / "thoth.md").read_text())
            self.assertTrue((pdir / "roleplay-scene.md").is_file())
            # opt-in update overwrites starter profile after creating a backup; custom untouched.
            before = len(list((vault / "00-system" / "profile-backups").glob("*")))
            with redirect_stdout(io.StringIO()):
                rc = cli.main(["profiles", "sync", "--config", str(cfg_path), "--update-defaults"])
            self.assertEqual(rc, 0)
            self.assertGreater(len(list((vault / "00-system" / "profile-backups").glob("*"))), before)
            self.assertNotIn("my edits", (pdir / "thoth.md").read_text())
            self.assertEqual((pdir / "custom.md").read_text(), "# Custom\n")

    def test_setup_cli_provider_writes_config(self):
        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "config.json"
            vault = Path(td) / "vault"
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli.main(["setup", "--config", str(cfg_path), "--vault", str(vault),
                               "--yes", "--backend", "provider",
                               "--provider-url", "http://127.0.0.1:9999/v1",
                               "--provider-model", "test-model", "--provider-key", "k",
                               "--skip-pdf", "--skip-voice"])
            self.assertEqual(rc, 0)
            cfg = json.loads(cfg_path.read_text())
            self.assertEqual(cfg["backend"], "provider")
            self.assertEqual(cfg["provider"]["model"], "test-model")
            self.assertEqual(cfg["model_slots"]["default"], "provider-default")
            self.assertIn("thoth.md", [p.name for p in (vault / "00-system" / "profiles").iterdir()])
            self.assertTrue((vault / "README.md").is_file())

    def test_setup_cli_local_no_download_slots(self):
        with tempfile.TemporaryDirectory() as td:
            cfg_path = Path(td) / "config.json"
            vault = Path(td) / "vault"
            buf = io.StringIO()
            with redirect_stdout(buf):
                rc = cli.main(["setup", "--config", str(cfg_path), "--vault", str(vault),
                               "--yes", "--backend", "local", "--tier", "gpu8",
                               "--flavor", "creative", "--no-download",
                               "--skip-pdf", "--skip-voice", "--skip-embed"])
            self.assertEqual(rc, 0)
            cfg = json.loads(cfg_path.read_text())
            self.assertEqual(cfg["model_slots"]["default"], "qwen3.5-9b-q4km-creative")
            self.assertEqual(cfg["model_slots"]["compact"], "qwen3.5-4b-q4km-creative")
            self.assertEqual(cfg["models"]["qwen3.5-9b-q4km-creative"]["ngl"], 99)

    def test_tool_status_detects_configured_tools(self):
        with tempfile.TemporaryDirectory() as td:
            tdir = Path(td)
            exe = ".exe" if os.name == "nt" else ""
            for n in ("pandoc", "tectonic", "ffmpeg", "whisper-cli", "piper"):
                (tdir / (n + exe)).write_text("#!/bin/sh\n")
                try:
                    (tdir / (n + exe)).chmod(0o755)
                except OSError:
                    pass
            (tdir / "model.bin").write_text("x")
            (tdir / "voice.onnx").write_text("x")
            cfg = {
                "tools_dir": str(tdir),
                "models_dir": str(tdir),
                "whisper_model": str(tdir / "model.bin"),
                "tts_backend": "piper",
                "piper_model": str(tdir / "voice.onnx"),
                "audio_player": "ffplay",
            }
            st = tools.tool_status(cfg)
            self.assertTrue(st["pdf"]["ready"], st["pdf"])
            self.assertTrue(st["voice"]["ready"], st["voice"])


class FakeProviderHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    requests = []

    def log_message(self, *args):
        pass

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length).decode())
        FakeProviderHandler.requests.append((self.headers.get("Authorization"), body))
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True
        for piece in ("hello ", "provider"):
            frame = {"choices": [{"delta": {"content": piece}}]}
            self.wfile.write(("data: " + json.dumps(frame) + "\n\n").encode())
        self.wfile.write(("data: " + json.dumps({"choices": [{"delta": {}, "finish_reason": "stop"}]}) + "\n\n").encode())
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()


class ProviderApiTests(unittest.TestCase):
    def setUp(self):
        self.fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeProviderHandler)
        self.fake.daemon_threads = True
        threading.Thread(target=self.fake.serve_forever, daemon=True).start()
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.vault = base / "vault"
        self.vault.mkdir()
        (self.vault / "README.md").write_text("# Test\n")
        self.profiles = self.vault / "00-system" / "profiles"
        self.profiles.mkdir(parents=True)
        self.cfg_path = base / "config.json"
        self.cfg_path.write_text("{}")
        self.cfg = {
            "host": "127.0.0.1", "port": 0,
            "backend": "provider",
            "llama_url": "http://127.0.0.1:1",
            "provider": {"base_url": f"http://127.0.0.1:{self.fake.server_address[1]}/v1",
                         "model": "provider-model", "api_key": "secret-key",
                         "context": 4096, "warn_on_vault_send": True},
            "vault": str(self.vault), "profiles_dir": str(self.profiles),
            "models_dir": str(base / "models"), "tools_dir": str(base / "tools"),
            "logs_dir": str(base / "logs"), "state_dir": str(base / "state"),
            "cache_dir": str(base / "cache"), "index_path": str(base / "idx.db"),
            "index_exclude_dirs": [], "library_dir": str(base / "library"),
            "embed_enabled": False, "book_output_dir": str(self.vault / "print"),
            "default_profile": "thoth", "auto_load_model": False,
            "model_control": "none", "min_free_mem_mb": 0,
            "llama_bin": "llama-server",
            "models": {"provider-default": {"label": "Provider", "file": "provider-model", "context": 4096}},
            "model_slots": {"default": "provider-default", "compact": "provider-default"},
            "root": str(Path(cli.APP_ROOT)), "web_dir": str(Path(cli.APP_ROOT) / "web"),
            "seed_profiles_dir": str(Path(cli.APP_ROOT) / "seed_profiles"),
            "_config_path": str(self.cfg_path),
        }
        (self.profiles / "thoth.md").write_text(
            "---\nname: Thoth\nmodel: default\ncontext: 2048\n---\nTest profile.\n")
        self.srv, *_ = make_server(self.cfg, "127.0.0.1", 0)
        self.base = f"http://127.0.0.1:{self.srv.server_address[1]}"
        threading.Thread(target=self.srv.serve_forever, daemon=True).start()

    def tearDown(self):
        self.srv.shutdown(); self.srv.server_close()
        self.fake.shutdown(); self.fake.server_close()
        self.tmp.cleanup()

    def test_provider_status_prefs_and_streaming_slot(self):
        with urllib.request.urlopen(self.base + "/api/status", timeout=10) as r:
            st = json.loads(r.read())
        self.assertEqual(st["backend"], "provider")
        self.assertTrue(st["provider"]["enabled"])
        self.assertTrue(st["provider"]["warn_on_vault_send"])
        self.assertNotIn("api_key", st["provider"])
        req = urllib.request.Request(
            self.base + "/api/provider/preferences", method="POST",
            data=json.dumps({"warn_on_vault_send": False}).encode(),
            headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(req, timeout=10) as r:
            res = json.loads(r.read())
        self.assertFalse(res["provider"]["warn_on_vault_send"])
        saved = json.loads(self.cfg_path.read_text())
        self.assertFalse(saved["provider"]["warn_on_vault_send"])
        # provider streaming chat using profile model slot 'default'
        chat = json.dumps({"profile_id": "thoth", "mode": "one_shot",
                           "messages": [{"role": "user", "content": "hi"}]}).encode()
        req = urllib.request.Request(self.base + "/api/chat", data=chat, method="POST",
                                     headers={"Content-Type": "application/json"})
        content = ""
        with urllib.request.urlopen(req, timeout=20) as r:
            for line in r:
                line = line.decode().strip()
                if line.startswith("data:"):
                    ev = json.loads(line[5:].strip())
                    if ev.get("type") == "delta":
                        content += ev.get("content", "")
        self.assertIn("hello", content)
        auth, body = FakeProviderHandler.requests[-1]
        self.assertEqual(auth, "Bearer secret-key")
        self.assertEqual(body["model"], "provider-model")
        self.assertNotIn("chat_template_kwargs", body)
        # Logs/diagnostics endpoint must redact the provider key.
        with urllib.request.urlopen(self.base + "/api/logs", timeout=10) as r:
            logs = json.loads(r.read())
        self.assertTrue(logs["filename"].startswith("thoth-logs-"))
        self.assertTrue(logs["filename"].endswith(".txt"))
        self.assertIn("Thoth Workbench diagnostics", logs["text"])
        self.assertIn("provider-model", logs["text"])
        self.assertNotIn("secret-key", logs["text"])


if __name__ == "__main__":
    unittest.main()
