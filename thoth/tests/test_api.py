import json
import subprocess
import tempfile
import threading
import unittest
import urllib.error
import urllib.parse
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from server.thothd import make_server

ROOT = Path(__file__).resolve().parent.parent
TEST_MD = """# Combat Basics

## Ignition
Tablet of fire grants Ignition 3/day. Choose a zone you can see; creatures take 2 health damage.

## Action Points
Casting a spell requires 2 action points.
"""


class FakeLlamaHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    alias = "fake.gguf"
    ctx = 4096
    requests = []

    def log_message(self, *args):
        pass

    def _json(self, obj):
        body = json.dumps(obj).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_GET(self):
        if self.path == "/health":
            return self._json({"status": "ok"})
        if self.path == "/v1/models":
            return self._json({"data": [{"id": self.alias}]})
        if self.path == "/props":
            return self._json({"default_generation_settings": {"n_ctx": self.ctx}})
        self.send_error(404)

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(length).decode())
        FakeLlamaHandler.requests.append((self.path, body))
        if self.path != "/v1/chat/completions":
            self.send_error(404)
            return
        messages = body.get("messages", [])
        last = messages[-1] if messages else {}
        last_user = ""
        for m in reversed(messages):
            if m.get("role") == "user":
                last_user = m.get("content", "")
                break
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream")
        self.send_header("Connection", "close")
        self.end_headers()
        self.close_connection = True

        def sse(frame):
            self.wfile.write(("data: " + json.dumps(frame) + "\n\n").encode())
            self.wfile.flush()

        def content_reply(text):
            mid = max(1, len(text) // 2)
            sse({"choices": [{"delta": {"content": text[:mid]}}]})
            sse({"choices": [{"delta": {"content": text[mid:]}}]})
            sse({"choices": [{"delta": {}, "finish_reason": "stop"}],
                 "usage": {"prompt_tokens": 10, "completion_tokens": 2}})
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

        def tool_call_reply(name, args):
            raw = json.dumps(args)
            cut = max(1, len(raw) // 2)
            sse({"choices": [{"delta": {"tool_calls": [
                {"index": 0, "id": "call_1", "type": "function",
                 "function": {"name": name, "arguments": raw[:cut]}}]}}]})
            sse({"choices": [{"delta": {"tool_calls": [
                {"index": 0, "function": {"arguments": raw[cut:]}}]}}]})
            sse({"choices": [{"delta": {}, "finish_reason": "tool_calls"}]})
            self.wfile.write(b"data: [DONE]\n\n")
            self.wfile.flush()

        # second round after tool result
        if last.get("role") == "tool":
            tool_text = last.get("content", "")
            if tool_text.startswith("Search results"):
                return content_reply("Per the vault, Ignition is 3/day [S1].")
            if tool_text.startswith("Edit proposal p-") or tool_text.startswith("New-file proposal p-"):
                return content_reply("Proposal created for your review.")
            if tool_text.startswith("ERROR"):
                return content_reply("Tool failed: " + tool_text[:80])
            return content_reply("Tool result received: " + tool_text[:60])

        if last_user == "TEST_TOOL_SEARCH":
            return tool_call_reply("search_vault", {"query": "Ignition"})
        if last_user == "TEST_TOOL_EDIT":
            return tool_call_reply("propose_edit", {
                "path": "02-projects/demo/design/test.md",
                "old_text": "Ignition 3/day",
                "new_text": "Ignition 4/day",
                "reason": "test edit",
            })
        if last_user == "TEST_TOOL_NEWFILE":
            return tool_call_reply("propose_new_file", {
                "path": "02-projects/demo/design/merged-draft.md",
                "content": "# Merged draft\n\nNew file content.\n",
                "reason": "merge test",
            })
        if last_user == "TEST_TOOL_BADPATH":
            return tool_call_reply("propose_edit", {
                "path": "../outside.md", "old_text": "a", "new_text": "b"})
        if last_user == "TEST_INVALID_CITE":
            return content_reply("The rule is X [S9] and path 02-projects/nope.md.")
        return content_reply(f"echo:{last_user}|n={len(messages)}")


class ApiTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fake = ThreadingHTTPServer(("127.0.0.1", 0), FakeLlamaHandler)
        cls.fake.daemon_threads = True
        cls.fake_thread = threading.Thread(target=cls.fake.serve_forever, daemon=True)
        cls.fake_thread.start()
        cls.fake_url = f"http://127.0.0.1:{cls.fake.server_address[1]}"

        cls.tmp = tempfile.TemporaryDirectory()
        base = Path(cls.tmp.name)
        cls.vault = base / "vault"
        cls.vault.mkdir()
        cls.profiles_dir = cls.vault / "00-system" / "profiles"
        cls.profiles_dir.mkdir(parents=True)
        cls.doc = cls.vault / "02-projects" / "demo" / "design" / "test.md"
        cls.doc.parent.mkdir(parents=True)
        cls.doc.write_text(TEST_MD, encoding="utf-8")
        # git repo for accept/commit tests
        subprocess.run(["git", "-C", str(cls.vault), "init", "-q"], check=True)
        subprocess.run(["git", "-C", str(cls.vault), "config", "user.name", "Test"], check=True)
        subprocess.run(["git", "-C", str(cls.vault), "config", "user.email", "test@local"], check=True)
        subprocess.run(["git", "-C", str(cls.vault), "add", "-A"], check=True)
        subprocess.run(["git", "-C", str(cls.vault), "commit", "-qm", "initial"], check=True)

        cls.cfg = {
            "host": "127.0.0.1", "port": 0,
            "llama_url": cls.fake_url,
            "vault": str(cls.vault),
            "profiles_dir": str(cls.profiles_dir),
            "models_dir": str(base / "models"),
            "logs_dir": str(base / "logs"),
            "state_dir": str(base / "state"),
            "index_path": str(base / "vault-index.db"),
            "index_exclude_dirs": ["01-reference/tech/devdocs"],
            "library_dir": str(base / "library"),
            "embed_enabled": False,
            "book_output_dir": str(cls.vault / "02-projects" / "demo" / "print"),
            "book_build_mode": "local",
            "default_profile": "test-profile",
            "auto_load_model": False,
            "model_control": "none",
            "min_free_mem_mb": 0,
            "llama_bin": "llama-server",
            "models": {
                "fake": {"label": "Fake", "file": "fake.gguf", "context": 4096,
                         "threads": 4, "ubatch": 256, "kv_type": "q4_0"},
            },
            "root": str(ROOT),
            "web_dir": str(ROOT / "web"),
            "seed_profiles_dir": str(base / "no-seed-profiles"),
        }
        cls.srv, _, cls.store, cls.manager, cls.vault_store, cls.proposals, cls.books, cls.embed, cls.library, cls.voice = make_server(cls.cfg, "127.0.0.1", 0)
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        cls.thread = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.fake.shutdown()
        cls.fake.server_close()
        cls.tmp.cleanup()

    def setUp(self):
        for p in self.profiles_dir.glob("*.md"):
            p.unlink()
        FakeLlamaHandler.requests.clear()
        # reset doc to original and remove generated files
        self.doc.write_text(TEST_MD, encoding="utf-8")
        merged = self.vault / "02-projects" / "demo" / "design" / "merged-draft.md"
        if merged.exists():
            merged.unlink()
        subprocess.run(["git", "-C", str(self.vault), "add", "-A"], check=False, capture_output=True)
        subprocess.run(["git", "-C", str(self.vault), "commit", "-qm", "reset", "--allow-empty"],
                       check=False, capture_output=True)

    def req(self, method, path, data=None):
        if data is None and method in ("POST", "PUT"):
            data = {}
        body = json.dumps(data).encode() if data is not None else None
        req = urllib.request.Request(
            self.base + path, data=body, method=method,
            headers={"Content-Type": "application/json"} if body is not None else {},
        )
        try:
            with urllib.request.urlopen(req, timeout=20) as r:
                return r.status, r.read().decode()
        except urllib.error.HTTPError as e:
            return e.code, e.read().decode()

    def json_req(self, method, path, data=None):
        status, text = self.req(method, path, data)
        return status, json.loads(text) if text else None

    def stream_chat(self, data):
        req = urllib.request.Request(
            self.base + "/api/chat", data=json.dumps(data).encode(),
            headers={"Content-Type": "application/json"}, method="POST",
        )
        events = []
        with urllib.request.urlopen(req, timeout=20) as r:
            for line in r:
                line = line.decode().strip()
                if line.startswith("data:"):
                    events.append(json.loads(line[5:].strip()))
        return events

    def make_profile(self, name="Test Profile", **overrides):
        payload = {
            "name": name, "description": "d", "model": "fake",
            "temperature": 0.3, "top_p": 0.9, "max_tokens": 200,
            "context": 2048, "enable_thinking": False,
            "system_prompt": "You are a test.",
        }
        payload.update(overrides)
        st, p = self.json_req("POST", "/api/profiles", payload)
        self.assertEqual(st, 201, p)
        return p

    def test_health_status_static(self):
        st, d = self.json_req("GET", "/api/health")
        self.assertEqual(st, 200)
        self.assertTrue(d["ok"])
        st, d = self.json_req("GET", "/api/status")
        self.assertEqual(st, 200)
        self.assertEqual(d["alias"], "fake.gguf")
        self.assertTrue(d["healthy"])
        self.assertEqual(d["model_id"], "fake")
        self.assertIn("index", d)
        st, html = self.req("GET", "/")
        self.assertEqual(st, 200)
        self.assertIn("Thoth", html)
        self.assertIn("/app.js", html)
        self.assertIn("/theme-init.js", html)
        st, js = self.req("GET", "/app.js")
        self.assertEqual(st, 200)
        self.assertIn("sendMessage", js)
        self.assertIn("thoth.theme", js)
        st, css = self.req("GET", "/style.css")
        self.assertEqual(st, 200)
        st, themes = self.req("GET", "/themes.css")
        self.assertEqual(st, 200)
        st, init = self.req("GET", "/theme-init.js")
        self.assertEqual(st, 200)
        self.assertIn("thoth.theme", init)
        st, fonts = self.req("GET", "/fonts/fonts.css")
        self.assertEqual(st, 200)
        self.assertIn("VT323", fonts)
        with urllib.request.urlopen(self.base + "/fonts/VT323-Regular.ttf", timeout=20) as fr:
            self.assertEqual(fr.status, 200)
            self.assertEqual(fr.headers.get("Content-Type"), "font/ttf")
            self.assertTrue(fr.read(4).startswith(b"\x00\x01\x00\x00"))
        st, manifest = self.req("GET", "/manifest.webmanifest")
        self.assertEqual(st, 200)
        self.assertIn("Thoth Workbench", manifest)
        with urllib.request.urlopen(self.base + "/companions/scribe-ibis.png", timeout=20) as cr:
            self.assertEqual(cr.status, 200)
            self.assertEqual(cr.headers.get("Content-Type"), "image/png")
            self.assertTrue(cr.read(8).startswith(b"\x89PNG\r\n\x1a\n"))
        for bad in ("/../config.json", "/fonts/../app.js", "/fonts/%2e%2e/config.json",
                    "/fonts/.hidden"):
            st, data = self.req("GET", bad)
            self.assertIn(st, (400, 404), bad)

    def test_profile_crud_and_validation(self):
        st, p = self.json_req("POST", "/api/profiles", {
            "name": "Test Profile", "description": "d", "model": "fake",
            "temperature": 0.4, "top_p": 0.8, "max_tokens": 300,
            "context": 2048, "enable_thinking": False, "system_prompt": "Be terse.",
        })
        self.assertEqual(st, 201)
        pid = p["id"]
        self.assertEqual(pid, "test-profile")
        self.assertTrue((self.profiles_dir / "test-profile.md").is_file())
        st, d = self.json_req("GET", "/api/profiles")
        self.assertEqual(st, 200)
        self.assertEqual(d["default_profile"], "test-profile")
        self.assertEqual([x["id"] for x in d["profiles"]], ["test-profile"])
        st, detail = self.json_req("GET", "/api/profiles/test-profile")
        self.assertEqual(detail["system_prompt"].strip(), "Be terse.")
        self.assertEqual(detail["max_tokens"], 300)
        st, upd = self.json_req("PUT", "/api/profiles/test-profile", {
            "name": "Renamed", "model": "fake", "temperature": 0.6,
            "top_p": 0.9, "max_tokens": 400, "context": 2048,
            "enable_thinking": True, "system_prompt": "New prompt",
        })
        self.assertEqual(st, 200)
        self.assertEqual(upd["name"], "Renamed")
        self.assertTrue(upd["enable_thinking"])
        st, bad = self.json_req("POST", "/api/profiles", {"name": "Bad", "model": "nope"})
        self.assertEqual(st, 400)
        st, _ = self.json_req("PUT", "/api/profiles/missing", {"name": "x", "model": "fake"})
        self.assertEqual(st, 404)
        st, _ = self.json_req("GET", "/api/profiles/../../etc/passwd")
        self.assertIn(st, (400, 404))

    def test_chat_one_shot_and_chat_mode(self):
        self.make_profile()
        events = self.stream_chat({
            "profile_id": "test-profile", "mode": "one_shot",
            "messages": [
                {"role": "user", "content": "old question"},
                {"role": "assistant", "content": "old answer"},
                {"role": "user", "content": "new question"},
            ],
        })
        types = [e["type"] for e in events]
        self.assertIn("start", types)
        self.assertIn("done", types)
        content = "".join(e.get("content", "") for e in events if e["type"] == "delta")
        self.assertEqual(content, "echo:new question|n=2")
        path, sent = FakeLlamaHandler.requests[-1]
        self.assertEqual(path, "/v1/chat/completions")
        self.assertEqual(len(sent["messages"]), 2)
        self.assertEqual(sent["messages"][0]["role"], "system")
        self.assertTrue(sent["messages"][0]["content"].startswith("You are a test."))
        self.assertIn("Use vault tools", sent["messages"][0]["content"])
        self.assertEqual(sent["messages"][1]["content"], "new question")
        self.assertEqual(sent["chat_template_kwargs"], {"enable_thinking": False})
        self.assertTrue(sent["stream"])
        self.assertIn("tools", sent)
        self.assertEqual({t["function"]["name"] for t in sent["tools"]},
                         {"search_vault", "list_files", "read_file", "propose_edit",
                          "propose_new_file", "search_library", "list_library_docs",
                          "read_library_page", "outline_file", "read_document",
                          "propose_move", "propose_delete", "propose_append", "request_build"})

        events = self.stream_chat({
            "profile_id": "test-profile", "mode": "chat",
            "messages": [
                {"role": "user", "content": "one"},
                {"role": "assistant", "content": "two"},
                {"role": "user", "content": "three"},
            ],
        })
        content = "".join(e.get("content", "") for e in events if e["type"] == "delta")
        self.assertTrue(content.endswith("|n=4"))
        _, sent = FakeLlamaHandler.requests[-1]
        self.assertEqual([m["role"] for m in sent["messages"]],
                         ["system", "user", "assistant", "user"])

        self.json_req("PUT", "/api/profiles/test-profile", {
            "name": "Test Profile", "model": "fake", "temperature": 0.3,
            "top_p": 0.9, "max_tokens": 200, "context": 2048,
            "enable_thinking": True, "system_prompt": "You are a test.",
        })
        self.stream_chat({"profile_id": "test-profile", "mode": "one_shot",
                          "messages": [{"role": "user", "content": "hi"}]})
        _, sent = FakeLlamaHandler.requests[-1]
        self.assertEqual(sent["chat_template_kwargs"], {"enable_thinking": True})

    def test_chat_errors_and_trimming(self):
        self.make_profile()
        st, d = self.json_req("POST", "/api/chat", {
            "profile_id": "test-profile", "mode": "chat",
            "messages": [{"role": "assistant", "content": "no user"}],
        })
        self.assertEqual(st, 400)
        st, d = self.json_req("POST", "/api/chat", {
            "profile_id": "missing", "mode": "chat",
            "messages": [{"role": "user", "content": "hi"}],
        })
        self.assertEqual(st, 404)
        self.json_req("PUT", "/api/profiles/test-profile", {
            "name": "Test Profile", "model": "fake", "temperature": 0.3,
            "top_p": 0.9, "max_tokens": 100, "context": 1024,
            "enable_thinking": False, "system_prompt": "short",
        })
        events = self.stream_chat({
            "profile_id": "test-profile", "mode": "one_shot",
            "messages": [{"role": "user", "content": "A" * 12000}],
        })
        _, sent = FakeLlamaHandler.requests[-1]
        user_msg = sent["messages"][-1]["content"]
        self.assertIn("truncated to fit context", user_msg)
        self.assertLess(len(user_msg), 6000)
        self.assertTrue(any(e.get("trimmed") for e in events if e["type"] == "start"))

    def test_cannot_delete_last_profile(self):
        self.make_profile()
        st, p2 = self.json_req("POST", "/api/profiles", {"name": "Second", "model": "fake", "context": 2048})
        self.assertEqual(st, 201)
        st, _ = self.json_req("DELETE", f"/api/profiles/{p2['id']}")
        self.assertEqual(st, 200)
        st, err = self.json_req("DELETE", "/api/profiles/test-profile")
        self.assertEqual(st, 400)

    # ---- Phase 2: vault index, tools, citations, proposals ---------------
    def test_reindex_search_and_read_api(self):
        st, stats = self.json_req("POST", "/api/reindex")
        self.assertEqual(st, 200)
        self.assertGreaterEqual(stats["files"], 1)
        self.assertGreaterEqual(stats["chunks"], 1)
        q = urllib.parse.quote("Ignition")
        st, res = self.json_req("GET", f"/api/search?q={q}")
        self.assertEqual(st, 200)
        self.assertTrue(res["results"])
        paths = [r["path"] for r in res["results"]]
        self.assertIn("02-projects/demo/design/test.md", paths)
        hit = res["results"][paths.index("02-projects/demo/design/test.md")]
        self.assertIn("[Ignition]", hit["snippet"])
        st, rd = self.json_req(
            "GET", "/api/vault/read?path=" + urllib.parse.quote("02-projects/demo/design/test.md") +
            "&start=1&end=5")
        self.assertEqual(st, 200)
        self.assertEqual(rd["start_line"], 1)
        self.assertEqual(rd["lines"][0]["text"], "# Combat Basics")
        st, bad = self.json_req("GET", "/api/vault/read?path=" + urllib.parse.quote("../x.md"))
        self.assertEqual(st, 400)

    def test_tool_search_citations_and_invalid_citation_warning(self):
        self.make_profile()
        self.json_req("POST", "/api/reindex")
        events = self.stream_chat({
            "profile_id": "test-profile", "mode": "one_shot",
            "messages": [{"role": "user", "content": "TEST_TOOL_SEARCH"}],
        })
        content = "".join(e.get("content", "") for e in events if e["type"] == "delta")
        self.assertIn("[S1]", content)
        done = [e for e in events if e["type"] == "done"][-1]
        self.assertEqual(len(done["sources"]), 1)
        src = done["sources"][0]
        self.assertEqual(src["id"], "S1")
        self.assertEqual(src["path"], "02-projects/demo/design/test.md")
        self.assertIn("Ignition", src["excerpt"])
        self.assertEqual(done["citations"]["valid"], ["S1"])
        self.assertEqual(done["citations"]["invalid"], [])
        self.assertEqual(done["warnings"], [])
        # tool result was passed back to the fake model
        _, second = FakeLlamaHandler.requests[-1]
        self.assertEqual(second["messages"][-1]["role"], "tool")
        self.assertIn("[S1]", second["messages"][-1]["content"])
        self.assertEqual(second["messages"][-2]["role"], "assistant")
        self.assertTrue(second["messages"][-2]["tool_calls"])

        events = self.stream_chat({
            "profile_id": "test-profile", "mode": "one_shot",
            "messages": [{"role": "user", "content": "TEST_INVALID_CITE"}],
        })
        done = [e for e in events if e["type"] == "done"][-1]
        self.assertIn("S9", done["citations"]["invalid"])
        self.assertTrue(any("Citation check" in w for w in done["warnings"]))

    def test_propose_edit_accept_commit_and_reject_unchanged(self):
        self.make_profile()
        self.json_req("POST", "/api/reindex")
        original = self.doc.read_text()
        events = self.stream_chat({
            "profile_id": "test-profile", "mode": "one_shot",
            "messages": [{"role": "user", "content": "TEST_TOOL_EDIT"}],
        })
        proposals = [e["proposal"] for e in events if e["type"] == "proposal"]
        self.assertEqual(len(proposals), 1)
        prop = proposals[0]
        self.assertEqual(prop["kind"], "edit")
        self.assertEqual(prop["status"], "pending")
        self.assertIn("Ignition 4/day", prop["diff"])
        # nothing written before acceptance
        self.assertEqual(self.doc.read_text(), original)
        head_before = subprocess.run(["git", "-C", str(self.vault), "rev-list", "--count", "HEAD"],
                                     capture_output=True, text=True).stdout.strip()
        st, accepted = self.json_req("POST", f"/api/proposals/{prop['id']}/accept", {})
        self.assertEqual(st, 200)
        self.assertTrue(accepted["ok"])
        self.assertEqual(accepted["proposal"]["status"], "accepted")
        self.assertTrue(accepted["commit"])
        self.assertIn("Ignition 4/day", self.doc.read_text())
        head_after = subprocess.run(["git", "-C", str(self.vault), "rev-list", "--count", "HEAD"],
                                    capture_output=True, text=True).stdout.strip()
        self.assertEqual(int(head_after), int(head_before) + 1)
        log = subprocess.run(["git", "-C", str(self.vault), "log", "-1", "--pretty=%s"],
                             capture_output=True, text=True).stdout
        self.assertIn("Thoth: edit 02-projects/demo/design/test.md", log)
        # accepting twice fails
        st, _ = self.json_req("POST", f"/api/proposals/{prop['id']}/accept", {})
        self.assertEqual(st, 400)

        # reject leaves file byte-identical and makes no commit
        before_bytes = self.doc.read_bytes()
        self.doc.write_text(original, encoding="utf-8")
        subprocess.run(["git", "-C", str(self.vault), "add", "-A"], capture_output=True)
        subprocess.run(["git", "-C", str(self.vault), "commit", "-qm", "restore"], capture_output=True)
        before_bytes = self.doc.read_bytes()
        head_before = subprocess.run(["git", "-C", str(self.vault), "rev-list", "--count", "HEAD"],
                                     capture_output=True, text=True).stdout.strip()
        events = self.stream_chat({
            "profile_id": "test-profile", "mode": "one_shot",
            "messages": [{"role": "user", "content": "TEST_TOOL_EDIT"}],
        })
        prop2 = [e["proposal"] for e in events if e["type"] == "proposal"][0]
        st, rejected = self.json_req("POST", f"/api/proposals/{prop2['id']}/reject", {})
        self.assertEqual(st, 200)
        self.assertEqual(rejected["proposal"]["status"], "rejected")
        self.assertEqual(self.doc.read_bytes(), before_bytes)
        head_after = subprocess.run(["git", "-C", str(self.vault), "rev-list", "--count", "HEAD"],
                                    capture_output=True, text=True).stdout.strip()
        self.assertEqual(head_after, head_before)

    def test_propose_new_file_and_bad_paths(self):
        self.make_profile()
        events = self.stream_chat({
            "profile_id": "test-profile", "mode": "one_shot",
            "messages": [{"role": "user", "content": "TEST_TOOL_NEWFILE"}],
        })
        prop = [e["proposal"] for e in events if e["type"] == "proposal"][0]
        self.assertEqual(prop["kind"], "new_file")
        merged = self.vault / "02-projects" / "demo" / "design" / "merged-draft.md"
        self.assertFalse(merged.exists())
        st, accepted = self.json_req("POST", f"/api/proposals/{prop['id']}/accept", {})
        self.assertEqual(st, 200)
        self.assertTrue(merged.is_file())
        self.assertIn("# Merged draft", merged.read_text())
        # proposing the same new path again fails (no overwrite)
        events = self.stream_chat({
            "profile_id": "test-profile", "mode": "one_shot",
            "messages": [{"role": "user", "content": "TEST_TOOL_NEWFILE"}],
        })
        self.assertFalse(any(e["type"] == "proposal" for e in events))
        # path traversal tool call is refused and no proposal is created
        events = self.stream_chat({
            "profile_id": "test-profile", "mode": "one_shot",
            "messages": [{"role": "user", "content": "TEST_TOOL_BADPATH"}],
        })
        self.assertFalse(any(e["type"] == "proposal" for e in events))
        _, sent = FakeLlamaHandler.requests[-1]
        self.assertIn("ERROR", sent["messages"][-1]["content"])
        self.assertFalse((self.vault.parent / "outside.md").exists())


if __name__ == "__main__":
    unittest.main()
